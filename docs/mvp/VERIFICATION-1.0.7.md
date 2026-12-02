# Spark 1.0.7 验收记录

日期：2026-12-03
分支：`mvp/1.0`
范围：默认执行权限改为全局自动通过；Agent 页审批模式收成一个开关；删除高级审批档案前端入口。

## 1. 自动化

```bash
.venv/bin/python -m pytest \
  tests/test_config_provenance.py \
  tests/test_policy.py \
  tests/test_wildcard_permission.py \
  tests/test_version_consistency.py \
  tests/test_product_positioning.py \
  tests/test_frontend_invariants.py \
  tests/test_mock_demo.py -q
```

结果：**61 passed**。

前端：

```bash
cd web && npm run build
```

结果：构建通过；`check:i18n` 通过；主包 344.48KB（gzip 107.12KB），SettingsModal 44.39KB。

## 2. 浏览器 E2E

Mock provider，桌面 1440×900：

1. 本地配置与默认配置均为 `agent.approval = "full-auto"`。
2. 新建会话，输入 `create file auto-pass-1.0.7.md`。
3. 没有出现审批卡，`write_file` 直接完成，`mock-note.txt` 实际落盘。
4. 截图：`docs/mvp/screenshots/desktop-auto-pass-1.0.7.png`。

可回退路径：

1. 设置 → Agent 关闭“全局自动通过”，保存后配置变为 `suggest`。
2. 新建会话，输入 `create file gated.md`。
3. 出现中风险审批卡，路径 `mock-note.txt`；拒绝后工具记为失败。
4. 恢复 `full-auto`，删除测试文件。

手机 390×844：

- 会话首屏、工具结果与输入区正常，无横向溢出。
- 截图：`docs/mvp/screenshots/mobile-chat-1.0.7.png`。

Agent 设置页：

- “全局自动通过”为唯一执行权限开关；高级页无审批档案。
- 截图：`docs/mvp/screenshots/desktop-agent-1.0.7.png`。

## 3. 未验证

- 真实 Provider：仍只有 Mock 演示，未接真实 Key。
- 物理手机：只在 390×844 浏览器视口验证。
- 服务器部署：本版本不部署。
