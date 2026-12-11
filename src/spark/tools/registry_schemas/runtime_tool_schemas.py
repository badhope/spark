"""Tool schema builder runtime_tool_schemas."""

from __future__ import annotations

from typing import Any

from spark.tools import (
    notebook,
)
from spark.tools.registry_base import _schema, _schema_from_model


def runtime_tool_schemas() -> list[dict[str, Any]]:
    return [
            _schema("task",
                "Spawn one or more sub-agents, each with its own context window, to handle self-contained "
                "research or exploration work. Pass 'prompt' for a single sub-agent, or 'tasks' (array of "
                "{prompt}) to run up to 4 sub-agents in parallel - e.g. explore different modules at once. "
                "Optionally pass 'agent' (or per-item 'agent') with a name listed in <available_subagents> "
                "to delegate to a declared specialist sub-agent (its .claude/agents/*.md body becomes its "
                "system prompt and its tools: list restricts its toolset). "
                "Sub-agents have all tools except task; you only receive their final summaries.",
                {"prompt": {"type": "string", "description": "single sub-agent mode: complete instructions"},
                 "agent": {"type": "string", "description": "optional: declared sub-agent name from <available_subagents>"},
                 "tasks": {"type": "array",
                           "description": 'parallel mode: up to 4 items, each {"prompt": "...", optional "agent": "..."}',
                           "items": {"type": "object",
                                     "properties": {"prompt": {"type": "string"},
                                                    "agent": {"type": "string"}},
                                     "required": ["prompt"]}}},
                []),
            _schema("team",
                "Run a small team of 2-4 declared specialists on one shared goal. The main agent is the "
                "team lead: write one goal and a disjoint brief per member. Use 'parallel' (default) for "
                "independent slices; use 'sequential' when member B depends on A's output, because each "
                "finished summary is passed to the next member. Members cannot message each other. "
                "Every member must be named in <available_subagents>; unknown names are rejected. "
                "Returns each member's summary plus a team ledger id for audit.",
                {"goal": {"type": "string", "description": "one shared outcome the whole team must achieve"},
                 "mode": {"type": "string", "enum": ["parallel", "sequential"],
                          "description": "parallel for independent slices; sequential to chain dependent work"},
                 "shared_context": {"type": "string",
                                    "description": "optional facts every member needs (constraints, paths, acceptance checks)"},
                 "members": {"type": "array",
                             "description": "2-4 members, each a declared agent plus its own brief",
                             "items": {"type": "object",
                                       "properties": {"agent": {"type": "string"},
                                                      "brief": {"type": "string"}},
                                       "required": ["agent", "brief"]}}},
                ["goal", "members"]),
            _schema_from_model(
                "read_notebook",
                "Read a Jupyter notebook (.ipynb): list cells with index, type, source and output previews.",
                notebook.ReadNotebookArgs,
            ),
            _schema_from_model(
                "notebook_edit",
                "Replace the source of one cell in a Jupyter notebook (.ipynb) by cell index. Clears that cell's outputs.",
                notebook.NotebookEditArgs,
                descriptions={
                    "cell_type": "optional: change cell to 'code' or 'markdown'"
                },
            ),
            _schema("ask_user",
                "Ask the user a question and wait for the answer. Use this when a "
                "decision genuinely needs their input (ambiguous requirement, a "
                "destructive choice, missing credential) and you cannot infer it "
                "from the repo. Pass 'options' to offer discrete choices; otherwise "
                "the user types free text.",
                {"question": {"type": "string", "description": "what you need to know"},
                 "options": {"type": "array", "items": {"type": "string"},
                             "description": "optional discrete choices"}},
                ["question"]),
            _schema("update_plan",
                "Maintain a visible task plan for complex multi-step work. "
                "Replace the whole plan each time: list every step with its status "
                "(pending / in_progress / completed). Call this whenever the plan changes, "
                "including marking steps done as you finish them.",
                {"steps": {"type": "array",
                           "items": {"type": "object",
                                      "properties": {"title": {"type": "string"},
                                                     "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]}},
                                      "required": ["title"]}}},
                ["steps"]),
            _schema("bg_start",
                "Run a shell command in the background (dev servers, watchers, long builds) and return "
                "immediately with a job_id. Poll progress with bg_output; stop with bg_kill. "
                "The command still passes sandbox policy checks.",
                {"command": {"type": "string"}, "cwd": {"type": "string"}},
                ["command"]),
            _schema("bg_output",
                "Read the accumulated output of a background job started with bg_start. "
                "Returns running state, exit code when finished, and the last N chars of output.",
                {"job_id": {"type": "string"},
                 "tail": {"type": "integer", "description": "chars of output tail, default 8000"}},
                ["job_id"]),
            _schema("bg_kill", "Terminate a running background job started with bg_start.",
                {"job_id": {"type": "string"}}, ["job_id"]),
            _schema("bg_list", "List all background jobs from this server run with their states.",
                {}, []),
    ]
