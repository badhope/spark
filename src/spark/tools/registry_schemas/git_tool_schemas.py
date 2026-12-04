"""Tool schema builder git_tool_schemas."""

from __future__ import annotations

from typing import Any

from spark.tools import (
    gitops,
)
from spark.tools.registry_base import _schema, _schema_from_model


def git_tool_schemas() -> list[dict[str, Any]]:
    return [
            _schema_from_model(
                "git_status",
                "Show git working tree status (branch + changed files) for a repo inside workdir.",
                gitops.GitStatusArgs,
                descriptions={"path": "repo directory, default '.'"},
            ),
            _schema_from_model(
                "git_diff",
                "Show git diff for a repo inside workdir. Use staged=true for staged changes, or ref like 'HEAD~1' to diff against it.",
                gitops.GitDiffArgs,
                descriptions={
                    "path": "repo directory, default '.'",
                    "staged": "show staged changes only",
                    "ref": "optional commit-ish to diff against",
                },
            ),
            _schema_from_model(
                "git_log",
                "Show recent commit history: short hash, author, relative date, subject.",
                gitops.GitLogArgs,
                descriptions={
                    "path": "repo directory, default '.'",
                    "max_count": "default 20, max 100",
                },
            ),
            _schema_from_model(
                "git_branch",
                "Show the current branch name of a repo inside workdir.",
                gitops.GitBranchArgs,
                descriptions={"path": "repo directory, default '.'"},
            ),
            _schema_from_model(
                "git_add",
                "Stage files for commit in a repo inside workdir. Paths are sandbox-checked.",
                gitops.GitAddArgs,
                descriptions={
                    "paths": "files or directories to stage",
                    "path": "repo directory, default '.'",
                },
            ),
            _schema_from_model(
                "git_commit",
                "Commit staged changes with a message. Set add_all=true to stage every change first. "
                "Push/pull/reset stay out of scope - tell the user to run them manually.",
                gitops.GitCommitArgs,
                descriptions={
                    "path": "repo directory, default '.'",
                    "add_all": "stage all changes before committing",
                },
            ),
            _schema_from_model(
                "run_tests",
                "Run the repository's test suite and return pass/fail plus captured output. "
                "Detects pytest / npm test / make test automatically; the command always comes "
                "from repository signals and cannot be overridden. "
                "Use this to close the loop after a code change instead of guessing whether the change works.",
                gitops.RunTestsArgs,
                descriptions={
                    "path": "subdirectory, default '.'",
                    "timeout_sec": "default 600",
                },
                # The documented contract is "detected from repository
                # signals, cannot be overridden"; keep that true in the schema.
                exclude={"command"},
            ),
            _schema_from_model(
                "worktree_list",
                "List git worktrees attached to this repository.",
                gitops.WorktreeListArgs,
                descriptions={"path": "repo directory, default '.'"},
            ),
            _schema_from_model(
                "worktree_create",
                "Create an isolated git worktree on a new branch, so concurrent work does not "
                "disturb the current working tree. Returns the worktree path to operate in.",
                gitops.WorktreeCreateArgs,
                descriptions={
                    "branch": "new branch name, e.g. feature/login",
                    "path": "repo subdirectory, default '.'",
                    "base": "optional base ref",
                },
            ),
            _schema_from_model(
                "worktree_remove",
                "Remove a git worktree previously created by worktree_create.",
                gitops.WorktreeRemoveArgs,
                descriptions={
                    "worktree": "worktree path returned by worktree_create",
                    "force": "remove even when dirty",
                },
            ),
            _schema("task_begin",
                "Open a per-task branch + isolated worktree (git-backed task memory). "
                "Use for multi-step work that should land as one reviewable branch.",
                {"task": {"type": "string", "description": "free-form task id, slugged to a branch"},
                 "path": {"type": "string", "description": "repo subdirectory, default '.'"},
                 "base": {"type": "string", "description": "base ref, default current HEAD"}},
                ["task"]),
            _schema("task_step_commit",
                "Auto-commit one step inside the task worktree, gated by the repo's tests.",
                {"worktree": {"type": "string", "description": "worktree path returned by task_begin"},
                 "step": {"type": "string", "description": "what this step did"},
                 "run_tests": {"type": "boolean", "description": "run the test gate first, default true"},
                 "timeout_sec": {"type": "integer", "description": "default 600"}},
                ["worktree", "step"]),
            _schema("task_finish",
                "Close a task: on success keep the worktree and return merge-back guidance; "
                "on failure force-remove the worktree and abandon the branch.",
                {"worktree": {"type": "string"},
                 "branch": {"type": "string"},
                 "success": {"type": "boolean", "description": "default true"},
                 "abandon_branch": {"type": "boolean", "description": "on failure, also delete the branch (default true)"}},
                ["worktree", "branch"]),
            _schema("load_skill",
                "Load a skill's full content by name. Use this when the system prompt "
                "shows <available_skills> and you need the full instructions for a specific skill. "
                "Returns the skill content to follow.",
                {"name": {"type": "string", "description": "skill name from available_skills"}},
                ["name"]),
            _schema("goal_update",
                "Report progress on the session's active long-range goal (set via /goal). "
                "Replace the whole checklist each time with every item's latest state; "
                "each done item MUST carry verifiable evidence (test output, file path, "
                "command result). Set complete=true only when the evidence gate is satisfied.",
                {"checklist": {"type": "array",
                               "items": {"type": "object",
                                         "properties": {"item": {"type": "string"},
                                                        "done": {"type": "boolean"},
                                                        "evidence": {"type": "string",
                                                                     "description": "verifiable proof: test output, file path, command result"}},
                                         "required": ["item"]}},
                 "note": {"type": "string"},
                 "complete": {"type": "boolean", "description": "declare the goal complete (evidence-gated)"}},
                ["checklist"]),
    ]
