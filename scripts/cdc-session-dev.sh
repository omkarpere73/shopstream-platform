#!/usr/bin/env bash
# CDC session in dev (ticket #106). Creates Cloud SQL and a Datastream stream, runs the checks and
# ALWAYS tears everything down on exit, success or failure. THIS COSTS MONEY while it runs.
#
#   caffeinate -i bash scripts/cdc-session-dev.sh
#
# Steps: plan and create Cloud SQL, load the first half of the change log, set up replication,
# create the stream, wait for the backfill to match, apply the second half, wait for BigQuery to
# match, measure latency with probe rows, tear down. Needs Docker? No. Needs bq, gcloud, terraform.
cd "$(dirname "$0")/.." || exit 1
set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1

PROJECT=shopstream-dev
REGION=asia-south1
DATASET=bronze_cdc
PUBLICATION=shopstream_pub # must match terraform/envs/dev/main.tf
SLOT=shopstream_slot       # must match terraform/envs/dev/main.tf
SEED="${SEED:-7}"
COUNT="${COUNT:-500}"
SPLIT="${SPLIT:-250}"
ROUNDS="${ROUNDS:-3}"
PY=.venv/bin/python
$PY -c "import psycopg" || { echo "STOP: psycopg not importable with $PY"; exit 1; }
TF="terraform -chdir=terraform/envs/dev"
RUN_ID="run-$(date -u +%Y%m%dT%H%M%SZ)"
LOGS="/tmp/shopstream_cdc/$RUN_ID"
WORK="$(mktemp -d)" # plan files hold passwords: never copied out, deleted at the end
mkdir -p "$LOGS"
chmod 700 "$WORK"
APPLIED=0
CLEAN_TABLES=0
BEGIN=$SECONDS

list_tables() {
  bq --project_id="$PROJECT" --location="$REGION" --format=csv query --nouse_legacy_sql \
    "SELECT table_name FROM \`$PROJECT.$DATASET.INFORMATION_SCHEMA.TABLES\`" | tail -n +2
}

teardown() {
  local status=$?
  trap - EXIT INT TERM
  set +e
  local tf_rc=0 leftover="" need_state_rm=0 names n
  echo "== teardown (always runs) =="
  if [ "$APPLIED" = "1" ]; then
    $TF apply -input=false -no-color -auto-approve -var cdc_enabled=false \
      -var cdc_stream_enabled=false < /dev/null > "$LOGS/teardown.log" 2>&1
    tf_rc=$?
    echo "terraform teardown exit code: $tf_rc"
    grep -E "Apply complete|Error" "$LOGS/teardown.log" | head -n 5
  fi
  if [ "$CLEAN_TABLES" = "1" ]; then
    for t in $(list_tables 2> /dev/null); do
      bq rm -f -t "$PROJECT:$DATASET.$t" > /dev/null 2>&1 && echo "deleted table $DATASET.$t"
    done
  fi
  # Fallback: the instance is the expensive part. If Terraform left one, delete it by name.
  if names="$(gcloud sql instances list --project="$PROJECT" --format="value(name)" \
    2> "$LOGS/sql_list.err")"; then
    for n in $names; do
      if [[ "$n" == shopstream-dev-oltp-* ]]; then
        echo "FALLBACK: terraform did not remove $n; deleting it directly"
        need_state_rm=1
        gcloud sql instances delete "$n" --project="$PROJECT" --quiet || leftover="$leftover $n"
      fi
    done
  else
    echo "WARNING: cannot list instances: $(tail -n 1 "$LOGS/sql_list.err" | cut -c1-200)"
    leftover="unknown"
  fi
  if [ "$need_state_rm" = "1" ] && [ -z "$leftover" ]; then
    echo "instance gone; removing its stale entries from terraform state"
    $TF state rm module.cloudsql || echo "state rm found nothing or failed: check by hand"
  fi
  echo "-- left over (each list below should be empty):"
  gcloud sql instances list --project="$PROJECT" --format="value(name)"
  gcloud datastream streams list --location="$REGION" --project="$PROJECT" --format="value(name)"
  gcloud datastream connection-profiles list --location="$REGION" --project="$PROJECT" \
    --format="value(name)"
  echo "-- if anything is listed, delete it by hand: gcloud sql instances delete NAME --project=$PROJECT"
  if [ "$status" -eq 0 ] && { [ -n "$leftover" ] || [ "$tf_rc" -ne 0 ]; }; then
    echo "TEARDOWN NEEDED ATTENTION (terraform rc $tf_rc, leftover:${leftover:- none}): failing the run"
    status=1
  fi
  rm -rf "$WORK"
  echo "logs: $LOGS | session $((SECONDS - BEGIN)) s | exit status $status"
  exit "$status"
}
trap teardown EXIT
trap 'exit 130' INT TERM

connect_diagnostics() {
  echo "== connection diagnostics (nothing here changes anything) =="
  echo "-- last connection errors:"
  tail -n 6 "$LOGS/connect_error.txt" || true
  echo "-- the instance as Google reports it:"
  gcloud sql instances describe "$INSTANCE" --project="$PROJECT" \
    --format="yaml(state,ipAddresses,settings.ipConfiguration)" || true
  echo "-- users on the instance:"
  gcloud sql users list --instance="$INSTANCE" --project="$PROJECT" --format="value(name)" || true
  echo "-- PGHOST=$PGHOST (compare with ipAddresses above)"
  echo "-- plain TCP test to $PGHOST port 5432:"
  nc -vz -G 5 "$PGHOST" 5432 2>&1 || true
  echo "-- my public IPv4 now: $(curl -4 -fsS --max-time 10 https://checkip.amazonaws.com || echo unknown)"
  echo "-- the address I put on the allowlist: $IP"
  echo "-- the caller address Google logged for recent Cloud SQL admin calls (filter not verified):"
  gcloud logging read '(protoPayload.serviceName="sqladmin.googleapis.com" OR protoPayload.serviceName="cloudsql.googleapis.com")' \
    --project="$PROJECT" --freshness=1h --limit=3 \
    --format="value(protoPayload.methodName,protoPayload.requestMetadata.callerIp)" || true
  echo "-- Postgres server log, last hour (empty is inconclusive; filter not verified):"
  gcloud logging read 'resource.type="cloudsql_database" AND logName:"postgres.log"' \
    --project="$PROJECT" --freshness=1h --limit=10 \
    --format="value(timestamp,textPayload)" || true
}

hold_and_probe() {
  local hold="${HOLD_ON_FAIL_SECONDS:-0}" waited=0
  [[ "$hold" =~ ^[0-9]+$ ]] || hold=0
  [ "$hold" -le 900 ] || hold=900
  [ "$hold" -gt 0 ] || return 0
  echo "== holding the instance up to ${hold}s, probing every 30s (billed meanwhile; teardown follows) =="
  while [ "$waited" -lt "$hold" ]; do
    sleep 30
    waited=$((waited + 30))
    if $PY -c "import psycopg; psycopg.connect('', connect_timeout=5).close()" 2> "$LOGS/hold_error.txt"; then
      echo "  probe at ${waited}s: CONNECTED (so the failure was timing, not a block)"
      return 0
    fi
    echo "  probe at ${waited}s failed: $(tail -n 1 "$LOGS/hold_error.txt" | cut -c1-220)"
  done
}

echo "== preflight =="
command -v bq > /dev/null || { echo "STOP: bq not found"; exit 1; }
$PY -c "import psycopg"
# Every check fails closed: a command that errors is a STOP, never "nothing found".
found="$(gcloud sql instances list --project="$PROJECT" --format='value(name)')" \
  || { echo "STOP: cannot list Cloud SQL instances"; exit 1; }
[ -z "$found" ] || { echo "STOP: a Cloud SQL instance already exists: $found"; exit 1; }
found="$(gcloud datastream streams list --location="$REGION" --project="$PROJECT" --format='value(name)')" \
  || { echo "STOP: cannot list Datastream streams"; exit 1; }
[ -z "$found" ] || { echo "STOP: a Datastream stream already exists: $found"; exit 1; }
found="$(list_tables)" || { echo "STOP: cannot list tables in $DATASET"; exit 1; }
[ -z "$found" ] || { echo "STOP: $DATASET already holds tables: $found"; exit 1; }
CLEAN_TABLES=1
IP="$(curl -4 -fsS --max-time 10 https://checkip.amazonaws.com | tr -d '[:space:]')"
[[ "$IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "STOP: no IPv4 address from the check"; exit 1; }
echo "preflight ok (run $RUN_ID)"

echo "== 1. plan: Cloud SQL, database and users (expect exactly 7 to add) =="
$TF plan -input=false -no-color -out="$WORK/p1.plan" -var cdc_enabled=true \
  -var cdc_stream_enabled=false -var "admin_ip_cidr=$IP/32" < /dev/null > "$LOGS/plan1.log" 2>&1 \
  || { tail -n 30 "$LOGS/plan1.log"; exit 1; }
grep -E "will be created|^Plan:" "$LOGS/plan1.log"
grep -q "^Plan: 7 to add, 0 to change, 0 to destroy\.$" "$LOGS/plan1.log" \
  || { echo "STOP: not the expected 7 to add"; exit 1; }

echo "== 1. apply: Cloud SQL takes a while and billing starts now =="
APPLIED=1
t=$SECONDS
$TF apply -input=false -no-color "$WORK/p1.plan" < /dev/null 2>&1 | tee "$LOGS/apply1.log"
T_INSTANCE=$((SECONDS - t))
INSTANCE="$($TF output -raw cdc_instance_name)"
PGHOST="$($TF output -raw cdc_public_ip)"
DBNAME="$($TF output -raw cdc_database_name)"
DS_USER="$($TF output -raw cdc_datastream_user)"
STREAM_ID="shopstream-dev-cdc"
echo "instance ready after $T_INSTANCE s: $INSTANCE"

echo "== 2. connect as postgres (the docs' fallback user) and prepare the data =="
PG_PASS="$(openssl rand -hex 16)"
gcloud sql users set-password postgres --instance="$INSTANCE" --project="$PROJECT" \
  --password="$PG_PASS" > "$LOGS/setpw.log" 2>&1 || { tail -n 10 "$LOGS/setpw.log"; exit 1; }
export PGHOST PGUSER=postgres PGPASSWORD="$PG_PASS" PGDATABASE="$DBNAME" PGPORT=5432
tries=0
until $PY -c "import psycopg; psycopg.connect('', connect_timeout=5).close()" \
  2> "$LOGS/connect_error.txt"; do
  tries=$((tries + 1))
  echo "  connect attempt $tries failed: $(tail -n 1 "$LOGS/connect_error.txt" | cut -c1-220)"
  if [ "$tries" -ge 12 ]; then
    connect_diagnostics
    hold_and_probe
    echo "STOP: cannot connect to $PGHOST"
    exit 1
  fi
  sleep 5
done
echo "connected"
$PY simulator/run_order_simulator.py --seed "$SEED" --count "$COUNT" --out-dir "$WORK/oltp"
sed -n "1,${SPLIT}p" "$WORK/oltp/changes.jsonl" > "$WORK/oltp/part1.jsonl"
sed -n "$((SPLIT + 1)),\$p" "$WORK/oltp/changes.jsonl" > "$WORK/oltp/part2.jsonl"
$PY simulator/apply_changes.py --changes "$WORK/oltp/part1.jsonl" --init-schema --apply --verify
$PY simulator/setup_replication.py --datastream-user "$DS_USER" --publication "$PUBLICATION" \
  --slot "$SLOT"
DS_PASS="$($TF output -raw cdc_datastream_password)"
echo "login test as the datastream user (expect 35 customers):"
PGUSER="$DS_USER" PGPASSWORD="$DS_PASS" $PY -c "import psycopg; c = psycopg.connect('', connect_timeout=10); print('datastream can log in; customers rows:', c.execute('SELECT count(*) FROM customers').fetchone()[0])"

echo "== 3. plan and create the connection profiles and the stream (expect exactly 3 to add) =="
$TF plan -input=false -no-color -out="$WORK/p2.plan" -var cdc_enabled=true \
  -var cdc_stream_enabled=true -var "admin_ip_cidr=$IP/32" < /dev/null > "$LOGS/plan2.log" 2>&1 \
  || { tail -n 30 "$LOGS/plan2.log"; exit 1; }
grep -E "will be (created|updated)|^Plan:" "$LOGS/plan2.log"
grep -qE "^Plan: 3 to add, [0-9]+ to change, 0 to destroy\.$" "$LOGS/plan2.log" \
  || { echo "STOP: not the expected 3 to add"; exit 1; }
t=$SECONDS
$TF apply -input=false -no-color "$WORK/p2.plan" < /dev/null 2>&1 | tee "$LOGS/apply2.log" \
  || { echo "STOP: stream creation failed (see above)"; exit 1; }
T_STREAM=$((SECONDS - t))
echo "stream created after $T_STREAM s; state: $(gcloud datastream streams describe "$STREAM_ID" \
  --location="$REGION" --project="$PROJECT" --format='value(state)')"

diag() {
  gcloud datastream streams describe "$STREAM_ID" --location="$REGION" --project="$PROJECT" \
    --format="yaml(state,errors)" || true
}
bq_check() {  # bq_check CHANGES_FILE TIMEOUT INTERVAL LOGNAME
  $PY simulator/verify_bigquery.py --changes "$1" --project "$PROJECT" --location "$REGION" \
    --dataset "$DATASET" --timeout-seconds "$2" --interval-seconds "$3" 2>&1 | tee "$LOGS/$4.log"
}

echo "== 4. backfill: BigQuery must match the first $SPLIT changes (expect 35 customers, 70 orders) =="
t=$SECONDS
bq_check "$WORK/oltp/part1.jsonl" 900 15 verify_backfill || { diag; exit 1; }
T_BACKFILL=$((SECONDS - t))

echo "== 5. apply the other changes; BigQuery must match all of them (expect 61 and 144) =="
t=$SECONDS
$PY simulator/apply_changes.py --changes "$WORK/oltp/part2.jsonl" --apply
$PY simulator/apply_changes.py --changes "$WORK/oltp/changes.jsonl" --verify
bq_check "$WORK/oltp/changes.jsonl" 600 5 verify_cdc || { diag; exit 1; }
T_CDC=$((SECONDS - t))

echo "== 6. latency probes: insert, update and delete one customer, $ROUNDS rounds =="
$PY simulator/measure_cdc_latency.py --project "$PROJECT" --location "$REGION" \
  --dataset "$DATASET" --rounds "$ROUNDS" 2>&1 | tee "$LOGS/latency.log" || { diag; exit 1; }
echo "== final check after the probes (they were deleted again) =="
bq_check "$WORK/oltp/changes.jsonl" 120 5 verify_final || { diag; exit 1; }

echo "TIMINGS instance_ready_s=$T_INSTANCE stream_create_s=$T_STREAM backfill_match_s=$T_BACKFILL" \
  "second_half_match_s=$T_CDC"
echo "SESSION RESULT: all checks passed. Read Billing afterwards; nothing was priced in advance."
