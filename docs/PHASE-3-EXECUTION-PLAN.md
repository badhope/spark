# Phase 3 执行计划：编辑器桥接（4 周，已降级为可选入口）

> **2026-12-10 优先级修订：** 用户质疑“我们是开发 Agent，为什么主线是 VS Code”。该质疑成立：编辑器扩展只是入口，不是 Agent 本体。VS Code 桥接保留为可选入口，不再占用 Phase 3 主线；主线转为 Agent 核心能力与模型可用性（全模型扫描、轮换池、长任务、成本）。下文保留为已经完成的 W1–W3 记录。

目标：把 Spark 从“浏览器里的 Agent 工作台”接进编辑器，先做**选中代码 → 自然语言改**与 **NES 下一处编辑**，不做全量 Tab 补全。模型输出只作为内联 diff 预览，用户显式接受后才通过 `WorkspaceEdit` 落盘，禁止扩展直接写文件。

## 1. 过门指标（硬门禁）

| 指标 | 目标 | 测量方式 |
|---|---|---|
| 内联编辑接受率 | ≥25% | 30 个固定编辑场景，真人逐条接受/拒绝；同一场景最多两次尝试 |
| 内联编辑 p95 | ≤1.5s | 从请求发出到 diff 可渲染；本机 + 生产各 30 次真实模型调用 |
| 聊天面板回归 | 0 | `pytest tests/test_web* tests/test_inline_edit.py`、前端 `tsc -b && vite build` |
| NES 误报 | ≤20% | 20 个“不应出现建议”的场景（光标在字符串/注释/空行） |
| Tab 补全 | 不立项 | 只有上述接受率与延迟达标，且真实日活使用率≥20%，才进入下一阶段评估 |

## 2. 交付物

1. `extensions/vscode/`：VS Code 扩展（无构建步骤的 CommonJS，减少安装门槛）。
   - `spark.editSelection`：选中代码 + 指令 → `POST /api/inline_edit` → 内联 diff → 接受后 `POST /api/inline_edit/apply`。
   - `spark.nextEdit`：光标上下文 → `mode=nes` → 小范围建议；`Esc` 取消，`Tab` 接受。
   - 连接设置：`spark.baseUrl`；远程用 6 位配对码换 `X-Spark-Token`（存 SecretStorage），本机账号登录用 Cookie + CSRF 回退；只允许 http://127.0.0.1 或 https。
2. `evals/inline/`：30 个编辑场景（Python/TypeScript/Go 各 10），含期望替换片段与“不应触发”的 20 个 NES 反例。
3. `scripts/bench_inline.py`：调真实 provider，记录首字节、完整响应、接受率、p50/p95；输出 JSON。
4. 诊断：扩展把 `/api/inline_edit` 的 4xx/5xx 映射为编辑器状态栏错误，不弹 loop。

## 3. 四周节奏

| 周 | 主任务 | 周末证据 |
|---|---|---|
| W1 | 扩展骨架、连接与鉴权、editSelection 端到端、diff 预览/应用 | 本地 VS Code 手动跑通 3 个场景；`node --check`；接口契约测试 |
| W2 | NES 触发、取消、防抖、误报抑制；30 场景集 | NES 20 反例误报≤20%；30 场景基线 |
| W3 | 延迟与流式优化；诊断；失败降级 | p50/p95 原始 JSON；聊天零回归 |
| W4 | 真人接受率评审、文档、打包 `.vsix` | 接受率≥25%、p95≤1.5s 或写清未达标原因 |

## 4. 约束

- 不新起后端服务；扩展只调现有 `/api/inline_edit`、`/api/inline_edit/apply`。
- 不在扩展里保存模型密钥；远程 Token 与本地 Cookie 只存 VS Code SecretStorage，不写设置文件。
- 不把模型输出直接写文件；apply 必须带 `base_sha256`，文件变了返回 409 并让用户重选。
- 不在 Phase 3 做完整 Tab 补全；补全需要单独门禁与 GPU 预算。
