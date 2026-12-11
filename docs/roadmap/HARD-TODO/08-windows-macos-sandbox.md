# Windows / macOS 强隔离

**状态：** 🟡 v1 已降级，强隔离未做
**为什么难：** Linux 有 bwrap；Windows 目前是 Job Object + 路径白名单，macOS 是 sandbox-exec v1。要做到“进程/文件/网络/凭据”四层强隔离，必须按平台写专项，且要有负向测试证明不是策略层假隔离。

## 需要的前置

- Windows 受限令牌/AppContainer/ACL 方案；
- macOS Seatbelt profile 与网络限制；
- 每平台负向测试（越界读/写/联网/提权）；
- 失败时如实标注隔离等级。

## 最小可交付

1. Windows：受限令牌 + 文件 ACL，越界写拒绝；
2. macOS：Seatbelt 文件写面 + 网络开关；
3. 无法强隔离时明确显示“策略级”，不冒充；
4. 审批/沙箱/网络三层组合测试。

## 完成判据

- 越界读/写/联网测试被拒；
- 正常项目构建不被误杀；
- 隔离等级在状态/UI 可见；
- 负向测试进 CI。

## 相关落点

`src/spark/tools/os_sandbox.py`、`src/spark/sandbox.py`、`src/spark/platform_compat.py`、`tests/test_os_sandbox.py`。
