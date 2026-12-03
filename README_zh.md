> [English](README.md) | **中文**

<p align="center">
  <a href="https://github.com/badhope/spark/releases/tag/v1.2.0"><img src="brand/hero-zh.webp" alt="Spark — 一个可停止、可回滚、默认自动执行的本地智能体" width="100%"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.2.0-ff7a1a?style=flat-square" alt="version">
  <img src="https://img.shields.io/badge/python-3.11.5%2B-3776ab?style=flat-square" alt="python">
  <img src="https://img.shields.io/badge/license-Noncommercial-17130f?style=flat-square" alt="license">
</p>

<p align="center"><strong>对话为第一界面。默认全局自动通过，安全边界仍然生效。</strong></p>

Spark 1.2 是一个刻意做小、但完整能用的本地 Agent MVP：能对话、能读写代码、默认让工具调用直接执行、能看到 diff、能回滚一轮、手机和桌面都能继续。所有操作都落在你选择的工作目录；它不会把 Mock 伪装成真实模型。

“自动通过”不等于没有边界：deny 规则、保护路径和沙箱仍会拦截危险动作；需要人工确认时，关掉“全局自动通过”即可回到逐项审批。

## 快速开始

```bash
uv sync --python 3.12
uv run spark init          # 填一个 OpenAI 兼容端点和模型
uv run spark web           # 本地打开 127.0.0.1
```

从 Spark 自己的源码目录启动时，工作区会自动切到 `~/SparkProjects`，不会把 Spark 自己的代码交给 Agent；只有明确要开发 Spark 本身时，才显式传 `--workdir .`。

暂时没有 Key？用显式的 Mock 演示，它不会假装在调用真实模型：

```bash
uv run spark web --provider mock --model mock --workdir ~/SparkProjects
# 输入：create file report.md
# 默认全局自动通过：文件直接写入，不弹审批
# 想看审批卡：设置 → Agent 关闭“全局自动通过”，再输入一次
```

## 开发与测试

全量测试需要控制面、办公导出与平台依赖：

```bash
uv sync --python 3.12 --extra dev --extra enterprise --extra office --extra platform
uv run pytest -q
```

## 真实 Provider，不是演示脚本

对话主路径已用外部 OpenAI 兼容端点跑通：模型流式输出、调用 `list_dir`、回填工具结果并给出最终回答。Mock 只保留为离线演示。

<p align="center">
  <img src="docs/mvp/screenshots/desktop-real-external-1.1.1.png" alt="真实 Provider：流式文本与完成的 list_dir 工具调用" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-real-external-1.1.1.png" alt="真实 Provider 在 390×844 视口" width="30%">
</p>

## 内置终端，真实 PTY

工作台多了第三个页签：真实 shell，不是命令日志。浏览器通过 SSE 消费 PTY 字节流，转发按键与窗口尺寸；后端把 shell 的 cwd 限制在会话工作区内。关闭页签会结束 shell，重新打开则新起一个。

<p align="center">
  <img src="docs/mvp/screenshots/desktop-terminal-1.2.0.png" alt="桌面：内置终端执行真实命令" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-terminal-1.2.0.png" alt="手机：390×844 全屏终端" width="30%">
</p>

## 1.2 能做什么

- **对话是唯一的第一界面。** 新建、切换、刷新恢复会话。
- **文件、变更与真实终端共用一个工作台。** 浏览工作区、预览文件、读 diff，或在 PTY 里执行命令。
- **默认全局自动通过。** 写文件、跑命令直接执行；deny 规则、保护路径与沙箱仍然生效。设置里一个开关就能切回逐项审批。
- **每轮都能回滚。** 检查点同时恢复文件与对话。
- **手机和桌面共享一个 loop。** 390×844 与 1440×900 都是正式布局。
- **单端点模型配置。** Provider 预设、Base URL、模型、API Key / 环境变量、推理强度、测试连接。
- **上下文可调。** 自动压缩阈值、上下文预算、保留消息、历史与片段上限。

<p align="center">
  <img src="docs/mvp/screenshots/desktop-cleanup-1.0.8.png" alt="默认全局自动通过：write_file 直接完成" width="76%">
</p>

<p align="center"><sub>桌面：输入写文件任务后直接执行，不再弹审批；工作台仍能看到变更。</sub></p>

## 默认自动，不等于没有边界

<p align="center">
  <img src="docs/mvp/screenshots/desktop-agent-1.0.8.png" alt="Agent 设置里的全局自动通过开关" width="76%">
</p>

“全局自动通过”是 Agent 页唯一的执行权限开关。开启后所有工具调用直接执行；关闭后写文件与命令逐项审批。审批卡没有消失，只是不再挡在默认路径上。

真正的安全边界留在下面三层：deny 规则、保护路径、沙箱。自动通过不会绕过它们。

<p align="center">
  <img src="docs/mvp/screenshots/mobile-cleanup-1.0.8.png" alt="手机会话：自动执行后的工具结果" width="30%">
</p>

## 1.2 暂不包含

1.0 把旧的 0.x 界面撤掉，而不是留着一半能用。浏览器自动化、执行图、MCP 市场、Skills、Prompts、插件、记忆、知识库、Wiki、自动化、队列/成本面板、Turn 回放、多模型档案、远程配对都**不在本版本**。后续 minor 会以完整切片接回，每块都有自己的测试与验收。

当前空白：

- 外部真实 Provider 已用公开匿名 OpenAI 兼容端点跑通：流式回复、工具调用与最终回答都走真实模型。带配额、计费与区域网络的商业账号仍是另一项验收。
- 内置终端在桌面与 390×844 视口验证，未上真机。终端命令按设计不走逐项审批；shell cwd 仍限制在工作区内。
- 本版本不部署服务器。

## 版本节奏

- `1.0.x` — patch：删死面、收紧 MVP、修行为。
- `1.2.0` — minor：接回内置终端这一完整切片。
- `1.3.0` — minor：接回下一个完整能力切片。
- `2.0.0` — major：换一层或换一个产品面。

规则见 [`docs/rebuild/VERSIONING.md`](docs/rebuild/VERSIONING.md) 与 [`docs/mvp/SCOPE.md`](docs/mvp/SCOPE.md)。验收见 [`docs/mvp/VERIFICATION-1.2.0.md`](docs/mvp/VERIFICATION-1.2.0.md)。

## 安全与许可证

写操作走沙箱，保护路径保持保护，失败回合可回滚；默认自动通过仍受 deny 规则约束。源码按 **PolyForm Noncommercial License 1.0.0** 提供；商用需单独授权，见 [`COMMERCIAL-LICENSE.md`](COMMERCIAL-LICENSE.md) 与 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
