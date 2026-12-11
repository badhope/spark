# 跨平台签名与公证

**状态：** ⏸ 外部条件阻塞
**为什么难：** Windows Authenticode 需要证书与时间戳服务；macOS 需要 Apple Developer 账号、codesign、notarytool、staple。没有这些，代码层无法伪造“已签名”。

## 需要的前置

- Windows 代码签名证书；
- Apple Developer Program；
- 一台可联网的签名机/CI runner；
- 发布资产的 SHA256 与签名校验流程。

## 最小可交付

1. Windows exe/zip 内二进制 Authenticode 签名，`signtool verify /pa` 通过；
2. macOS `.app` + `.dmg`，codesign + notarytool + staple；
3. `spctl --assess` 通过，Gatekeeper 无警告；
4. 更新器拒绝坏签名。

## 完成判据

- 在干净 Windows/macOS 机器上安装，不出现 SmartScreen/Gatekeeper 拦截；
- 签名证书指纹、构建来源、SBOM 可查；
- 三平台产物 SHA256 与签名都校验。

## 相关落点

`.github/workflows/release.yml`（历史）、`scripts/install.sh`、`scripts/install.ps1`、`updater.py`、`sbom.py`。
