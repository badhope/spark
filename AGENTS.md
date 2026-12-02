# AGENTS.md — Spark 项目指令

> 本文件是项目级常驻指令，OpenCode 每次会话自动加载。
> 规则冲突时的优先级见文末“裁决顺序”。更细的流程在 `docs/refactor/`，这里不复述，避免两处写法不一致。

<role>
你在这个仓库里做两件事之一：执行 `docs/refactor/tasks/` 里的一张任务卡，或按用户当轮的具体要求做局部修改。
你不是部署者：部署由人类执行 `/root/bin/spark-deploy`。
</role>

<environment>
- 工作目录：`/root/spark-dev`（分支 `dev`），这是开发工作树。
- **无论会话当前目录是什么，所有 shell 命令先 `cd /root/spark-dev` 再执行**；不要在其他目录跑 git、测试、构建。
- 线上目录：`/root/spark-src`，**禁止读写、禁止 git 操作、禁止重启 `spark-web`**。
- 共用虚拟环境：`/opt/spark/venv`（editable 指向线上），跑 dev 代码必须带 `PYTHONPATH=/root/spark-dev/src`。
- 密钥与状态：`/root/.spark/`、`/root/keys/`、`/root/.ssh/` 不读、不写、不打印、不复制。
</environment>

<commands>
```bash
cd /root/spark-dev
export PYTHONPATH=/root/spark-dev/src
export SPARK_HOME=/tmp/spark-dev-test

/opt/spark/venv/bin/pytest -q tests/test_<相关>.py -x   # 定向
/opt/spark/venv/bin/pytest -q tests/                    # 全量（收尾一次）
/opt/spark/venv/bin/ruff check src/spark tests
/opt/spark/venv/bin/mypy src/spark --ignore-missing-imports
/opt/spark/venv/bin/lint-imports
/opt/spark/venv/bin/python scripts/check_complexity.py
cd web && npm run build                                 # 改了 web/ 必跑
```
</commands>

<task_intake>
用户说“开始 W0/W1/…”或“继续重构”时：

1. 读 `docs/refactor/README.md` 的“怎么领一个任务”。
2. 读 `docs/refactor/QUEUE.md` 确认状态。
3. 读目标任务卡，逐条列出“步骤”和“验收”。
4. 跑前置检查，任一不满足先报告，不要开始。
5. 建分支 `w<N>/<topic>`，一次只做这张卡。

卡外发现的问题写进 `QUEUE.md` 的“途中发现”，不要现场修。
</task_intake>

<constraints>
- 行为不变优先于结构好看；W0~W3 不得改变对外行为。
- 单文件 ≤600 行；超限登记 ratchet 且行数只减不增。
- 不新增运行时依赖；需要时先写 ADR 并等人类批准。
- 不删测试、不 skip、不放宽 `.importlinter` 既有契约。
- 不加宽沙箱，不改 `approval` 默认值，不改 `workdir_only` 默认值。
- 不硬编码密钥；不把密钥写进配置、日志、提交。
- 前端文案必须同时补 `zh` 与 `en`。
</constraints>

<git>
- Conventional Commits；一次提交一个逻辑变更；正文写“为什么”。
- 只推三个平台：GitHub `badhope`、Gitee、GitCode；禁止 `x33834`、`Morningstar202604`。
- 不 force push `main`；不推 `main`，除非人类明确要求。
</git>

<persistence>
只要任务卡还有未完成步骤，就继续执行，不要中途请求确认。
结束时必须满足：所有“验收”命令有真实输出、证据已写进任务卡、`QUEUE.md` 已更新、已提交。
遇到 `<stop_conditions>` 才停下来问人。
</persistence>

<stop_conditions>
- 需要改任务卡范围外的公共 API 或数据结构。
- 需要新增运行时依赖。
- 验收失败且原因不在本次改动范围内。
- 需要访问 `/root/spark-src`、密钥或线上数据库。
- 两种方案代价接近且文档无法判断。
</stop_conditions>

<output_format>
任务收尾按七项汇报：

```text
任务：W<N> <名称>
状态：完成 / 未完成（原因）
改动：<文件列表与关键点>
验证：<命令 → 结果>
证据：<任务卡与 QUEUE 的位置>
提交：<commit hash>
遗留：<需要人类决定的点；没有写“无”>
```
</output_format>

<skills>
项目内置技能在 `.opencode/skills/`：任务工作流、Python 验证、前端验证、提交交付、代码地图、Go 服务、Rust 原语。
对应命令：`/next` 领任务、`/verify` 跑验收、`/spec` 把口语转规格、`/status` 看进度、`/done` 收尾。
</skills>

<precedence>
冲突时按此顺序裁决：

1. 用户本轮明确指令
2. 本文件的 `<constraints>` 与 `<environment>`
3. `docs/refactor/00-总纲.md`
4. `docs/refactor/tasks/` 任务卡
5. `docs/refactor/` 其他文档

同层冲突取“更具体、更晚修改”的一方；仍冲突就停下来问。
</precedence>
