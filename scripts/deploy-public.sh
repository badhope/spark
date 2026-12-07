#!/usr/bin/env bash
# Deploy Spark over plain SSH/rsync, without the Tencent Cloud console.
#
# Usage:
#   scripts/deploy-public.sh
#   SPARK_HOST=ubuntu@111.230.73.127 SPARK_SSH_KEY=~/.ssh/badhope_ops_ed25519 scripts/deploy-public.sh
#   SPARK_SSH_PROXY_COMMAND='openssl s_client -quiet -connect 111.230.73.127:8010 -servername ssh.badhope.top' scripts/deploy-public.sh
#
# The optional proxy command is for networks (like the agent sandbox) whose
# upstream blocks direct TCP/22; ordinary client networks can use plain SSH.
set -euo pipefail

HOST="${SPARK_HOST:-ubuntu@111.230.73.127}"
KEY="${SPARK_SSH_KEY:-$HOME/.ssh/badhope_ops_ed25519}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAMP="$(date +%Y%m%d-%H%M%S)"
TAR="/tmp/spark-src-${STAMP}.tgz"

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -i "$KEY")
if [[ -n "${SPARK_SSH_PROXY_COMMAND:-}" ]]; then
  SSH_OPTS+=(-o "ProxyCommand=${SPARK_SSH_PROXY_COMMAND}")
fi

echo "==> packaging source"
tar czf "$TAR" \
  --exclude='spark-runtime.tar.gz' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='.pytest_cache' \
  -C "$ROOT" src

echo "==> uploading to ${HOST}"
scp "${SSH_OPTS[@]}" "$TAR" "${HOST}:/tmp/spark-src-${STAMP}.tgz"

echo "==> remote backup, extract, build and restart"
ssh "${SSH_OPTS[@]}" "$HOST" "set -e
  stamp='${STAMP}'
  sudo -n mkdir -p /opt/spark/backups
  sudo -n tar czf /opt/spark/backups/src-\$stamp.tar.gz -C /opt/spark/src --exclude=spark/spark-runtime.tar.gz .
  sudo -n tar xzf /tmp/spark-src-\$stamp.tgz -C /opt/spark
  sudo -n docker tag spark:1.5.0-accounts spark:1.5.0-accounts.bak-\$stamp 2>/dev/null || true
  cd /opt/spark
  sudo -n docker build -f deploy/spark/Dockerfile -t spark:1.5.0-accounts .
  cd deploy/spark
  sudo -n docker compose up -d --no-deps spark
  rm -f /tmp/spark-src-\$stamp.tgz
"

echo "==> waiting for health"
for _ in $(seq 1 30); do
  if curl -fsS -o /dev/null --max-time 5 https://spark.badhope.top/; then
    echo "deployed: https://spark.badhope.top/ (${STAMP})"
    exit 0
  fi
  sleep 2
done
echo "deployment finished but health check did not pass in 60s" >&2
exit 1
