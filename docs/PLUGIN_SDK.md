# Spark 插件 SDK

插件是受审批约束的子进程，不是可 import 内部模块的 Python 扩展。唯一稳定入口：

```python
from spark.plugin_api import ...
```

`plugin_api` 只导出版本、领域类型、端口 Protocol 与 stdin/stdout 协议助手；禁止 import `spark` 其他内部模块。

## 1. 目录与清单

```text
<workdir>/.spark/plugins/<name>/
  spark-plugin.json
  main.py
```

```json
{
  "name": "hello",
  "version": "1.0.0",
  "permissions": ["tools"],
  "tools": [
    {
      "name": "greet",
      "description": "Return a greeting",
      "parameters": {"type": "object", "properties": {"name": {"type": "string"}}},
      "command": "main.py"
    }
  ]
}
```

可用权限：`files:read`、`files:write`、`shell`、`network`、`hooks`、`tools`、`mcp`。插件默认不执行；必须列进 `plugins.enabled` 并声明对应权限。

## 2. 工具协议

Spark 向插件 stdin 写一行 JSON，插件向 stdout 写一行 JSON：

```json
{"tool":"greet","arguments":{"name":"Spark"}}
{"ok":true,"payload":{"output":"Hello, Spark!"}}
```

失败写 `{"ok":false,"payload":{"error":"..."}}`。stderr 只用于诊断；超时、非零退出码由 Spark 统一转成工具失败。

## 3. 最小实现

```python
from spark.plugin_api import ToolResult, read_request, write_result

request = read_request()
write_result(ToolResult(call_id=request.tool, ok=True, content="Hello, world!"))
```

完整示例：`examples/plugin-hello/`。本地验证：

```bash
PYTHONPATH=src python examples/plugin-hello/main.py
echo '{"tool":"greet","arguments":{"name":"Spark"}}' | PYTHONPATH=src python examples/plugin-hello/main.py
```

## 4. 安装与启用

```bash
spark plugin install ./examples/plugin-hello
spark plugin enable hello
```

插件入口必须位于插件目录内且可执行；声明 `shell` 权限才允许直接执行系统命令。签名策略开启时，未签名插件会被拒绝加载。
