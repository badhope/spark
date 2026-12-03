"""Minimal stdio MCP server used by the 1.4 MCP settings demo.

Run: python examples/mcp/echo_server.py
"""
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("spark-demo")


@mcp.tool()
def echo(text: str) -> str:
    """Echo the given text."""
    return text


if __name__ == "__main__":
    mcp.run(transport="stdio")
