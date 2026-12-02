---
name: 提交与交付
description: 按 Conventional Commits 提交，附验收证据，按三平台规则同步。用于每个任务收尾。
---

# 提交与交付

## 提交前检查

```bash
git status --porcelain          # 只应有本次相关文件
git diff --stat                 # 改动规模；>400 行需说明原因
```

- 一个提交只做一件事；拆文件类的机械改动单独提交。
- 不提交 `.env`、`*.db`、`devices.json`、日志、构建缓存。
- 提交信息写“为什么”，不只是“改了什么”。

## 提交格式

```
<type>(<scope>): <subject>

<body：背景、做法、验证方式>
```

`type`：feat / fix / docs / refactor / perf / test / chore / ci / build。

## 证据

每个任务卡末尾必须有：

```text
命令：<原样命令>
输出：<关键行，含 passed/failed 数与耗时>
结论：通过 / 未通过（未通过说明下一步）
```

不要把“已测试”当证据。

## 推送

```bash
git remote -v     # 确认目标
git push origin <branch>
```

- 只允许：GitHub `badhope`、Gitee、GitCode 三个平台。
- 若远端里出现 `x33834`、`Morningstar202604`，停止并报告，不要推。
- 不 force push `main`；不推 `main`，除非人类明确要求合并。
- 推送失败先看是权限、网络还是分支保护，不要反复重试。

## 报告格式（给用户）

1. 结果：完成/未完成，一句话。
2. 改动：文件与关键点。
3. 验证：命令与结果。
4. 风险/遗留：需要人类决定的点。
