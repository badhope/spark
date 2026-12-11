# Phase 3 编辑器桥接收口（可选入口）

## 结论

Phase 3 不再占主线，按用户 2026-12-10 的降级决策收口为**可选入口**，代码和 `.vsix` 保留，不删除、不再扩功能。此次只做可重复验证，不把“代码存在”写成“真实 VS Code 客户端已验收”。

## 交付物

- `extensions/vscode/`：Spark Inline Edit 扩展，含配对/Token/账号登录、选区自然语言改写、diff 预览后显式应用、手动 NES、NES 统计。
- `extensions/vscode/dist/spark-inline-0.1.0.vsix`：离线打包产物，保留在仓库。
- `extensions/vscode/lib/nes.js`：纯函数守卫，拒绝注释、字符串、空行、非代码语言、空选区、非法偏移。
- `extensions/vscode/test/`：9 项 Node 测试。

## 本次验证

```bash
cd extensions/vscode
npm run check
```

结果：`node --check extension.js` 通过，`node --test test/*.test.js` **9 passed**。

覆盖：

- HTTPS 基址接受，明文 HTTP 仅 loopback；
- 远程 Token 优先于 Cookie，Cookie 路径带 CSRF；
- NES 负例全部抑制，普通代码行可触发，字符串内光标抑制；
- 扩展入口语法检查通过。

## 未做 / 不能冒充

- 未在真实 VS Code GUI 安装 `.vsix` 走完整“选中→模型改写→diff→应用”链路；当前环境没有可驱动的 VS Code 客户端。
- 未验证真实模型的内联改写与 NES 接受率；Phase 3 主线已降级，不再以该指标占发布门禁。
- 未上架市场，未做签名/公证；这些属于分发链，不属于 Agent 核心。

## 维护

代码保留，后续如重启 Phase 3，按 `docs/mvp/PHASE3-W1.md`、`W2`、`W3` 的验收项继续；在此之前不新增编辑器功能。
