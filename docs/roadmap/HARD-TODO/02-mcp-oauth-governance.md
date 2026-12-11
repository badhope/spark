# MCP OAuth 与工具治理

**状态：** ⏸ 未排期（需要 OAuth 与治理规则）
**为什么难：** 现在 MCP 支持 stdio/SSE/streamable_http，但认证主要是静态 header/env；远程 MCP 一旦要 OAuth，就涉及授权回调、token 刷新、撤销、按 server/按工具的权限与配额，以及第三方工具输出的信任边界。

## 需要的前置

- OAuth provider 与回调域名；
- 按 server 的凭据存储（优先 Keyring/加密存储）；
- 工具级 allowlist、配额、熔断、审计；
- 撤销与重新授权流程。

## 最小可交付

1. 远程 MCP 只读接入 + OAuth PKCE；
2. token 不落日志，刷新失败明确提示；
3. 按 server 的 allowlist 与工具级禁用；
4. 调用审计：server、tool、耗时、结果、拒绝原因；
5. 撤销后下一次调用立即失败，不靠重启。

## 完成判据

- 真实 OAuth MCP server 完成授权、调用、刷新、撤销；
- 越权工具调用被拒绝且有审计；
- 单个 server 故障不影响其他 server；
- 冷启动/调用 p95 有数据。

## 相关落点

`src/spark/tools/mcp_bridge.py`、`src/spark/mcp_registry.py`、`src/spark/secrets.py`、`src/spark/web/_handlers_*`。
