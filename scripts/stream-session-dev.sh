#!/usr/bin/env bash
# scripts/stream-session-dev.sh (tickets #92, #94, #98): one streaming session on a temporary
# cluster.
#   scripts/stream-session-dev.sh                         # seed 7, 1000 events, new namespace
#   SEED=11 COUNT=5000 scripts/stream-session-dev.sh
#   NAMESPACE=s20261211120000 scripts/stream-session-dev.sh   # reuse an earlier session's tables
# Cluster on (checked saved plan), clear the backlog, simulate, publish, run the job once into
# the Iceberg tables, count them on the cluster, switch the cluster off, compare with the
# ground truth. A trap clears the backlog and switches the cluster off on any failure or Ctrl-C.
set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1

cd "$(dirname "$0")/.."
TF="terraform/envs/dev"
PROJECT="${PROJECT:-shopstream-dev}"
REGION="${REGION:-asia-south1}"
CLUSTER_NAME="shopstream-dev-streaming"  # same name as module "dataproc" in envs/dev
CONNECTOR="io.github.juarezr:spark-streaming-google-pubsub_2.13:1.0.1"
SEED="${SEED:-7}"
COUNT="${COUNT:-1000}"
SHUFFLE="${SHUFFLE_PARTITIONS:-4}"
RUN_ID="run-$(date -u +%Y%m%dT%H%M%SZ)"
# One Iceberg namespace per session by default, so the counts belong to this session only.
NAMESPACE="${NAMESPACE:-s$(date -u +%Y%m%d%H%M%S)}"
PROGRESS="^(JOB_CONFIG|BATCH_STATS|LAKE_COUNTS)"
WORK="/tmp/shopstream_session/$RUN_ID"
mkdir -p "$WORK"
echo "run id: $RUN_ID, namespace: $NAMESPACE (logs in $WORK)"

bucket() {
  terraform -chdir="$TF" output -json bucket_names \
    | python3 -c "import json,sys; print(json.load(sys.stdin)['$1'])"
}
TOPIC="$(terraform -chdir="$TF" output -raw pubsub_topic_name)"
SUB="$(terraform -chdir="$TF" output -raw pubsub_subscription_name)"
BRONZE="$(bucket bronze)"
SILVER="$(bucket silver)"
DEADLETTER="$(bucket deadletter)"
CKPT_BUCKET="$(bucket checkpoints)"
LAKE_ARGS=(
  --bronze-warehouse "gs://$BRONZE/lake"
  --silver-warehouse "gs://$SILVER/lake"
  --deadletter-warehouse "gs://$DEADLETTER/lake"
  --namespace "$NAMESPACE"
)
CKPT="gs://$CKPT_BUCKET/clickstream/$RUN_ID"

seek_now() {
  gcloud pubsub subscriptions seek "$SUB" --project="$PROJECT" \
    --time="$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$WORK/seek_$1.log" 2>&1 \
    && echo "backlog cleared ($1)" || echo "WARNING: seek failed, see $WORK/seek_$1.log"
}

switch_off() {
  set +e
  echo "== cluster off =="
  seek_now end
  terraform -chdir="$TF" plan -input=false -no-color -out="$WORK/off.tfplan" \
    > "$WORK/off_plan.log" 2>&1
  if grep -qx "Plan: 0 to add, 0 to change, 1 to destroy." "$WORK/off_plan.log" \
    && grep -q "google_dataproc_cluster.this\[0\] will be destroyed" "$WORK/off_plan.log"; then
    terraform -chdir="$TF" apply -input=false -no-color "$WORK/off.tfplan" \
      > "$WORK/off_apply.log" 2>&1
    grep -E "^Apply complete" "$WORK/off_apply.log" || echo "WARNING: see $WORK/off_apply.log"
  elif grep -q "No changes" "$WORK/off_plan.log"; then
    echo "cluster already off"
  else
    echo "WARNING: unexpected off-plan, deleting with gcloud instead:"
    grep -E "^  # |^Plan:" "$WORK/off_plan.log"
    gcloud dataproc clusters delete "$CLUSTER_NAME" --project="$PROJECT" --region="$REGION"
  fi
  echo "clusters left:"
  gcloud dataproc clusters list --project="$PROJECT" --region="$REGION" \
    --format="value(clusterName,status.state)"
  echo "(end of cluster list)"
}

on_exit() {
  local status=$?
  echo "== stopped early (exit $status): cleaning up =="
  switch_off
  exit "$status"
}

# run_job NAME SCRIPT PROPERTIES ARGS...: submit, print progress lines every 30 s, wait.
run_job() {
  local name="$1" script="$2" props="$3"
  shift 3
  local log="$WORK/$name.log" job_id pid shown=0 total start=$SECONDS
  job_id="$(gcloud dataproc jobs submit pyspark "$script" \
    --project="$PROJECT" --region="$REGION" --cluster="$CLUSTER_NAME" --async \
    --format="value(reference.jobId)" --py-files="$WORK/streaming.zip" \
    --properties="$props" -- "$@" 2> "$WORK/$name.submit.log")" \
    || { tail -n 20 "$WORK/$name.submit.log"; return 1; }
  [ -n "$job_id" ] || { echo "STOP: no job id"; tail -n 20 "$WORK/$name.submit.log"; return 1; }
  echo "$name job id: $job_id; progress every 30 s"
  gcloud dataproc jobs wait "$job_id" --project="$PROJECT" --region="$REGION" > "$log" 2>&1 &
  pid=$!
  while kill -0 "$pid" 2> /dev/null; do
    sleep 30
    total="$(grep -cE "$PROGRESS" "$log" || true)"
    if [ "$total" -gt "$shown" ]; then
      grep -E "$PROGRESS" "$log" | sed -n "$((shown + 1)),${total}p"
      shown="$total"
    fi
    echo "  ... $((SECONDS - start)) s"
  done
  if ! wait "$pid"; then
    echo "$name JOB FAILED, first error lines:"
    grep -E "Traceback|Exception|ERROR:" "$log" | head -n 15
    return 1
  fi
  grep -E "$PROGRESS" "$log" | sed -n "$((shown + 1)),\$p"
  echo "$name job finished after $((SECONDS - start)) s (wall clock)"
}

echo "== cluster on: plan =="
terraform -chdir="$TF" plan -input=false -no-color -var=streaming_cluster_enabled=true \
  -out="$WORK/on.tfplan" > "$WORK/on_plan.log" 2>&1 || { tail -n 30 "$WORK/on_plan.log"; exit 1; }
grep -E "^  # |^Plan:" "$WORK/on_plan.log"
if ! grep -qx "Plan: 1 to add, 0 to change, 0 to destroy." "$WORK/on_plan.log"; then
  echo "STOP: the plan must add exactly the cluster"; exit 1
fi

trap on_exit EXIT
trap 'exit 130' INT TERM

echo "== cluster on: apply (takes a few minutes) =="
START=$SECONDS
terraform -chdir="$TF" apply -input=false -no-color "$WORK/on.tfplan" \
  > "$WORK/on_apply.log" 2>&1 || { tail -n 30 "$WORK/on_apply.log"; exit 1; }
echo "cluster ready after $((SECONDS - START)) s"

echo "== clear the backlog, simulate, publish =="
seek_now start
sleep 5
.venv/bin/python simulator/run_simulator.py --seed "$SEED" --count "$COUNT" --out-dir "$WORK/sim"
.venv-spark/bin/python simulator/publish_sends.py --project "$PROJECT" --topic "$TOPIC" \
  --sends "$WORK/sim/sends.jsonl" --receipt "$WORK/sim/published.jsonl"

echo "== package, run the job (--once), count on the cluster =="
(cd streaming && ls ./*.py | sed 's|^\./||' | grep -v -e '^test_' -e '^conftest.py$' \
  | zip -q "$WORK/streaming.zip" -@)
unzip -Z1 "$WORK/streaming.zip" | tr '\n' ' '; echo
run_job stream streaming/run_pubsub_job.py "spark.jars.packages=$CONNECTOR" \
  --project "$PROJECT" --subscription "$SUB" "${LAKE_ARGS[@]}" --checkpoint "$CKPT" --once \
  --shuffle-partitions "$SHUFFLE" || exit 1
run_job count streaming/count_lake.py "spark.sql.session.timeZone=UTC" "${LAKE_ARGS[@]}" \
  || exit 1

trap - EXIT INT TERM
switch_off

echo "== compare with the ground truth =="
python3 - "$WORK" << 'PY'
import json
import re
import sys
from pathlib import Path

work = Path(sys.argv[1])
kinds: dict[str, int] = {}
for line in (work / "sim" / "ground_truth.jsonl").read_text().splitlines():
    kind = json.loads(line)["kind"]
    kinds[kind] = kinds.get(kind, 0) + 1
published = len((work / "sim" / "published.jsonl").read_text().splitlines())
silver = kinds.get("valid", 0) + kinds.get("late", 0) + kinds.get("very_late", 0)
expected = {
    "bronze": published,
    "bronze_distinct_message_id": published,
    "silver": silver,
    "silver_distinct_event_id": silver,
    "dead_letter": kinds.get("malformed", 0),
    "dead_letter_distinct_message_id": kinds.get("malformed", 0),
}
line = next(x for x in (work / "count.log").read_text().splitlines() if x.startswith("LAKE_COUNTS"))
got = dict(re.findall(r"(\w+)=(\d+)", line))
ok = True
for key, want in expected.items():
    have = int(got.get(key, -1))
    ok = ok and have == want
    print(f"{key}: {have} | expected {want} {'OK' if have == want else 'MISMATCH'}")
print("snapshots:", " ".join(part for part in line.split() if part.startswith("snapshots")))
print("RESULT:", "all match" if ok else "MISMATCH")
PY
echo "session done: $RUN_ID (namespace $NAMESPACE)"
