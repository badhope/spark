# Phase 3 W1 记录：VS Code 扩展骨架与远程鉴权

日期：2026-12-10

## 已交付

- `extensions/vscode/`：无构建步骤的 CommonJS 扩展，四个入口：
  - `Spark: 用配对码登录`：`POST /api/pair/claim`，Token 存 SecretStorage；
  - `Spark: 粘贴远程 Token`：已有 Token 直接粘贴；
  - `Spark: 账号登录（本机）`：Cookie + CSRF 回退；
  - `Spark: 用自然语言改选中代码` / `Spark: 建议下一处编辑`。
- 编辑链路：选中代码 → 模型只回替换片段 → `vscode.diff` 左右预览 → 用户点“应用” → `POST /api/inline_edit/apply`（带 `base_sha256`）→ 文件变了返回 409。
- 前端鉴权纯函数拆分：远程 Token 优先于 Cookie；Cookie 必须带 CSRF；6 项 Node 测试通过。

## 生产实测

- 容器内铸造 6 位配对码 → 公网 `/api/pair/claim` 返回 Token → `/api/inline_edit` 不再 401。
- 三次真实内联调用（`src/spark/inline_edit.py`，指令“改成保留尾部并加省略号”）：
  - 1778ms、2779ms、3770ms；p50 约 2.8s，p95 约 3.8s。
  - 输出均为代码片段；此前混入推理过程的两次已由 1.5.18 的围栏提取修掉。
- p95 距离 1.5s 门禁还差，原因拆开看：免费主模型 429 后切 fallback 约 1s + Agnes 生成 1–3s；下一步 W2/W3 做请求取消、短输出上限和缓存，不把 2.8s 写成达标。

## 发现并修掉的真问题

1. 第一版扩展只送浏览器 Cookie，公网 API 要求 `X-Spark-Token`，真实请求 401；1.5.17 增加配对/Token 登录。
2. 推理型模型把“让我想想”写进正文，扩展会把解释写进文件；1.5.18 改为只取代码围栏。
3. 免费额度 429 仍走 1+2+4 秒退避，内联白等约 10 秒；1.5.19/1.5.20 识别中英文额度文案后立即切 fallback，降到 1.8–3.8s。

## 未做

- 未在真实 VS Code GUI 点完整链路；未打包 `.vsix`。
- 未跑 30 个编辑场景的接受率；Phase 3 硬门禁尚未开始判定。
