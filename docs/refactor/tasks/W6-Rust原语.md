# W6 · Rust 执行原语（4 周）

## 目标

把“真正动手”的部分交给 Rust：PTY、进程组、沙箱、原子写、patch、tokenizer、代码索引。Python 只决定“做什么”，不再亲自执行。

## 前置

```bash
. /root/.cargo/env
rustc --version     # 已装 1.100.1，含 clippy / rustfmt
```

Linux 内核 6.12，`landlock` 与 `seccomp` 均可用。

## 步骤

1. **`spark-exec`**（新 crate，`crates/exec/`）
   - `pty.spawn` / `pty.resize` / `pty.kill`：进程组、信号、终端尺寸
   - `sandbox.run`：Landlock（文件系统）+ seccomp（系统调用）白名单
   - `fs.write_atomic`：临时文件 + rename，保留权限与属主
   - `patch.apply`：统一 diff，校验上下文，冲突即失败
   - `tokens.count`：tiktoken 兼容
   - 协议：JSON-RPC over Unix socket `/run/spark/exec.sock`，请求/响应带 `id`、超时、取消
2. **`spark-index`**（`crates/index/`）
   - tree-sitter 解析 Python/TS/TSX/JS/Go/Rust
   - 符号定义、引用、调用边、repo map
   - 增量：按文件 SHA256 复用
   - 输出 JSON，字段与 Python `symbol_graph.py` 对齐
3. **并行对照**：Python 与 Rust 同时跑，逐仓库比对符号数、边数、命中位置；差异 >0 不切。
4. **切换**：开关 `[flags] exec_backend = "rust" | "python"`，默认 python，灰度到 100% 后删旧实现。
5. **逃逸测试**：把现有沙箱测试集扩成“恶意用例”（越界写、网络、fork bomb、符号链接逃逸），Rust 实现必须全挡。

## 验收

```bash
cargo test --workspace
cargo build --release
PYTHONPATH=/root/spark-dev/src /opt/spark/venv/bin/pytest -q tests/test_sandbox_escape.py
```

- 逃逸测试集全过，且比现有 `bwrap` 实现更严格（多挡至少 3 类）
- 50 个真实仓库索引结果与 Python 版一致（符号数、边数、定义位置）
- 10 万行仓库索引 <3 秒；内存 <100MB
- PTY 交互（`vim`/`top`）可用，`Ctrl-C`、窗口 resize 正确
- patch 应用在 CRLF/BOM/UTF-8 边界用例上全部正确

## 禁止

- 不让 Rust 直接调用 LLM 或读写数据库
- 不在 Rust 里复制业务判断（哪些文件可写由 Python 的 policy 决定）
- 不一次性删掉 Python 实现，先并存一个波次

## 证据

```text
（待填：逃逸用例清单、50 仓对照结果、索引耗时、PTY 手工验证记录）
```

## 环境核查（2026-12-04）

```text
2026-12-04 已安装 rustc 1.75.0 / cargo 1.75.0。
尚未创建 crates/exec 与 crates/index；不写无法验收的空壳。
```

## 实现记录（2026-12-04，代码主干）

```text
Cargo.toml                          workspace：spark-exec / spark-index
crates/exec                         PTY、原子写、统一 diff、token 近似计数、JSON-RPC、Landlock + seccomp
crates/index                        tree-sitter Python/TS/TSX/JS/Go/Rust 符号/调用边/repo 遍历
```

本机验证：

```text
cargo test --workspace              13 passed（exec 6 + sandbox 4 + index 3）
cargo build --release              通过
crates/exec/tests/sandbox.rs        4 passed：正常命令、越界写拒绝、网络 socket 拒绝、符号链接写逃逸拒绝
Python/Rust 四语言夹具               scanned_files=4、symbols=10、calls=6，符号字段和调用边逐项一致
JSON-RPC Unix socket                 ping / fs.write_atomic / tokens.count / pty.spawn / sandbox.run 手工通过
```

未完成：

- ~~精确 tiktoken BPE~~ 已接 `tiktoken-rs`，`tokens.count` 返回 `exact:true`；离线时回退近似并带 `error`。
- 50 个真实仓库对照、10 万行 <3 秒与 <100MB 内存。
- ~~`exec_backend` 开关~~ 已加 `SPARK_EXEC_BACKEND=rust`，`write_file` 走 Unix socket；其余工具/默认灰度未切。
- fork bomb 仅用 RLIMIT_NPROC 4096 限制，未做更细的进程数/CPU 配额。
