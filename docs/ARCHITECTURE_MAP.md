# Spark 架构图

> 由 `scripts/arch_map.py` 生成，勿手改。

## 上下文

| 上下文 | 模块数 |
|---|---:|
| `__main__` | 1 |
| `a2a_server` | 1 |
| `acp_compat` | 1 |
| `acp_server` | 1 |
| `adapters` | 22 |
| `agents` | 1 |
| `app` | 11 |
| `asyncutil` | 1 |
| `audit` | 1 |
| `automations` | 1 |
| `autopilot` | 1 |
| `brand` | 1 |
| `browser_policy` | 1 |
| `builtin_content` | 1 |
| `capabilities` | 1 |
| `cli` | 1 |
| `code_intel` | 1 |
| `config` | 1 |
| `config_loader` | 1 |
| `config_models` | 1 |
| `config_writer` | 1 |
| `control` | 21 |
| `core` | 23 |
| `desktop` | 1 |
| `desktop_main` | 1 |
| `domain` | 5 |
| `edit` | 4 |
| `entrypoint` | 1 |
| `errors` | 1 |
| `evals` | 6 |
| `exec_backend` | 1 |
| `git_memory` | 1 |
| `hooks` | 1 |
| `ide` | 1 |
| `inline_edit` | 1 |
| `jsonio` | 1 |
| `knowledge` | 1 |
| `local_models` | 1 |
| `lsp` | 7 |
| `mcp_expose` | 1 |
| `mcp_metrics` | 1 |
| `mcp_registry` | 1 |
| `memory` | 5 |
| `model_catalog` | 1 |
| `models` | 1 |
| `onboard` | 1 |
| `opencode_compat` | 1 |
| `otel` | 1 |
| `platform` | 5 |
| `platform_compat` | 1 |
| `plugin_api` | 1 |
| `plugin_trust` | 1 |
| `plugins` | 1 |
| `policy` | 1 |
| `ports` | 10 |
| `pr` | 1 |
| `proc` | 1 |
| `providers` | 12 |
| `pty` | 1 |
| `relay` | 1 |
| `repo_map` | 1 |
| `review` | 1 |
| `root` | 1 |
| `sandbox` | 1 |
| `sanitize` | 1 |
| `sbom` | 1 |
| `secrets` | 1 |
| `selfheal` | 1 |
| `semantic_index` | 1 |
| `skills` | 1 |
| `slash` | 1 |
| `store` | 1 |
| `structured` | 1 |
| `symbol_graph` | 1 |
| `task_queue` | 1 |
| `textutil` | 1 |
| `tools` | 44 |
| `transport` | 21 |
| `tui` | 3 |
| `updater` | 1 |
| `web` | 45 |
| `wiki` | 1 |
| `workbench` | 1 |
| `workflow` | 1 |

## 依赖边

```mermaid
graph LR
  n___main__["__main__"]
  n_a2a_server["a2a_server"]
  n_acp_compat["acp_compat"]
  n_acp_server["acp_server"]
  n_adapters["adapters"]
  n_agents["agents"]
  n_app["app"]
  n_asyncutil["asyncutil"]
  n_audit["audit"]
  n_automations["automations"]
  n_autopilot["autopilot"]
  n_brand["brand"]
  n_browser_policy["browser_policy"]
  n_builtin_content["builtin_content"]
  n_capabilities["capabilities"]
  n_cli["cli"]
  n_code_intel["code_intel"]
  n_config["config"]
  n_config_loader["config_loader"]
  n_config_models["config_models"]
  n_config_writer["config_writer"]
  n_control["control"]
  n_core["core"]
  n_desktop["desktop"]
  n_desktop_main["desktop_main"]
  n_domain["domain"]
  n_edit["edit"]
  n_entrypoint["entrypoint"]
  n_errors["errors"]
  n_evals["evals"]
  n_exec_backend["exec_backend"]
  n_git_memory["git_memory"]
  n_hooks["hooks"]
  n_ide["ide"]
  n_inline_edit["inline_edit"]
  n_jsonio["jsonio"]
  n_knowledge["knowledge"]
  n_local_models["local_models"]
  n_lsp["lsp"]
  n_mcp_expose["mcp_expose"]
  n_mcp_metrics["mcp_metrics"]
  n_mcp_registry["mcp_registry"]
  n_memory["memory"]
  n_model_catalog["model_catalog"]
  n_models["models"]
  n_onboard["onboard"]
  n_opencode_compat["opencode_compat"]
  n_otel["otel"]
  n_platform["platform"]
  n_platform_compat["platform_compat"]
  n_plugin_api["plugin_api"]
  n_plugin_trust["plugin_trust"]
  n_plugins["plugins"]
  n_policy["policy"]
  n_ports["ports"]
  n_pr["pr"]
  n_proc["proc"]
  n_providers["providers"]
  n_pty["pty"]
  n_relay["relay"]
  n_repo_map["repo_map"]
  n_review["review"]
  n_root["root"]
  n_sandbox["sandbox"]
  n_sanitize["sanitize"]
  n_sbom["sbom"]
  n_secrets["secrets"]
  n_selfheal["selfheal"]
  n_semantic_index["semantic_index"]
  n_skills["skills"]
  n_slash["slash"]
  n_store["store"]
  n_structured["structured"]
  n_symbol_graph["symbol_graph"]
  n_task_queue["task_queue"]
  n_textutil["textutil"]
  n_tools["tools"]
  n_transport["transport"]
  n_tui["tui"]
  n_updater["updater"]
  n_web["web"]
  n_wiki["wiki"]
  n_workbench["workbench"]
  n_workflow["workflow"]
  n___main__ -->|1| n_cli
  n_a2a_server -->|1| n_config
  n_a2a_server -->|1| n_core
  n_a2a_server -->|1| n_errors
  n_a2a_server -->|1| n_providers
  n_a2a_server -->|1| n_sandbox
  n_a2a_server -->|1| n_store
  n_a2a_server -->|1| n_tools
  n_acp_server -->|1| n_acp_compat
  n_acp_server -->|1| n_asyncutil
  n_acp_server -->|1| n_config
  n_acp_server -->|1| n_core
  n_acp_server -->|1| n_models
  n_acp_server -->|1| n_providers
  n_acp_server -->|1| n_sandbox
  n_acp_server -->|1| n_store
  n_acp_server -->|2| n_tools
  n_adapters -->|3| n_browser_policy
  n_adapters -->|1| n_config
  n_adapters -->|1| n_knowledge
  n_adapters -->|1| n_model_catalog
  n_adapters -->|7| n_models
  n_adapters -->|1| n_policy
  n_adapters -->|1| n_textutil
  n_adapters -->|5| n_tools
  n_agents -->|1| n_skills
  n_app -->|10| n_domain
  n_app -->|1| n_ports
  n_audit -->|1| n_config
  n_audit -->|1| n_sanitize
  n_autopilot -->|1| n_proc
  n_autopilot -->|1| n_sandbox
  n_autopilot -->|1| n_tools
  n_builtin_content -->|1| n_plugins
  n_cli -->|1| n_brand
  n_cli -->|1| n_config
  n_cli -->|1| n_core
  n_cli -->|1| n_errors
  n_cli -->|1| n_onboard
  n_cli -->|3| n_providers
  n_cli -->|1| n_sandbox
  n_cli -->|1| n_store
  n_cli -->|3| n_tools
  n_cli -->|2| n_transport
  n_cli -->|1| n_tui
  n_config -->|1| n_capabilities
  n_config -->|1| n_errors
  n_config -->|3| n_platform
  n_config -->|1| n_platform_compat
  n_config -->|1| n_proc
  n_config_loader -->|1| n_platform
  n_config_models -->|1| n_platform
  n_config_writer -->|1| n_platform
  n_control -->|1| n_adapters
  n_control -->|4| n_config
  n_control -->|2| n_core
  n_control -->|2| n_providers
  n_control -->|1| n_sandbox
  n_control -->|2| n_store
  n_control -->|1| n_tools
  n_core -->|2| n_agents
  n_core -->|1| n_asyncutil
  n_core -->|7| n_capabilities
  n_core -->|8| n_config
  n_core -->|1| n_hooks
  n_core -->|1| n_knowledge
  n_core -->|14| n_models
  n_core -->|2| n_otel
  n_core -->|1| n_plugins
  n_core -->|2| n_policy
  n_core -->|5| n_providers
  n_core -->|1| n_repo_map
  n_core -->|2| n_sandbox
  n_core -->|1| n_semantic_index
  n_core -->|1| n_skills
  n_core -->|3| n_store
  n_desktop -->|1| n_web
  n_desktop_main -->|1| n_config
  n_desktop_main -->|1| n_desktop
  n_domain -->|1| n_errors
  n_domain -->|1| n_models
  n_edit -->|1| n_errors
  n_edit -->|1| n_models
  n_edit -->|1| n_ports
  n_edit -->|1| n_repo_map
  n_edit -->|1| n_sandbox
  n_edit -->|1| n_tools
  n_entrypoint -->|1| n_brand
  n_entrypoint -->|1| n_cli
  n_evals -->|1| n_config
  n_evals -->|1| n_core
  n_evals -->|1| n_models
  n_evals -->|1| n_proc
  n_evals -->|2| n_providers
  n_evals -->|1| n_sandbox
  n_evals -->|1| n_store
  n_evals -->|1| n_tools
  n_git_memory -->|1| n_models
  n_git_memory -->|1| n_ports
  n_git_memory -->|1| n_proc
  n_git_memory -->|1| n_tools
  n_hooks -->|1| n_proc
  n_ide -->|1| n_errors
  n_inline_edit -->|1| n_models
  n_knowledge -->|1| n_asyncutil
  n_knowledge -->|1| n_jsonio
  n_knowledge -->|1| n_memory
  n_knowledge -->|1| n_textutil
  n_local_models -->|1| n_config
  n_lsp -->|1| n_models
  n_lsp -->|2| n_sandbox
  n_lsp -->|2| n_tools
  n_mcp_expose -->|1| n_config
  n_mcp_expose -->|1| n_models
  n_mcp_expose -->|1| n_policy
  n_mcp_expose -->|1| n_sandbox
  n_mcp_expose -->|1| n_tools
  n_memory -->|1| n_asyncutil
  n_memory -->|1| n_capabilities
  n_memory -->|2| n_config
  n_memory -->|1| n_providers
  n_memory -->|1| n_sanitize
  n_memory -->|1| n_structured
  n_memory -->|1| n_textutil
  n_onboard -->|1| n_brand
  n_onboard -->|1| n_config
  n_onboard -->|1| n_local_models
  n_onboard -->|1| n_otel
  n_onboard -->|1| n_web
  n_opencode_compat -->|1| n_agents
  n_opencode_compat -->|1| n_skills
  n_platform -->|1| n_browser_policy
  n_platform -->|3| n_capabilities
  n_platform -->|2| n_errors
  n_platform -->|1| n_platform_compat
  n_platform -->|2| n_secrets
  n_plugin_api -->|1| n_domain
  n_plugin_api -->|1| n_ports
  n_plugin_trust -->|1| n_config
  n_plugin_trust -->|1| n_jsonio
  n_plugins -->|1| n_config
  n_plugins -->|1| n_errors
  n_plugins -->|1| n_hooks
  n_plugins -->|1| n_models
  n_plugins -->|1| n_plugin_trust
  n_plugins -->|1| n_proc
  n_policy -->|1| n_config
  n_policy -->|1| n_models
  n_ports -->|4| n_domain
  n_pr -->|1| n_config
  n_pr -->|1| n_errors
  n_pr -->|1| n_proc
  n_proc -->|1| n_platform_compat
  n_providers -->|4| n_capabilities
  n_providers -->|4| n_config
  n_providers -->|2| n_errors
  n_providers -->|2| n_local_models
  n_providers -->|5| n_models
  n_providers -->|1| n_otel
  n_repo_map -->|1| n_proc
  n_repo_map -->|1| n_symbol_graph
  n_review -->|1| n_proc
  n_sandbox -->|1| n_config
  n_sandbox -->|1| n_errors
  n_sandbox -->|1| n_platform_compat
  n_selfheal -->|1| n_config
  n_selfheal -->|1| n_proc
  n_selfheal -->|1| n_tools
  n_semantic_index -->|1| n_jsonio
  n_semantic_index -->|1| n_knowledge
  n_semantic_index -->|1| n_ports
  n_semantic_index -->|1| n_textutil
  n_slash -->|1| n_models
  n_slash -->|1| n_opencode_compat
  n_slash -->|1| n_plugins
  n_slash -->|1| n_ports
  n_slash -->|1| n_skills
  n_slash -->|1| n_tools
  n_store -->|9| n_adapters
  n_structured -->|1| n_capabilities
  n_tools -->|12| n_adapters
  n_tools -->|3| n_config
  n_tools -->|1| n_core
  n_tools -->|1| n_edit
  n_tools -->|3| n_errors
  n_tools -->|1| n_exec_backend
  n_tools -->|4| n_lsp
  n_tools -->|20| n_models
  n_tools -->|2| n_platform_compat
  n_tools -->|1| n_policy
  n_tools -->|11| n_ports
  n_tools -->|1| n_pr
  n_tools -->|5| n_proc
  n_tools -->|3| n_sandbox
  n_tools -->|1| n_semantic_index
  n_tools -->|1| n_skills
  n_tools -->|1| n_symbol_graph
  n_transport -->|1| n_a2a_server
  n_transport -->|1| n_acp_server
  n_transport -->|2| n_agents
  n_transport -->|1| n_asyncutil
  n_transport -->|1| n_autopilot
  n_transport -->|1| n_brand
  n_transport -->|12| n_cli
  n_transport -->|1| n_code_intel
  n_transport -->|5| n_config
  n_transport -->|1| n_control
  n_transport -->|2| n_core
  n_transport -->|1| n_desktop
  n_transport -->|12| n_errors
  n_transport -->|1| n_git_memory
  n_transport -->|1| n_ide
  n_transport -->|1| n_inline_edit
  n_transport -->|1| n_mcp_expose
  n_transport -->|1| n_mcp_registry
  n_transport -->|2| n_onboard
  n_transport -->|1| n_opencode_compat
  n_transport -->|1| n_plugin_trust
  n_transport -->|1| n_plugins
  n_transport -->|1| n_pr
  n_transport -->|7| n_providers
  n_transport -->|1| n_relay
  n_transport -->|1| n_review
  n_transport -->|1| n_sandbox
  n_transport -->|1| n_sbom
  n_transport -->|1| n_slash
  n_transport -->|2| n_store
  n_transport -->|1| n_symbol_graph
  n_transport -->|7| n_tools
  n_transport -->|2| n_web
  n_transport -->|1| n_wiki
  n_transport -->|2| n_workflow
  n_tui -->|1| n_builtin_content
  n_tui -->|2| n_config
  n_tui -->|2| n_core
  n_tui -->|1| n_models
  n_tui -->|2| n_providers
  n_tui -->|1| n_slash
  n_tui -->|1| n_store
  n_tui -->|2| n_tools
  n_web -->|6| n_asyncutil
  n_web -->|2| n_automations
  n_web -->|1| n_autopilot
  n_web -->|1| n_browser_policy
  n_web -->|1| n_builtin_content
  n_web -->|4| n_capabilities
  n_web -->|15| n_config
  n_web -->|8| n_core
  n_web -->|4| n_errors
  n_web -->|1| n_hooks
  n_web -->|1| n_inline_edit
  n_web -->|1| n_knowledge
  n_web -->|2| n_mcp_metrics
  n_web -->|1| n_mcp_registry
  n_web -->|2| n_memory
  n_web -->|3| n_models
  n_web -->|1| n_plugins
  n_web -->|1| n_proc
  n_web -->|12| n_providers
  n_web -->|1| n_pty
  n_web -->|4| n_sandbox
  n_web -->|1| n_sanitize
  n_web -->|1| n_semantic_index
  n_web -->|1| n_skills
  n_web -->|3| n_slash
  n_web -->|1| n_store
  n_web -->|2| n_task_queue
  n_web -->|10| n_tools
  n_web -->|1| n_wiki
  n_web -->|3| n_workbench
  n_wiki -->|1| n_repo_map
  n_workbench -->|1| n_store
  n_workbench -->|1| n_web
  n_workflow -->|1| n_errors
  n_workflow -->|1| n_otel
```
