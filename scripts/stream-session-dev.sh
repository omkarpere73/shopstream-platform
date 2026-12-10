#!/usr/bin/env bash
# scripts/stream-session-dev.sh (ticket #92): one streaming session on a temporary cluster.
#   scripts/stream-session-dev.sh                 # seed 7, 1000 events
#   SEED=11 COUNT=5000 scripts/stream-session-dev.sh
# Cluster on (checked saved plan), clear the backlog, simulate, publish, run the job once,
# copy the output, switch the cluster off, then count locally. A trap clears the backlog and
# switches the cluster off on any failure or Ctrl-C. Run only after the daily Billing check.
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
RUN_ID="run-$(date -u +%Y%m%dT%H%M%SZ)"
WORK="/tmp/shopstream_session/$RUN_ID"
mkdir -p "$WORK"
echo "run id: $RUN_ID (logs in $WORK)"

bucket() {
  terraform -chdir="$TF" output -json bucket_names \
    | python3 -c "import json,sys; print(json.load(sys.stdin)['$1'])"
}
TOPIC="$(terraform -chdir="$TF" output -raw pubsub_topic_name)"
SUB="$(terraform -chdir="$TF" output -raw pubsub_subscription_name)"
BRONZE="$(bucket bronze)"
CKPT_BUCKET="$(bucket checkpoints)"
OUT="gs://$BRONZE/clickstream_raw/$RUN_ID"
CKPT="gs://$CKPT_BUCKET/clickstream_raw/$RUN_ID"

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

echo "== package and submit the job (--once) =="
(cd streaming && ls ./*.py | sed 's|^\./||' | grep -v -e '^test_' -e '^conftest.py$' \
  | zip -q "$WORK/streaming.zip" -@)
unzip -Z1 "$WORK/streaming.zip" | tr '\n' ' '; echo
SHUFFLE="${SHUFFLE_PARTITIONS:-4}"
START=$SECONDS
JOB_ID="$(gcloud dataproc jobs submit pyspark streaming/run_pubsub_job.py \
  --project="$PROJECT" --region="$REGION" --cluster="$CLUSTER_NAME" --async \
  --format="value(reference.jobId)" \
  --py-files="$WORK/streaming.zip" --properties="spark.jars.packages=$CONNECTOR" \
  -- --project "$PROJECT" --subscription "$SUB" --output "$OUT" --checkpoint "$CKPT" --once \
  --shuffle-partitions "$SHUFFLE" 2> "$WORK/submit.log")" \
  || { tail -n 20 "$WORK/submit.log"; exit 1; }
[ -n "$JOB_ID" ] || { echo "STOP: no job id"; tail -n 20 "$WORK/submit.log"; exit 1; }
echo "job id: $JOB_ID (shuffle partitions $SHUFFLE); progress every 30 s"
gcloud dataproc jobs wait "$JOB_ID" --project="$PROJECT" --region="$REGION" \
  > "$WORK/job.log" 2>&1 &
WAIT_PID=$!
SHOWN=0
show_new() {
  local total
  total="$(grep -cE "^(JOB_CONFIG|BATCH_STATS)" "$WORK/job.log" || true)"
  if [ "$total" -gt "$SHOWN" ]; then
    grep -E "^(JOB_CONFIG|BATCH_STATS)" "$WORK/job.log" | sed -n "$((SHOWN + 1)),${total}p"
    SHOWN="$total"
  fi
}
while kill -0 "$WAIT_PID" 2> /dev/null; do
  sleep 30
  show_new
  echo "  ... $((SECONDS - START)) s"
done
if ! wait "$WAIT_PID"; then
  echo "JOB FAILED, first error lines:"
  grep -E "Traceback|Exception|ERROR:" "$WORK/job.log" | head -n 15
  exit 1
fi
show_new
echo "job finished after $((SECONDS - START)) s (wall clock, includes jar download)"

echo "== copy the output =="
mkdir -p "$WORK/output"
gcloud storage cp -r "$OUT" "$WORK/output" > "$WORK/copy.log" 2>&1 \
  || { tail -n 20 "$WORK/copy.log"; exit 1; }

trap - EXIT INT TERM
switch_off

echo "== count locally =="
export JAVA_HOME="$(brew --prefix openjdk@21)/libexec/openjdk.jdk/Contents/Home"
export PYSPARK_PYTHON="$PWD/.venv-spark/bin/python"
.venv-spark/bin/python - "$WORK" 2> "$WORK/count.err" << 'PY'
import json
import sys
from pathlib import Path

from pyspark.sql import SparkSession

work = Path(sys.argv[1])
kinds: dict[str, int] = {}
for line in (work / "sim" / "ground_truth.jsonl").read_text().splitlines():
    kind = json.loads(line)["kind"]
    kinds[kind] = kinds.get(kind, 0) + 1
receipt = (work / "sim" / "published.jsonl").read_text().splitlines()
expected_valid = kinds.get("valid", 0) + kinds.get("late", 0) + kinds.get("very_late", 0)
out = next((work / "output").iterdir())
spark = (
    SparkSession.builder.master("local[2]")
    .appName("count")
    .config("spark.ui.enabled", "false")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")
valid = spark.read.parquet(str(out / "valid"))
dead = spark.read.parquet(str(out / "dead_letter"))
print("ground truth kinds:", dict(sorted(kinds.items())))
print("published (receipt lines):", len(receipt))
print("valid rows:", valid.count(), "| expected:", expected_valid)
if "event_id" in valid.columns:
    print("valid distinct event_id:", valid.select("event_id").distinct().count())
else:
    print("valid columns:", valid.columns)
print("dead-letter rows:", dead.count(), "| expected exactly:", kinds.get("malformed", 0))
if "message_id" in dead.columns:
    print("dead-letter distinct message_id:", dead.select("message_id").distinct().count())
print("batches with valid rows:", valid.select("batch_id").distinct().count())
spark.stop()
PY
echo "session done: $RUN_ID"
