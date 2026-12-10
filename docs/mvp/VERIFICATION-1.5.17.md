# 1.5.17 验收记录

日期：2026-12-10

## 修复

公网 Spark API 要求 `X-Spark-Token`，而扩展第一版只送浏览器 Cookie，真实请求被 401。现在：

- `Spark: 用配对码登录`：输入服务器上生成的 6 位码，`POST /api/pair/claim`，Token 存 SecretStorage。
- `Spark: 粘贴远程 Token`：已有 Token 直接粘贴。
- 本机账号登录保留为 Cookie + CSRF 回退。

## 验证

```bash
node --check extensions/vscode/extension.js
node --test extensions/vscode/test/*.test.js
```

- 纯函数测试：远程 Token 优先于 Cookie；Cookie 必须带 CSRF；无凭据返回 null。
- 生产实测：容器内铸造配对码 → 公网 `/api/pair/claim` 返回 Token → 带 `X-Spark-Token` 调 `/api/inline_edit` 不再 401（模型侧 429 属于额度，不是鉴权）。
- 未做：真实 VS Code GUI 内点击验收；`.vsix` 打包。
