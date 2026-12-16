#!/usr/bin/env bash
# Local test of the CDC source: Postgres 17 in Docker, apply the change log twice, verify.
# Run from anywhere: bash scripts/cdc-local-test.sh   (needs Docker running and .venv with psycopg)
cd "$(dirname "$0")/.." || exit 1
set -euo pipefail

NAME=shopstream-oltp-test
PORT="${PORT:-55432}"
SEED="${SEED:-7}"
COUNT="${COUNT:-500}"
PY=.venv/bin/python
OUT="$(mktemp -d)"
# A throwaway password for this container only. It never enters the repo or a file.
PGPASSWORD="$(openssl rand -hex 16)"
export PGHOST=127.0.0.1 PGPORT="$PORT" PGUSER=postgres PGDATABASE=shopstream PGPASSWORD

cleanup() {
  docker rm -f "$NAME" > /dev/null 2>&1 || true
  rm -rf "$OUT"
}
trap cleanup EXIT
cleanup_first() { docker rm -f "$NAME" > /dev/null 2>&1 || true; }
cleanup_first

echo "== start Postgres 17 =="
docker run -d --name "$NAME" -e POSTGRES_PASSWORD="$PGPASSWORD" -e POSTGRES_DB=shopstream \
  -p "127.0.0.1:$PORT:5432" postgres:17 > /dev/null
tries=0
until docker exec "$NAME" pg_isready -h 127.0.0.1 -U postgres -d shopstream -q; do
  tries=$((tries + 1))
  [ "$tries" -lt 60 ] || { echo "STOP: Postgres not ready after 60 s"; exit 1; }
  sleep 1
done
encoding="$(docker exec "$NAME" psql -U postgres -d shopstream -Atc 'SHOW server_encoding')"
[ "$encoding" = "UTF8" ] || { echo "STOP: server encoding is $encoding, need UTF8"; exit 1; }
echo "ready, encoding $encoding"

echo "== generate the change log =="
$PY simulator/run_order_simulator.py --seed "$SEED" --count "$COUNT" --out-dir "$OUT"

echo "== apply and verify =="
$PY simulator/apply_changes.py --changes "$OUT/changes.jsonl" --init-schema --apply --verify

echo "== rerun the same file: the result must not change =="
$PY simulator/apply_changes.py --changes "$OUT/changes.jsonl" --apply --verify

echo "== the check must notice damage =="
docker exec "$NAME" psql -U postgres -d shopstream -qc \
  "UPDATE orders SET total_amount = total_amount + 1 WHERE order_id = (SELECT min(order_id) FROM orders)"
if $PY simulator/apply_changes.py --changes "$OUT/changes.jsonl" --verify; then
  echo "STOP: verify did not notice the changed row"
  exit 1
fi
echo "verify failed as it should; reapply repairs the row"
$PY simulator/apply_changes.py --changes "$OUT/changes.jsonl" --apply --verify
echo "ALL CHECKS PASSED"
