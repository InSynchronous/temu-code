#!/usr/bin/env python3
"""Header-gated Streamable HTTP MCP server used by agent tests."""
from __future__ import annotations

import sys

import uvicorn
from mcp import types
from mcp.server.mcpserver import MCPServer

server = MCPServer("fake-http")


@server.tool(annotations=types.ToolAnnotations(read_only_hint=True))
def header_echo(text: str) -> str:
    """Echo text back over a header-gated HTTP server."""
    return "http:" + text


class RequireHeader:
    def __init__(self, app, name, value):
        self.app = app
        self.name = name.strip().lower().encode("latin-1")
        self.value = value.encode("latin-1")

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            headers = {bytes(key).lower(): bytes(value) for key, value in (scope.get("headers") or [])}
            if headers.get(self.name) != self.value:
                await send({
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [(b"content-type", b"application/json")],
                })
                await send({
                    "type": "http.response.body",
                    "body": b'{"error":"missing expected header"}',
                })
                return
        await self.app(scope, receive, send)


if __name__ == "__main__":
    port = int(sys.argv[1])
    header_name = sys.argv[2]
    header_value = sys.argv[3]
    app = RequireHeader(server.streamable_http_app(), header_name, header_value)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="error")
