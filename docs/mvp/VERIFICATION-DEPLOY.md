# Spark 生产部署验收（腾讯云 Lighthouse）

- 日期：2026-12-04（UTC+8）
- 实例：`lhins-043wf8p3`，广州，公网 `111.230.73.127`，2C2G / 40GB
- 系统：Ubuntu（实例显示名虽为「宝塔Windows面板-X3xO」）
- 代码：`mvp/1.0`，HEAD `50a9d02`
- 入口：`https://spark.badhope.top`

## 部署内容

1. 同步 `src/` 到 `/opt/spark/src`，旧源码备份为 `/opt/spark/src.bak-20261203-222902`。
2. 保留服务器 `/opt/spark/deploy/spark/.env`，只更新 `Dockerfile`、`compose.yml`、`Caddyfile`。
3. 复用 `/opt/spark/spark-runtime.tar.gz`，在 2C2G 机器上重建 `spark:1.4.0`，未重新解析依赖。
4. 容器 `spark` 以 `127.0.0.1:8011` 发布端口，`caddy` 使用 host 网络监听 80/443。

## 本次修复

首次重建后 `spark` 健康检查通过，但 Caddy 访问上游被 reset。原因是容器内进程绑定 `127.0.0.1`，Docker 端口映射无法把外部流量送到容器回环地址。

已将 Dockerfile 的启动参数改为：

```text
--host 0.0.0.0
```

宿主仍只发布 `127.0.0.1:8011`，公网只经 Caddy 进入。

## DNS

在 DNSPod `badhope.top` 添加：

```text
主机记录：spark
类型：A
记录值：111.230.73.127
TTL：600
```

解析已生效：`spark.badhope.top -> 111.230.73.127`。

## 验收结果

- `docker ps`：`spark` healthy，`spark-caddy` running。
- 容器内 `/app/src/spark/code_intel.py` 存在，`spark` 版本 `1.4.0`。
- 本机 HTTPS：`https_local=200`。
- 本机 HTTP：`308` 跳转 `https://spark.badhope.top/`。
- 服务器走公网 HTTPS：`public_https=200`，证书校验 `verify=0`。
- 响应头：`server: spark`、`via: 1.0 Caddy`、CSP / Permissions-Policy / Referrer-Policy 正常。
- 页面标题：`Spark · AI 编程智能体`。
- Caddy 日志：`certificate obtained successfully`，签发机构 Let's Encrypt。

## 备注

- 未改动旧解析：`badhope.top`、`www`、`dev`、`xingji` 仍指向旧服务器 `83.229.127.54`。
- 服务器 `.env` 仅保留 `SPARK_PUBLIC_URL`，模型凭据等运行时配置未写入仓库。
- 全量测试未在本次部署前重跑；部署验收以容器健康、HTTPS 200、页面可达为准。
