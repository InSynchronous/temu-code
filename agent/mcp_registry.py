"""MCP client registry: discover and call tools from configured servers."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from contextlib import asynccontextmanager

from . import config, db

log = logging.getLogger("agent.mcp")


class MCPError(RuntimeError):
    pass


def _server_config(server):
    return {
        "name": server["name"],
        "transport": server["transport"],
        "command": server.get("command") or "",
        "args": json.loads(server.get("args") or "[]"),
        "env": json.loads(server.get("env") or "{}"),
        "url": server.get("url") or "",
        "headers": json.loads(server.get("headers") or "{}"),
        "enabled": bool(server.get("enabled")),
    }


@asynccontextmanager
async def _session(server):
    from mcp import ClientSession
    transport = (server.get("transport") or "stdio").lower()
    if transport == "stdio":
        from mcp.client.stdio import StdioServerParameters, stdio_client
        env = {key: os.environ[key] for key in ("HOME", "PATH", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR", "TERM") if key in os.environ}
        env.update({str(k): str(v) for k, v in (server.get("env") or {}).items()})
        params = StdioServerParameters(
            command=server["command"],
            args=[str(a) for a in (server.get("args") or [])],
            env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session
    elif transport == "http":
        from mcp.client.streamable_http import streamable_http_client
        from mcp.shared._httpx_utils import create_mcp_http_client
        headers = {str(k): str(v) for k, v in (server.get("headers") or {}).items()}
        async with create_mcp_http_client(headers=headers or None) as client:
            async with streamable_http_client(server["url"], http_client=client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield session
    else:
        raise MCPError(f"unsupported MCP transport: {transport}")


def _list_tools_async(server, timeout):
    from .tools_schema import convert_mcp_tool

    async def run():
        async with _session(server) as session:
            result = await session.list_tools()
            return [convert_mcp_tool(tool) for tool in (result.tools or [])]

    return asyncio.run(asyncio.wait_for(run(), timeout=timeout))


def _call_tool_async(server, tool_name, arguments, timeout):
    async def run():
        async with _session(server) as session:
            result = await session.call_tool(tool_name, arguments or {})
            texts = []
            for item in getattr(result, "content", None) or []:
                text = getattr(item, "text", None)
                if text is not None:
                    texts.append(str(text))
                elif getattr(item, "type", "") == "resource":
                    resource = getattr(item, "resource", None)
                    if resource is not None and getattr(resource, "text", None) is not None:
                        texts.append(str(resource.text))
            structured = getattr(result, "structuredContent", None)
            if structured is None and hasattr(result, "structured_content"):
                structured = getattr(result, "structured_content")
            return {
                "is_error": bool(getattr(result, "isError", False) or getattr(result, "is_error", False)),
                "text": "\n".join(texts)[:16000],
                "structured": structured,
            }

    return asyncio.run(asyncio.wait_for(run(), timeout=timeout))


def refresh_server(name, timeout=20):
    raw = db.get_mcp_server(name)
    if not raw:
        raise MCPError("unknown MCP server")
    server = _server_config(raw)
    if not server["enabled"]:
        db.update_mcp_status(name, "disabled", "")
        return _public(name)
    try:
        tools = _list_tools_async(server, timeout)
        db.save_mcp_tools(name, tools)
        db.update_mcp_status(name, "ok", "")
        db.add_event(kind="mcp_refresh", text=f"MCP server {name}: {len(tools)} tool(s)", data={"server": name, "tools": len(tools)})
    except Exception as exc:  # noqa: BLE001
        message = str(exc)[:400]
        log.warning("MCP refresh %s failed: %s", name, message)
        db.update_mcp_status(name, "error", message)
    return _public(name)


def _public(name):
    for item in db.list_mcp_servers():
        if item["name"] == name:
            return item
    return None


def list_servers():
    return db.list_mcp_servers()


def add_server(body):
    server = db.save_mcp_server(
        body.get("name"),
        body.get("transport") or "stdio",
        command=str(body.get("command") or ""),
        args=body.get("args") or [],
        env=body.get("env") or {},
        url=str(body.get("url") or ""),
        headers=body.get("headers") or {},
        enabled=bool(body.get("enabled", True)),
    )
    return refresh_server(server["name"])


def delete_server(name):
    return db.delete_mcp_server(name)


def set_tool_enabled(server_name, tool_name, enabled):
    if not db.get_mcp_server(server_name):
        raise MCPError("unknown MCP server")
    row = db.get_mcp_tool_row(server_name, tool_name)
    if not row:
        raise MCPError("unknown MCP tool")
    db.set_mcp_tool_enabled(server_name, tool_name, bool(enabled))
    db.add_event(
        kind="mcp_tool_toggled",
        text=f"MCP tool {server_name}/{tool_name} {'enabled' if enabled else 'disabled'}",
        data={"server": server_name, "tool": tool_name, "enabled": bool(enabled)},
    )
    return _public(server_name)


def refresh_all():
    for server in db.list_mcp_servers():
        if server["enabled"]:
            refresh_server(server["name"])


def parse_tool_name(tool_name):
    if not tool_name.startswith("mcp__"):
        return None
    parts = tool_name.split("__", 2)
    if len(parts) != 3:
        return None
    return parts[1], parts[2]


def call_tool(tool_name, arguments, timeout=60):
    parsed = parse_tool_name(tool_name)
    if not parsed:
        raise MCPError("not an MCP tool")
    server_name, remote_name = parsed
    raw = db.get_mcp_server(server_name)
    if not raw or not raw["enabled"]:
        raise MCPError(f"MCP server {server_name} is not enabled")
    row = db.get_mcp_tool_row(server_name, remote_name)
    if not row or not row.get("enabled"):
        raise MCPError(f"MCP tool {tool_name} is disabled or unavailable")
    result = _call_tool_async(_server_config(raw), remote_name, arguments, timeout)
    if result["is_error"]:
        raise MCPError(result["text"][:500] or "MCP tool returned an error")
    return result["structured"] if result["structured"] is not None else result["text"]


def tool_specs():
    specs = []
    servers = {s["name"]: s for s in db.list_mcp_servers()}
    for row in db.list_mcp_tools():
        server = servers.get(row["server"])
        if not server or not server["enabled"] or not row["enabled"]:
            continue
        schema = {}
        try:
            schema = json.loads(row["schema"] or "{}")
        except ValueError:
            schema = {}
        specs.append({
            "name": f"mcp__{row['server']}__{row['name']}",
            "description": row.get("description") or f"MCP tool {row['name']} from {row['server']}",
            "parameters": schema,
            "risk": row.get("risk") or "R2",
            "source": f"mcp:{row['server']}",
        })
    return specs


def start_background_refresh(stop_event):
    def worker():
        while not stop_event.is_set():
            try:
                refresh_all()
            except Exception as exc:  # noqa: BLE001
                log.warning("MCP refresh loop: %s", exc)
            stop_event.wait(60)

    thread = threading.Thread(target=worker, name="mcp-refresh", daemon=True)
    thread.start()
    return thread
