# AGENTS.md — Spark 项目指令

## 角色边界（最重要，违反即停止）

- 你在 `/root/spark-dev` 工作（分支 `dev`），这是**开发工作树**。
- `/root/spark-src` 是**线上生产目录**，禁止读取后修改、禁止 git 操作、禁止重启 `spark-web`。
- 部署只由人类执行 `/root/bin/spark-deploy`。你不要运行它，也不要在没有被要求时建议“直接上线”。
- `/root/.spark/`（含 `.env`、`sessions.db`、`devices.json`）、`/root/keys/`、`/root/.ssh/` 一律不读、不写、不打印、不复制。

## 任务来源

- 一切改造按 `docs/refactor/README.md` 的波次执行，**一次只领一个任务卡**，不要跨波次并行。
- 开始前必须读：`docs/refactor/00-总纲.md` + 对应的 `docs/refactor/tasks/W*.md`。
- 完成一个任务后：更新 `docs/refactor/QUEUE.md` 的状态，并把验收命令的真实输出贴到任务卡末尾的“证据”区。
- 需求不明确时先问，不要猜；不要顺手扩大范围。

## 项目技术栈

- 后端：Python 3.12，FastAPI/Starlette + SSE，SQLite（后续迁 Postgres）。
- 前端：TypeScript + React + Vite（`web/`）。
- 迁移目标：Go 负责边缘与控制面，Rust 负责执行与索引（见 `docs/refactor/04-语言迁移.md`）。

## 编码规范

- Python：ruff 规则，行宽 100，`snake_case`，公开函数必须有类型注解。
- TypeScript：2 空格，组件 `PascalCase`，复用已有 hooks 与主题变量。
- 单文件上限 600 行；历史超限文件登记在 `scripts/size-baseline.json`，只减不增。
- 新代码必须落在 `docs/refactor/02-模块化.md` 规定的上下文里，依赖方向不得反向。
- 不新增运行时依赖；确实需要时先写 ADR 并等人类批准。

## 提交规范

Conventional Commits，一次提交一个逻辑变更，正文写“为什么”：

```
refactor(cli): 拆分 queue 命令到独立模块

原 cli.py 单文件 3858 行，queue 分支与运行时启动耦合，
无法单独测试。拆分后命令注册表只保留薄壳。
```

类型：feat / fix / docs / refactor / perf / test / chore / ci / build。

## 测试要求

- 改动相关测试必须跑；每个任务收尾至少跑一次全量。
- 新行为必须带测试；修 bug 先写复现测试。
- 前端改动必须 `cd web && npm run build` 通过。
- 不允许删除或跳过测试来“让它绿”。

## 安全约定

- 不硬编码密钥、密码、token；不把密钥写进配置、日志、提交。
- 不加宽沙箱，不改 `approval` 默认值，不改 `workdir_only` 默认值。
- 不在代码里内置任何公网回调地址。

## 代码同步

- 只推三个平台：GitHub `badhope`、Gitee、GitCode。
- 禁止推到 `x33834`、`Morningstar202604` 两个旧账号。
- 不 force push `main`；推送前先 `git remote -v` 确认。

## 常用命令

```bash
# 测试（必须带 PYTHONPATH，否则会导入线上副本）
cd /root/spark-dev
PYTHONPATH=/root/spark-dev/src SPARK_HOME=/tmp/spark-dev-test \
  /opt/spark/venv/bin/pytest -q tests/

# 只跑相关集
PYTHONPATH=/root/spark-dev/src SPARK_HOME=/tmp/spark-dev-test \
  /opt/spark/venv/bin/pytest -q tests/test_store.py -x

# Lint / 类型 / 分层
/opt/spark/venv/bin/ruff check src/spark tests
/opt/spark/venv/bin/mypy src/spark --ignore-missing-imports
/opt/spark/venv/bin/lint-imports

# 复杂度与文件规模
/opt/spark/venv/bin/python scripts/check_complexity.py

# 前端构建
cd web && npm run build
```

## 与用户沟通

- 用中文；结论先行；给出可执行的下一步。
- 报告进度时说明：改了什么、验证了什么、还剩什么，不要只描述过程。
