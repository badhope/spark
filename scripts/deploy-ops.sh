#!/usr/bin/env bash
# Deploy Spark through the host-side ops gateway. Unlike deploy-public.sh,
# this does not need inbound SSH: the source tarball is POSTed over HTTPS to
# /_ops/deploy and the host builds/restarts Spark asynchronously.
#
# Usage:
#   scripts/deploy-ops.sh
#   SPARK_OPS_TOKEN=... scripts/deploy-ops.sh
#   SPARK_OPS_TOKEN_FILE=~/.spark_ops_token scripts/deploy-ops.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
URL="${SPARK_OPS_URL:-https://spark.badhope.top/_ops}"
URL="${URL%/}"
STAMP="$(date +%Y%m%d-%H%M%S)"
TAR="/tmp/spark-ops-${STAMP}.tgz"
HEALTH_URL="${URL%/_ops}/"
TOKEN="${SPARK_OPS_TOKEN:-}"
if [[ -z "$TOKEN" ]]; then
  TOKEN_FILE="${SPARK_OPS_TOKEN_FILE:-$HOME/.spark_ops_token}"
  [[ -r "$TOKEN_FILE" ]] && TOKEN="$(tr -d '\n' < "$TOKEN_FILE")"
fi
if [[ -z "$TOKEN" ]]; then
  echo "SPARK_OPS_TOKEN or SPARK_OPS_TOKEN_FILE is required" >&2
  exit 2
fi

echo "==> packaging source"
tar czf "$TAR" \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='.pytest_cache' \
  -C "$ROOT" src pyproject.toml
SHA="$(sha256sum "$TAR" | awk '{print $1}')"

echo "==> posting to ${URL}/deploy"
START="$(curl -fsS -X POST "${URL}/deploy" \
  -H "X-Spark-Ops-Token: ${TOKEN}" \
  -H "Content-Type: application/gzip" \
  -H "X-Spark-Ops-Sha256: ${SHA}" \
  --data-binary "@${TAR}")"
echo "$START"
JOB_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("job",{}).get("id",""))' <<<"$START")"
if [[ -z "$JOB_ID" ]]; then
  echo "ops did not return a job id" >&2
  exit 1
fi

echo "==> waiting for job ${JOB_ID}"
for _ in $(seq 1 60); do
  STATE="$(curl -fsS -H "X-Spark-Ops-Token: ${TOKEN}" "${URL}/deploy/status")"
  STATUS="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("status",""))' <<<"$STATE")"
  echo "  ${STATUS}"
  if [[ "$STATUS" == "done" ]]; then
    curl -fsS -o /dev/null --max-time 10 "$HEALTH_URL"
    echo "deployed: https://spark.badhope.top/ (${STAMP})"
    rm -f "$TAR"
    exit 0
  fi
  if [[ "$STATUS" == "failed" ]]; then
    python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("error") or ""); print((d.get("log") or "")[-4000:])' <<<"$STATE" >&2
    rm -f "$TAR"
    exit 1
  fi
  sleep 10
done
echo "deploy did not finish in 10 minutes" >&2
rm -f "$TAR"
exit 1
