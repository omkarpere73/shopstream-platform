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
MODE="${MODE:-once}"  # once: drain and stop. live: restart test and malformed drill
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

publish() {  # publish SENDS RECEIPT
  .venv-spark/bin/python simulator/publish_sends.py --project "$PROJECT" --topic "$TOPIC" \
    --sends "$1" --receipt "$2"
}
max_total() { { grep -oE "bronze_total=[0-9]+" "$1" || true; } | cut -d= -f2 | sort -n | tail -n 1; }
sum_rows() { { grep -oE " rows=[0-9]+" "$1" || true; } | awk -F= '{s += $2} END {print s + 0}'; }
job_state() {
  gcloud dataproc jobs describe "$1" --project="$PROJECT" --region="$REGION" \
    --format="value(status.state)"
}

start_stream() {  # start_stream NAME: submit without --once and follow the driver log
  STREAM_LOG="$WORK/$1.log"
  STREAM_JOB="$(gcloud dataproc jobs submit pyspark streaming/run_pubsub_job.py \
    --project="$PROJECT" --region="$REGION" --cluster="$CLUSTER_NAME" --async \
    --format="value(reference.jobId)" --py-files="$WORK/streaming.zip" \
    --properties="spark.jars.packages=$CONNECTOR" -- \
    --project "$PROJECT" --subscription "$SUB" "${LAKE_ARGS[@]}" --checkpoint "$CKPT" \
    --shuffle-partitions "$SHUFFLE" 2> "$WORK/$1.submit.log")" \
    || { tail -n 20 "$WORK/$1.submit.log"; return 1; }
  [ -n "$STREAM_JOB" ] || { echo "STOP: no job id"; return 1; }
  gcloud dataproc jobs wait "$STREAM_JOB" --project="$PROJECT" --region="$REGION" \
    > "$STREAM_LOG" 2>&1 &
  WAIT_PID=$!
  echo "$1 job id: $STREAM_JOB"
}

wait_total() {  # wait_total ROWS: until Bronze holds that many, at most 15 minutes
  local want="$1" start=$SECONDS have
  while true; do
    have="$(max_total "$STREAM_LOG")"
    have="${have:-0}"
    if [ "$have" -ge "$want" ]; then
      echo "bronze_total=$have after $((SECONDS - start)) s"
      return 0
    fi
    if ! kill -0 "$WAIT_PID" 2> /dev/null; then
      echo "STOP: the streaming job ended early"
      grep -E "Traceback|Exception|ERROR:" "$STREAM_LOG" | head -n 15
      return 1
    fi
    [ $((SECONDS - start)) -lt 900 ] || { echo "STOP: $have of $want after 900 s"; return 1; }
    sleep 15
    echo "  ... $((SECONDS - start)) s, bronze_total=$have of $want"
  done
}

require_running() {
  local state
  state="$(job_state "$STREAM_JOB")"
  echo "job state: $state"
  [ "$state" = "RUNNING" ]
}

stop_stream() {
  local state="" tries=0
  gcloud dataproc jobs kill "$STREAM_JOB" --project="$PROJECT" --region="$REGION" \
    > "$WORK/kill_$STREAM_JOB.log" 2>&1 || { tail -n 10 "$WORK/kill_$STREAM_JOB.log"; return 1; }
  while [ "$tries" -lt 24 ]; do
    state="$(job_state "$STREAM_JOB")"
    [ "$state" = "CANCELLED" ] && break
    sleep 5
    tries=$((tries + 1))
  done
  wait "$WAIT_PID" || true
  echo "job state: $state"
  [ "$state" = "CANCELLED" ]
}

drill_live() {
  local sends="$WORK/sim/sends.jsonl" total before killed restarted read_after
  total=$(($(wc -l < "$sends")))
  sed -n '1,400p' "$sends" > "$WORK/sim/part_a.jsonl"
  sed -n '401,700p' "$sends" > "$WORK/sim/part_b.jsonl"
  sed -n '701,$p' "$sends" > "$WORK/sim/part_c.jsonl"
  .venv/bin/python simulator/malformed_burst.py --seed 99 --count 1000 --out-dir "$WORK/burst"
  .venv/bin/python simulator/run_simulator.py --seed 11 --count 20 --out-dir "$WORK/tail" \
    --malformed-rate 0 --late-rate 0 --very-late-rate 0 --duplicate-rate 0

  echo "== restart test: run, publish A, publish B, kill =="
  start_stream live1
  publish "$WORK/sim/part_a.jsonl" "$WORK/sim/published_a.jsonl"
  wait_total 400
  publish "$WORK/sim/part_b.jsonl" "$WORK/sim/published_b.jsonl"
  stop_stream
  killed=$SECONDS
  before="$(max_total "$WORK/live1.log")"
  echo "== publish C while the job is down, then restart from the same checkpoint =="
  publish "$WORK/sim/part_c.jsonl" "$WORK/sim/published_c.jsonl"
  restarted=$SECONDS
  start_stream live2
  wait_total "$total"
  read_after="$(sum_rows "$STREAM_LOG")"
  echo "RESTART bronze_at_kill=$before rows_read_after_restart=$read_after" \
    "read_again_at_least=$((read_after - (total - before)))" \
    "kill_to_complete_s=$((SECONDS - killed)) restart_to_complete_s=$((SECONDS - restarted))"
  require_running

  echo "== drill: 1,000 malformed events, then 20 valid ones =="
  publish "$WORK/burst/sends.jsonl" "$WORK/burst/published.jsonl"
  wait_total "$((total + 1000))"
  require_running
  publish "$WORK/tail/sends.jsonl" "$WORK/tail/published.jsonl"
  wait_total "$((total + 1020))"
  require_running
  grep -h "^BATCH_STATS" "$WORK/live1.log" "$WORK/live2.log"
  stop_stream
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
if [ "$MODE" = "once" ]; then
  publish "$WORK/sim/sends.jsonl" "$WORK/sim/published.jsonl"
fi

echo "== package, run the job (--once), count on the cluster =="
(cd streaming && ls ./*.py | sed 's|^\./||' | grep -v -e '^test_' -e '^conftest.py$' \
  | zip -q "$WORK/streaming.zip" -@)
unzip -Z1 "$WORK/streaming.zip" | tr '\n' ' '; echo
if [ "$MODE" = "live" ]; then
  drill_live
else
  run_job stream streaming/run_pubsub_job.py "spark.jars.packages=$CONNECTOR" \
    --project "$PROJECT" --subscription "$SUB" "${LAKE_ARGS[@]}" --checkpoint "$CKPT" --once \
    --shuffle-partitions "$SHUFFLE" || exit 1
fi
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
for truth in work.glob("*/ground_truth.jsonl"):
    for line in truth.read_text().splitlines():
        kind = json.loads(line)["kind"]
        kinds[kind] = kinds.get(kind, 0) + 1
receipts = work.glob("*/published*.jsonl")
published = sum(len(path.read_text().splitlines()) for path in receipts)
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
