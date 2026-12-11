# 原生 IDE 深度

**状态：** ⏸ 可选入口，未验收
**为什么难：** 不是写一个 ACP 桥就结束。VS Code 的聊天面板、内联 diff、选区上下文、诊断/测试联动、NES 都依赖编辑器扩展 API；JetBrains 还要各自的原生 UI。必须真实 IDE 安装、真实模型、真实 diff 验收。

## 需要的前置

- 真实 VS Code / JetBrains 环境；
- 扩展签名/分发渠道；
- 编辑器 API 版本兼容矩阵；
- 真实 GUI 自动化或人工验收脚本。

## 最小可交付

1. VS Code 原生聊天 + 选区上下文 + 内联 diff；
2. 安装 `.vsix` 后能连上本地 Spark；
3. 失败时回退到 Web/CLI，不阻塞主流程；
4. 9 项现有 Node 检查 + 真实 GUI 冒烟。

## 完成判据

- 在干净 VS Code 安装 `.vsix`，选中代码让 Agent 改写，能看到内联 diff 并接受/拒绝；
- JetBrains/Neovim 至少一个真实客户端完成 ACP 会话；
- 卸载/禁用后不影响 Web。

## 相关落点

`extensions/vscode/`、`src/spark/ide.py`、`src/spark/inline_edit.py`、`docs/mvp/PHASE3-CLOSE-2026-12-11.md`。
