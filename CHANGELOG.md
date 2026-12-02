# Changelog

本项目从 `1.0.0` 起按“大版本换层、小版本加能力、补丁修行为”推进。
旧的 `0.x` 记录归档在 [`docs/archive/CHANGELOG-0.x.md`](docs/archive/CHANGELOG-0.x.md)，不再作为当前发布线。

## [1.0.0] - 2026-12-03

### Changed

- **新主版本：MVP 1.0 基线。** 产品面收敛为“对话优先”的本地 Agent：会话、流式对话、模型配置、审批、文件/命令工具、检查点。
- 版本规则改为三档：`1.0.x` 修行为，`1.x.0` 加一个完整能力切片，`x.0.0` 替换一层/一个产品面。
- 许可证为 PolyForm Noncommercial 1.0.0；商用需单独授权。
- 服务器已下线，不再以线上部署作为验收前提；验收改为本地构建 + 浏览器主路径。

### Removed

- VS Code 扩展、`verify_vscode.py`、版本锁测试。
- 旧 `MobileShell`、`BrowserModal`、`FileViewer`、`api/schema.ts`、Orval/OpenAPI 快照。
- GitHub 自动发布、自动合并、镜像、自动部署流水线。

### Docs

- 新增 `docs/mvp/SCOPE.md`（MVP 范围）、`docs/rebuild/VERSIONING.md`（版本规则）、`docs/rebuild/STATUS.md`（清理状态）。
- 新增 L0-L9 分层、模块映射、语言迁移矩阵、积木重建顺序。
