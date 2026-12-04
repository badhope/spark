# W4 · Go 边缘（3 周）

## 目标

Go 接管 HTTPS 之后的第一跳：鉴权、限流、SSE 扇出、静态资源、健康检查。Python 继续实现 `/api/*`，**业务逻辑一行不改**。

## 前置

```bash
go version          # 已装 go1.27.4（/usr/local/go，软链 /usr/local/bin/go）
```

起点代码：`services/gateway/`（已有 5 个测试、3,000 请求/300 并发 0 失败、6,530 rps、p50 41ms/p99 105ms、RSS 45MB）。先读它的 `README.md`。

## 步骤

1. **补齐能力**
   - 设备令牌校验（读 `devices.json` 的 SHA-256 摘要，与 Python 同规则）
   - 限流（按 IP + 令牌双维度，令牌桶）
   - SSE 透传与扇出：`Last-Event-ID` 续传、事件顺序严格保持、心跳
   - 静态资源（`web/dist`）直接由 Go 提供，压缩与缓存头
   - `/healthz`（进程级）与 `/readyz`（上游可达）
2. **影子模式**：nginx 把 1% 流量复制到 Go，Go 只记录不返回；对比状态码、首帧延迟、帧数。
3. **灰度**：按设备令牌白名单 5% → 50% → 100%，每次观察 24 小时。
4. **回退开关**：nginx upstream 一键指回 `127.0.0.1:8080`，配置变更单独成文件。

## 验收

```bash
cd services/gateway && go test ./... && go build -o bin/sparkd .
PYTHONPATH=/root/spark-dev/src /opt/spark/venv/bin/python scripts/replay_golden.py --all --via http://127.0.0.1:8088
```

- 网关自身开销 p99 <20ms
- 20 条黄金回放 0 帧差异（事件顺序、载荷、结束标记）
- 1,000 次并发回放 0 失败
- RSS <60MB；连续 7 天 5xx 增量 ≤0.1%
- 回退演练：切回 Python <1 分钟

## 禁止

- 不在 Go 里实现任何业务规则（审批、会话、工具）
- 不改 Python 的 `/api/*` 契约
- 不让 Go 直接读写 `.spark` 下的数据库

## 证据

```text
（待填：压测数据、回放差异数、内存曲线、回退演练记录）
```

## 证据（2026-12-02 影子切片）

```text
cd services/gateway && go test -v ./...   # 12 passed
go vet ./... && go build -o bin/sparkd .
```

真实 worker 冒烟（监听 127.0.0.1:8088，Host=badhope.top）：

```text
root_no_token=200        # Go 直接提供 index
readyz=200               # Python worker 可达
api_no_token=401         # /api/config 无令牌
api_valid_token=200      # 真实配对设备令牌
api_bad_token=401
asset=200, Cache-Control: public, max-age=31536000, immutable
pair_claim=200           # 新设备可经 Go 领取令牌
```

尚未完成：nginx 灰度、SSE 黄金回放 20 条、1,000 并发回放、7 天 5xx 观察。

**切流前必须先改 nginx token 头**：当前 `sites-available/opencode` 用 `proxy_set_header X-Spark-Token <固定值>` 覆盖客户端令牌；切 Go 边缘前改成 `$http_x_spark_token`（无令牌时留空），否则所有设备都会退化成同一个固定身份，吊销和按设备限流失效。

## 证据（2026-12-04 代码收口）

```text
cd services/gateway && go test ./...    # 14 passed
go vet ./... && go build -o /tmp/sparkd .

新增：
- golden_test.go：20 条 W2 golden 经 httptest 网关卡逐帧比对，0 帧差异；
  1,000 个并发回放（20 案例循环）0 失败，0.58s。
- scripts/replay_golden.py --via URL --token ...：可对真实网关做 20 条回放；
  本轮用 fake upstream + sparkd 实测 20/20 passed。

仍未完成（不能标 W4 完成）：
- nginx 1% 影子 → 5%/50%/100% 灰度、7 天 5xx 观察；
- 真实 Python worker 的 1,000 并发回放；
- 生产切流与 <1 分钟回退演练。
```
