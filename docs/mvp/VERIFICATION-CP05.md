# CP-05 跨平台交付 v1 验收记录

日期：2026-12-03
分支：`mvp/1.0`
范围：Web/CLI 一键安装、自更新、崩溃恢复；签名/公证按平台能力后续补。

## 已交付

### 1. 一键安装

- `scripts/install.sh`（Linux/macOS）：从 GitHub Releases 取本平台产物，必须找到 `SHA256SUMS` 才安装；校验失败即退出；不 sudo，不改系统目录，解压到 `${SPARK_INSTALL_DIR:-$HOME/.local/share/spark}` 并软链到 `~/.local/bin/spark`；支持 `SPARK_VERSION` 固定版本、`SPARK_MIRROR` 内网镜像。
- `scripts/install.ps1`（Windows）：同源 release + SHA256 校验，安装到用户目录。
- `sh -n scripts/install.sh` 语法检查通过。

### 2. 自更新

- `spark update`：`--check` 只查；`--channel stable/canary`；`--api-url` 内网镜像；`--force` 重装。
- 只接受 HTTPS；必须下载 `SHA256SUMS` 并校验；`install_archive` 替换当前可执行文件前保留旧版本备份。
- 源码/pip 安装明确拒绝走二进制自更新，提示 `pip install -U spark-agent`，不假装成功。

### 3. 崩溃恢复

- 持久 `TurnCheckpointer`：审批挂起后新 `AgentLoop`（同库）可 resume；
- 正常 turn 结束清理 checkpoint；
- 丢弃挂起 turn 时登记与 checkpoint 一并清理；
- 工作区检查点回滚测试覆盖“写文件 → checkpoint → 修改 → restore”。

## 测试

| 范围 | 结果 |
| --- | --- |
| `test_updater.py`（版本比较、SHA256、HTTPS、备份替换） | **27 passed**（10.11s） |
| 检查点回滚 + `test_turn_recovery.py` | **6 passed**（9.84s） |
| `sh -n scripts/install.sh` | 通过 |

## 边界

- 本轮没有在真实 GitHub Release 产物上执行 `install.sh` / `install.ps1`；脚本逻辑与语法通过，不等于三平台安装包已验收。
- 没有代码签名 / macOS notarization / Windows Authenticode；v1 只交付“可校验的安装与自更新链路”，签名按平台后续补。
- `spark update` 只对 frozen 打包版生效；源码安装走 pip，这是刻意边界。
- 崩溃恢复验证的是单进程/同库恢复，不是多进程并发或断电级故障注入。
