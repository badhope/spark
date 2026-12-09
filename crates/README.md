# Rust crates — 实验代码，未接默认路径

> **状态（2026-12-09）：暂停投入。** 这里是从 2026-12-04 保留的 `spark-exec` 与 `spark-index` 代码主干，当前开发机没有 `cargo`，CI 也没有 Rust job；默认 `exec_backend="python"`，Rust 仅接入了可选的 `write_atomic`。除非重新立项、补齐工具链与影子对比，不把这里当成生产已验证能力。

- `exec`：PTY、原子写、diff、Landlock/seccomp、JSON-RPC 的实验实现。
- `index`：多语言索引与 SHA 增量缓存的实验实现。

重新启用前至少需要：

1. CI 安装 Rust 工具链并跑 `cargo test --workspace`；
2. 与 Python 输出做逐字段/逐字节等价对比；
3. 有基准证明切换收益 ≥30%，再切一个调用方。
