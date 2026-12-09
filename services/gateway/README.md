# sparkd — Go 边缘网关（生产候选）

> **状态（2026-12-09）：暂停投入，未进生产。** 生产边缘由 Caddy + Python 承载；除非重新立项并完成 W4 的 50 条会话回放与 7 天观察，不再扩功能。

这是 Go 边缘切片：**Go 接管平台外壳，Python worker 一行不改**。已经通过本地测试，但尚未切 nginx、尚未进入生产。

```
client ──▶ sparkd(Go) ──HTTP/SSE──▶ spark web (Python, :8080)
           鉴权 · 限流 · 请求ID · 流式直通 · 优雅退出
```

## 跑起来

```bash
go test ./...                    # 14 个用例：设备令牌/过期/吊销、鉴权、限流、SSE、静态资源、配对、健康检查
go build -o bin/sparkd .

# 本地验证（假 worker）
go run ./cmd/fakeupstream -addr 127.0.0.1:19001 &
./bin/sparkd -addr 127.0.0.1:18081 -upstream http://127.0.0.1:19001 -token sekret

# 接真实的线上实例
./bin/sparkd -addr 127.0.0.1:8081 -upstream http://127.0.0.1:8080 \
  -devices /root/.spark/devices.json -static /root/spark-src/src/spark/web/dist \
  -require-token -token ""
```

参数：`-addr` 监听地址、`-upstream` Python worker、`-token` 设备令牌（空=只允许回环）、
`-rps/-burst` 每 IP 令牌桶。

## 实测（沙箱单机，2026-12-02）

| 指标 | 结果 |
|---|---|
| 单测 | 14/14 通过（含设备令牌过期/吊销与"首帧必须早于回合结束"的流式断言） |
| 非流式并发 | 3,000 请求 / 300 并发，0 失败，6,530 rps，p50 41ms / p95 82ms / p99 105ms |
| SSE 常驻 | 500 条并发流同时保持 3s，0 失败 |
| 进程占用 | RSS 45 MB，10 个 OS 线程（连接是 goroutine，不占线程） |
| 二进制 | 11.1 MB，冷启动 < 100ms |

对比之下，Python 侧是 `ThreadingHTTPServer`：一条 SSE 占一个线程，千级连接就是千级线程。
这里的数字只说明"壳"的容量，不代表真实回合吞吐（那取决于 worker 池）。

## 刻意没做的事

- 不改 `/api` 协议：`httputil.ReverseProxy` + `FlushInterval=-1` 原样透传，Python 仍是事件格式的唯一定义者
- 不引框架：只用 `net/http`，证明外壳不需要 Gin/Chi 也能站住
- `-require-token` 是接 nginx 的安全生产模式：nginx 后所有请求都来自 loopback，不能因此跳过鉴权
- 静态资源只由 `/assets/` 与 `/` 提供；API 仍全量透传 Python
- 不做多租户：`ipLimiter` 是进程内令牌桶，Phase 2 换 Redis/NATS 共享配额
