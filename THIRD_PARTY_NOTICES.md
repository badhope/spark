# Third-Party Notices

Spark 的**项目自身代码**采用 PolyForm Noncommercial 1.0.0（商用需单独授权，见 `COMMERCIAL-LICENSE.md`）。第三方依赖不因本项目许可证而改变，仍遵循各自的上游许可证。

我们对**直接依赖**的商用可用性做了逐项核查，结果与证据见 [`docs/legal/THIRD_PARTY_LICENSES.md`](docs/legal/THIRD_PARTY_LICENSES.md)。原则如下：

- 默认运行路径只使用 MIT / Apache-2.0 / BSD / ISC / MPL-2.0 / LGPL 等允许商业使用的许可证；
- GPL/AGPL 或元数据不清晰的依赖不进入默认安装，不作为商业发行物的一部分；
- 可选依赖若带 copyleft 义务，会在文档中单独标注，商业部署前必须由法务复核；
- 本项目不提供法律意见。商业发布前请对实际安装闭包重新生成 SBOM 并做一次法务审查。

完整依赖清单以构建时锁文件（`uv.lock` / `web/package-lock.json`）和最终 SBOM 为准，本文件不替代逐项法律审查。
