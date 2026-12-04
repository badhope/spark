#!/usr/bin/env python3
"""Hello plugin: reads one request and writes one result; uses plugin_api only."""

from spark.plugin_api import ToolResult, read_request, write_result

request = read_request()
name = str(request.arguments.get("name") or "world")
write_result(ToolResult(call_id=request.tool or "hello.greet", ok=True, content=f"Hello, {name}!"))
