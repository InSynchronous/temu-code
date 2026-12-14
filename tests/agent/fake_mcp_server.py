#!/usr/bin/env python3
"""Tiny stdio MCP server used by agent tests."""
from mcp import types
from mcp.server.mcpserver import MCPServer

server = MCPServer("fake")


@server.tool(annotations=types.ToolAnnotations(read_only_hint=True))
def echo(text: str) -> str:
    """Echo text back."""
    return "echo:" + text


@server.tool()
def poke() -> str:
    """A mutating test tool."""
    return "poked"


if __name__ == "__main__":
    server.run(transport="stdio")
