---
name: Rust 原语开发
description: 开发 spark-exec / spark-index：crate 结构、IPC 协议、沙箱约束、测试与性能口径。用于 W6。
---

# Rust 原语开发

## 结构

```
crates/
├── exec/        PTY、进程组、沙箱、原子写、patch、tokenizer
│   ├── src/
│   └── tests/   escape_cases.rs
└── index/       tree-sitter 解析、符号图、repo map
    ├── src/
    └── tests/   parity_cases.rs
```

## 命令

```bash
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
cargo build --release
```

## IPC 协议（exec）

Unix socket `/run/spark/exec.sock`，一行一个 JSON：

```json
{"id":"1","method":"pty.spawn","params":{"argv":["bash"],"cwd":"/root/spark-dev","cols":120,"rows":30}}
{"id":"1","ok":true,"result":{"pid":1234}}
{"id":"2","method":"sandbox.run","params":{"argv":["ls"],"timeout":5}}
```

规则：

- 每个请求必须有 `id`、`method`、`params`；响应必须回同一个 `id`。
- 超时与取消：`params.timeout_ms`，取消用 `{"method":"cancel","params":{"id":"1"}}`。
- 错误返回 `{"id":"1","ok":false,"error":{"code":"...","message":"..."}}`，不 panic 穿透到连接。

## 安全规则

- 沙箱默认拒绝：越界路径、网络、`fork` 炸弹、设备文件、符号链接逃逸。
- 不做业务判断：哪些路径可写由 Python 的 policy 传入白名单。
- 不读取密钥、不访问数据库、不调用模型。
- 每个拒绝路径都要有对应测试用例（`tests/escape_cases.rs`）。

## 验收口径

- 逃逸测试集全过，比现有 bwrap 多挡至少 3 类攻击。
- 10 万行仓库索引 <3 秒，内存 <100MB。
- 50 个真实仓库与 Python 版结果一致（符号数、边数、定义位置）。
- `clippy -D warnings` 无告警。
