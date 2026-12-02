---
name: Go 服务开发
description: 开发 spark 的 Go 边缘/控制面：目录、构建、测试、日志、优雅退出与边界规则。用于 W4/W5。
---

# Go 服务开发

## 位置

| 模块 | 目录 | 说明 |
|---|---|---|
| 边缘网关 | `spike/gateway/`（W4 起点） | 鉴权、限流、SSE、静态资源 |
| 控制面 | `services/control/`（W5 新建） | 会话、队列、租约、配额 |

Go 代码不回写 Python 业务逻辑；它只做“连接与状态”。

## 命令

```bash
cd spike/gateway
gofmt -l .            # 必须为空
go vet ./...
go test ./... -race
go build -trimpath -ldflags="-s -w" -o bin/sparkd .
./bin/sparkd --help
```

## 代码规则

- 每个包一个职责；`main` 只做装配，不写业务。
- 错误必须带上下文（`fmt.Errorf("...: %w", err)`），不吞错。
- 日志用 `log/slog`，JSON 输出，字段固定：`request_id`、`session_id`、`status`、`dur_ms`。
- 所有 server 支持 `context` 取消与 `SIGTERM` 优雅退出（10 秒 drain）。
- 超时、重试、并发上限都显式配置，不用隐式默认。
- 不直接读写 `/root/.spark` 下的 SQLite；需要数据走 Python 提供的内部接口或 Postgres。

## 验收口径

- `gofmt` 无输出、`go vet` 无告警、`go test -race` 全过。
- 二进制 ≤15MB（`-ldflags="-s -w"`）。
- 压测：3,000 请求 / 300 并发 0 失败；p99 开销 <20ms；RSS <60MB。
- 回退开关存在且演练过一次。
