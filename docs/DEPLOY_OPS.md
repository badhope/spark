# Spark 宿主机 ops 网关

`spark-ops` 是跑在宿主机而不是 Spark 容器里的独立小服务，由 Caddy 暴露在
`https://spark.badhope.top/_ops/*`。Spark 容器不存在、构建失败或健康检查不通过时，
它仍然可以查询 Docker 状态并触发一次带校验的重新部署。

## 安装

在宿主机 `/opt/spark` 下执行：

```bash
sudo install -d /opt/spark/ops /opt/spark/backups
sudo install -m 0755 deploy/ops/ops_server.py /opt/spark/ops/ops_server.py
sudo install -m 0644 deploy/ops/spark-ops.service /etc/systemd/system/spark-ops.service
```

首次安装生成 token，并写入只有 root 可读的环境文件：

```bash
TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')
printf 'SPARK_OPS_TOKEN=%s\nSPARK_ROOT=/opt/spark\nSPARK_OPS_TAR_HOSTS=aka.doubaocdn.com\n' "$TOKEN" \
  | sudo tee /opt/spark/ops/ops.env >/dev/null
sudo chmod 600 /opt/spark/ops/ops.env
sudo systemctl daemon-reload
sudo systemctl enable --now spark-ops
```

Caddy 配置已经包含 `/_ops/*` 路由；修改后执行：

```bash
docker exec spark-caddy caddy validate --config /etc/caddy/Caddyfile
docker exec spark-caddy caddy reload --config /etc/caddy/Caddyfile
```

Compose 里的 `caddy` 服务故意不写 `depends_on: spark healthy`。否则主机重启时
Spark 没起来，Caddy 也不会启动，`/_ops` 就跟着不可用；现在 Caddy 独立启动，
Spark 未起时站点返回 502，但 `/_ops/health`、`/_ops/status` 和 `/_ops/recover` 仍可用。

## 使用

```bash
TOKEN=$(sudo cat /opt/spark/ops/ops.env | sed -n 's/^SPARK_OPS_TOKEN=//p')

# 存活检查（公开，不需要 token）
curl https://spark.badhope.top/_ops/health

# Docker 与 Spark 状态
curl -H "X-Spark-Ops-Token: $TOKEN" https://spark.badhope.top/_ops/status

# Spark 被停掉/未启动时，不做构建，直接 compose up 并等待 healthy
curl -X POST -H "X-Spark-Ops-Token: $TOKEN" https://spark.badhope.top/_ops/recover

# 异步部署；只接受 aka.doubaocdn.com 的 HTTPS 源码包
curl -H "X-Spark-Ops-Token: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"tar_url":"https://aka.doubaocdn.com/s/...","sha256":"..."}' \
  https://spark.badhope.top/_ops/deploy

# 查看部署进度与尾部日志
curl -H "X-Spark-Ops-Token: $TOKEN" https://spark.badhope.top/_ops/deploy/status
```

部署流程会备份 `/opt/spark/src`、备份旧镜像 tag、构建、`docker compose up -d` 并等待
`healthy`；任一步失败会恢复源码和旧镜像。部署是异步的，HTTP 请求不会再被
`/api/shell` 的 120 秒客户端超时截断。

仓库里提供了免 SSH 的发布脚本：

```bash
SPARK_OPS_TOKEN_FILE=~/.spark_ops_token scripts/deploy-ops.sh
```

也可以直接 POST 源码 gzip，服务端会校验 tar 路径和可选 sha256：

```bash
curl -X POST https://spark.badhope.top/_ops/deploy \
  -H "X-Spark-Ops-Token: $TOKEN" \
  -H 'Content-Type: application/gzip' \
  -H "X-Spark-Ops-Sha256: $(sha256sum source.tgz | awk '{print $1}')" \
  --data-binary @source.tgz
```

## 边界

- `/_ops/health` 公开，只返回存活和任务状态，不返回容器日志。
- `/_ops/status`、`/_ops/deploy` 必须带 `X-Spark-Ops-Token`。
- 没有任意 shell 接口；只能下载允许域名下的源码包并执行固定部署流程。
- token 只保存在宿主机 `/opt/spark/ops/ops.env`，不写入仓库。
