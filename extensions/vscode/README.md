# Spark Inline Edit（VS Code）

选中代码，用一句自然语言改；模型只产出替换片段，先给你看左右 diff，点“应用”才写文件。NES 只在命令面板手动触发，不会在你打字时自动弹。

## 安装

```bash
cd extensions/vscode
npx @vscode/vsce package --no-dependencies
code --install-extension spark-inline-0.1.0.vsix
```

还没有 `vsce` 时，也可以直接把本目录复制到 `~/.vscode/extensions/spark-inline`，重启 VS Code。

## 连接

1. 本机 Spark：命令面板运行 `Spark: 账号登录（本机）`，输入 `http://127.0.0.1:8765`、用户名、密码。
2. 远程 Spark：在服务器上生成 6 位配对码（`spark pair`，或本机 Web 的远程配对面板），命令面板运行 `Spark: 用配对码登录`；也可以直接 `Spark: 粘贴远程 Token`。
3. 凭据存进 VS Code SecretStorage；密码不落盘。远程 API 用 `X-Spark-Token`，不再依赖浏览器 Cookie。
4. 远程 Spark 必须用 `https`；本机才允许 `http://127.0.0.1`。

## 用法

- 选中代码 → `Ctrl+Alt+E`（macOS `Cmd+Alt+E`）→ 输入“加上空值保护” → 看 diff → 应用。
- `Spark: 开关 NES`：开启后停笔 0.7s，在普通代码行给灰色建议；`Tab` 接受，`Esc` 忽略。默认关闭，避免偷上下文。
- 命令面板 `Spark: 建议下一处编辑`：手动触发一次，在光标处插入，`Ctrl+Z` 可撤销，不自动保存。
- 手动 Cookie 模式：`Spark: 手动配置连接`，适合 CI 或临时调试。

## 边界

- 不做全量 Tab 补全；NES 只在普通代码行触发，注释、字符串、空行、非代码文件一律不请求模型。
- 应用前后端会校验 `base_sha256` 和选中片段唯一性；文件变了会 409，让你重新生成。
- 扩展不写文件；写操作仍走 Spark 的 sandbox/policy/approval。
