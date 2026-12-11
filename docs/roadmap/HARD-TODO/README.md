# 难做目录（HARD-TODO）

这里不是“普通待办”，而是**当前不做、但必须记住**的硬骨头。进入条件：要么需要外部证书/账号/基础设施，要么需要产品决策，要么是跨平台/多人级工程，不能靠一次小迭代假装完成。

## 总表

| # | 项目 | 为什么难 | 前置条件 | 最小可交付 | 建议优先级 |
| --- | --- | --- | --- | --- | --- |
| 1 | [远程/持久 worker](01-remote-persistent-worker.md) | 跨机器执行、断线续跑、隔离、计费、幂等，都是分布式系统问题 | 一台可调度执行机 + 持久队列 + 远程沙箱 | 单租户、单任务远程执行，断线可查、可取消、可回收 | P0 |
| 2 | [MCP OAuth 与工具治理](02-mcp-oauth-governance.md) | OAuth 授权、token 生命周期、工具级配额、撤销与审计，牵涉安全边界 | OAuth provider/回调域名 + 策略模型 | 远程 MCP 只读接入 + OAuth + 工具级 allowlist/配额 | P0 |
| 3 | [跨平台签名与公证](03-cross-platform-signing.md) | Windows 证书、Apple 开发者账号、CI 签名机、时间戳，都是外部依赖 | Authenticode 证书 + Apple Developer + 签名机 | Windows exe 签名；macOS `.app/.dmg` 公证 | P1 |
| 4 | [原生 IDE 深度](04-native-ide-depth.md) | VS Code/JetBrains 各自 API、内联 diff、选区上下文、诊断/测试联动，需真实 GUI 验收 | 真实 IDE 环境 + 扩展市场/签名 | VS Code 原生聊天 + 内联 diff + 选区上下文验收 | P1 |
| 5 | [程序性记忆](05-procedural-memory.md) | 不是存事实，而是从成功任务提炼可复用流程，还要防错误固化 | 任务成功/失败标注 + 记忆评测集 | 从重复任务生成“流程卡”，可检索、可禁用、可回滚 | P1 |
| 6 | [Team Canvas](06-team-canvas.md) | 多专家可视化编排、handoff、预算、失败恢复，是产品形态决策 | 团队运行时稳定 + 产品交互设计 | 只读执行图 + 手动重跑单节点，不做全自动画布 | P2 |
| 7 | [企业多人协作](07-enterprise-collaboration.md) | 共享会话、评论、任务分派、组织权限、计费，属于 B2B 产品 | 多租户控制面 + 组织模型 + 运营规则 | 共享只读会话 + 评论 + 任务分派 | P2 |
| 8 | [Windows/macOS 强隔离](08-windows-macos-sandbox.md) | 各平台内核机制不同，做不到就只能如实降级 | 平台专项工程 + 负向安全测试 | Windows 受限令牌/ACL；macOS Seatbelt 网络+文件边界 | P1 |

## 使用规则

- 不把这里的条目混进“已完成”或“对标完成”。
- 每次版本收口只从里面挑**一个**，有外部前置的先写清楚，不能靠代码层模拟。
- 完成判据必须是可复现的真实验收，不是接口存在。
