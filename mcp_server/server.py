#!/usr/bin/env python3
"""TemuBot MCP server.

A thin, typed MCP surface over the local TemuBot dashboard. It never touches
Discord and never sends directly: every write goes through the same HTTP API
the UI uses, so the dashboard and any coding agent see one state.

Run it with the harness virtualenv:

    harness/.venv/bin/python mcp_server/server.py

The dashboard must be running at DISPATCH_URL (default http://127.0.0.1:8789).
"""

import json
import os
import urllib.error
import urllib.parse
import urllib.request

try:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer

    class ToolError(RuntimeError):
        pass

BASE = os.environ.get("DISPATCH_URL", "http://127.0.0.1:8789").rstrip("/")
TIMEOUT = float(os.environ.get("DISPATCH_TIMEOUT", "120"))

mcp = MCPServer("dispatch")


def _request(method: str, path: str, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(detail).get("error", detail)
        except ValueError:
            pass
        raise ToolError(f"dashboard {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ToolError(
            f"dashboard not reachable at {BASE}: {exc.reason}. "
            "Start it with: python3 dashboard/server.py"
        ) from exc


def _get(path: str):
    return _request("GET", path)


def _post(path: str, body):
    return _request("POST", path, body)


def _quote(value: str) -> str:
    return urllib.parse.quote(str(value), safe="")


def _conversation(thread_id: str, at: str = ""):
    suffix = f"?at={_quote(at)}&touch=0" if at else "?touch=0"
    return _get(f"/api/thread/{_quote(thread_id)}{suffix}")


def _poll_messages(timeout: float = 20.0):
    """Request an immediate harness poll and wait for it when possible."""
    try:
        return _post("/api/poll", {"wait": True, "timeout": float(timeout)})
    except ToolError:
        return {"ok": False, "polled": False}


@mcp.tool()
def poll_now(timeout: float = 20.0) -> dict:
    """Request an immediate DM poll and wait for fresh messages."""
    result = _poll_messages(timeout)
    result["threads"] = _get("/api/threads").get("items", [])
    return result


@mcp.tool()
def dispatch_status() -> dict:
    """Return harness runtime state: running, paused, send mode, lanes, last poll."""
    return _get("/api/status")


@mcp.tool()
def list_lanes() -> dict:
    """List DM lanes with message counts and whether auto-replies are on."""
    return {"items": _get("/api/lanes").get("items", [])}


@mcp.tool()
def list_personas() -> dict:
    """List switchable voices. Ahsan is the default; clones are built from history.

    Each item carries its style card, measurements, source, and active flag.
    """
    data = _get("/api/personas")
    items = []
    for item in data.get("items", []):
        items.append({key: value for key, value in item.items() if key != "samples"})
    active = data.get("active") or {}
    active = {key: value for key, value in active.items() if key != "samples"}
    return {
        "active": active,
        "items": items,
        "sources": data.get("sources", []),
    }


@mcp.tool()
def clone_persona(name: str, source: str = "export", ref: str = "",
                  text: str = "", activate: bool = False) -> dict:
    """Build a voice clone from someone's own messages.

    name: display name, also used for the slug.
    source: export, thread, or text.
    ref: export filename (dm-roger.json) or thread id. If empty, match the name
    against the available Discord exports.
    text: pasted messages, one per line, when source is text.
    activate: switch the harness to this voice after saving.

    The card is drafted by the model from up to 70 real messages and saved with
    measurements and verbatim samples. Nothing is sent.
    """
    data = _get("/api/personas")
    sources = data.get("sources", [])
    if source == "export" and not ref:
        wanted = name.strip().lower()
        match = next(
            (item for item in sources if item.get("name", "").lower() == wanted),
            None,
        ) or next(
            (item for item in sources if wanted and wanted in item.get("name", "").lower()),
            None,
        )
        if not match:
            raise ToolError(
                "no export matches that name; pass ref, for example dm-roger.json"
            )
        ref = match["ref"]
    draft = _post("/api/personas/draft", {
        "name": name, "source": source, "ref": ref, "text": text,
    })
    existing = next(
        (item for item in data.get("items", [])
         if item.get("name", "").lower() == name.strip().lower()),
        None,
    )
    payload = {
        "key": (existing or {}).get("key", ""),
        "name": name,
        "card": draft["card"],
        "traits": ", ".join(draft.get("traits") or []),
        "interests": ", ".join(draft.get("interests") or []),
        "keywords": ", ".join(draft.get("keywords") or []),
        "tone": draft.get("tone") or "",
        "avoid": draft.get("avoid") or "",
        "source": source,
        "ref": ref,
        "stats": draft.get("stats") or {},
        "samples": draft.get("samples") or [],
        "activate": bool(activate),
    }
    saved = _post("/api/personas/save", payload)
    item = dict(saved.get("item") or {})
    item.pop("samples", None)
    return {"item": item, "active": saved.get("active"), "messages": draft.get("stats", {}).get("messages")}


@mcp.tool()
def activate_persona(key: str) -> dict:
    """Switch the active voice by persona key. Use "ahsan" for the default."""
    data = _post("/api/personas/activate", {"key": key})
    item = dict(data.get("item") or {})
    item.pop("samples", None)
    return {"item": item, "active": data.get("active")}


@mcp.tool()
def preview_persona(key: str, message: str, recipient: str = "someone") -> dict:
    """Generate a sample reply in a persona's voice without sending anything."""
    return _post("/api/personas/preview", {
        "key": key, "message": message, "recipient": recipient,
    })


@mcp.tool()
def list_threads(lane: str = "", include_old: bool = False) -> dict:
    """List one row per person or group, current episode only.

    lane: optional lane key (roger, mynameisegg, pivonka, tomatofu, imnotthatsmart).
    include_old: include threads with no message in 72 hours.
    """
    _poll_messages()
    items = _get("/api/threads").get("items", [])
    if lane:
        items = [item for item in items if item.get("lane") == lane]
    if not include_old:
        items = [item for item in items if not item.get("stale")]
    return {"items": items}


@mcp.tool()
def get_conversation(thread_id: str, at: str = "") -> dict:
    """Return an episode with messages, controls, goal, and latest draft.

    thread_id: from list_threads (for example discord:1316478337459159062).
    at: optional ISO timestamp. Use the ts of a held message to open the
    episode that contains it instead of the current episode.
    """
    _poll_messages()
    conv = _conversation(thread_id, at)
    conv["goal"] = conv.get("standing")
    return conv


@mcp.tool()
def list_needs(limit: int = 10) -> dict:
    """List held messages that need a human, newest first.

    Each item carries thread_id and ts. Open it with
    get_conversation(thread_id=..., at=ts).
    """
    _poll_messages()
    items = _get("/api/activity?kind=held&limit=200").get("items", [])
    needs = [
        item
        for item in items
        if item.get("priority") == "important" and not item.get("reply") and not item.get("skip")
    ]
    return {"items": needs[: max(1, min(limit, 50))]}


@mcp.tool()
def list_decisions(kind: str = "", q: str = "", limit: int = 50) -> dict:
    """List the decision log with the model reason and outcome.

    kind: held, replied, skipped, error, or empty for all.
    q: optional text search.
    """
    query = urllib.parse.urlencode(
        {"kind": kind, "q": q, "limit": max(1, min(limit, 400))}
    )
    return {"items": _get(f"/api/activity?{query}").get("items", [])}


@mcp.tool()
def list_goals() -> dict:
    """List per-lane standing goals, including active and done state."""
    return {"items": _get("/api/standing").get("items", [])}


@mcp.tool()
def list_advice(lane: str = "", thread_id: str = "") -> dict:
    """List persistent advice used by goal planners and draft regeneration.

    lane: optional lane key; thread_id: optional exact conversation.
    """
    items = _get("/api/advice").get("items", [])
    if lane:
        items = [item for item in items if item.get("lane") == lane]
    if thread_id:
        items = [item for item in items if item.get("thread_id") == thread_id]
    return {"items": items}


@mcp.tool()
def add_advice(text: str, lane: str = "", thread_id: str = "") -> dict:
    """Save a lasting note for goal planning, for example "don't mention money"."""
    data = _post("/api/advice", {
        "text": text, "lane": lane, "thread_id": thread_id, "source": "mcp",
    })
    return data


@mcp.tool()
def delete_advice(advice_id: int) -> dict:
    """Forget one persistent advice note by id."""
    return _post("/api/advice/delete", {"id": advice_id})


@mcp.tool()
def regenerate_opener(draft_id: int, advice: str = "") -> dict:
    """Rewrite an existing opener draft. Nothing is sent.

    draft_id: id from get_proactive or set_goal.
    advice: optional note saved to persistent advice and used for the rewrite.
    """
    return _post("/api/proactive/regenerate", {
        "id": draft_id, "advice": advice,
    })


@mcp.tool()
def set_hyper(thread_id: str, enabled: bool, max_turns: int = 24,
              max_minutes: int = 30, max_followups: int = 6,
              followup_seconds: int = 60) -> dict:
    """Start or stop fast back-and-forth mode for one conversation.

    Hyper mode polls every 2-4 seconds, sends one short message per turn,
    allows replies to questions and direct replies to the AI, and stops on a
    human message, timeout, or turn limit. If the other person goes quiet, it
    sends up to max_followups short nudges, spaced by followup_seconds. Only
    one hyper session runs at once.
    """
    return _post("/api/hyper", {
        "thread_id": thread_id,
        "enabled": enabled,
        "max_turns": max_turns,
        "max_minutes": max_minutes,
        "max_followups": max_followups,
        "followup_seconds": followup_seconds,
    })


@mcp.tool()
def set_goal(thread_id: str, goal: str, mode: str = "watch", advice: str = "", start: bool = True) -> dict:
    """Save a lane goal and start it. Nothing sends directly.

    thread_id: the lane's DM thread.
    goal: what the conversation should achieve, for example
    "convince him to come over today at 5".
    mode: "watch" keeps the goal and starts when the thread is quiet;
    "once" drafts only.
    advice: optional persistent guidance saved for this lane and used in
    future planners and regenerations.
    start: queue the opener. Set false to review a draft first.

    Returns {item, standing}; item is the opener, standing is the saved lane
    goal. A queued opener is sent by the harness when the thread is clear.
    Cancel it with cancel_opener.
    """
    conv = _conversation(thread_id)
    if not conv.get("current"):
        raise ToolError("open the current episode for this lane")
    if conv.get("bucket") == "group":
        raise ToolError("group conversations are read-only")
    mode = "watch" if mode == "watch" else "once"
    return _post(
        "/api/proactive/plan",
        {
            "thread_id": thread_id,
            "start": conv.get("start") or "",
            "goal": goal,
            "advice": advice,
            "mode": mode,
            "force": True,
            "queue": start,
        },
    )


@mcp.tool()
def complete_goal(thread_id: str) -> dict:
    """Mark this lane's goal done with reason manual."""
    return _post("/api/standing", {"thread_id": thread_id, "done": True})


@mcp.tool()
def clear_goal(thread_id: str) -> dict:
    """Clear this lane's goal. A done goal is archived so it cannot reappear."""
    return _post("/api/standing", {"thread_id": thread_id, "delete": True})


@mcp.tool()
def queue_opener(draft_id: int, confirm: bool = False, force: bool = False) -> dict:
    """Queue a draft for the harness to send as Ahsan.

    This is the only send path. Set confirm=true explicitly. The harness sends
    on its next poll when it is not paused, not in quiet hours, and the
    conversation has not moved.
    """
    if not confirm:
        raise ToolError("Refusing to queue without confirm=true")
    return _post("/api/proactive/send", {"id": draft_id, "force": bool(force)})


@mcp.tool()
def cancel_opener(draft_id: int) -> dict:
    """Cancel a draft or a queued opener."""
    return _post("/api/proactive/cancel", {"id": draft_id})


@mcp.tool()
def dispatch_send_dm(thread_id: str = "", recipient: str = "",
                     text: str = "", approval_id: str = "",
                     force: bool = False, idempotency_key: str = "") -> dict:
    """Queue an approved outbound DM through the harness outbound queue.

    Pass thread_id or recipient (thread name, display name, or lane key).
    text must be non-empty and at most 2000 characters. approval_id is required.
    The harness consumer rejects group threads and requires force=true plus
    approval_id for a paused thread. Repeated idempotency_key values return the
    existing queued item without sending twice.
    """
    text = str(text or "").strip()
    approval = str(approval_id or "").strip()
    if not text:
        raise ToolError("text required")
    if len(text) > 2000:
        raise ToolError("text too long (max 2000)")
    if not approval:
        raise ToolError("approval_id required")
    resolved = str(thread_id or "").strip()
    thread_name = ""
    if not resolved:
        wanted = str(recipient or "").strip()
        if not wanted:
            raise ToolError("thread_id or recipient required")
        items = _get("/api/threads").get("items", [])
        lowered = wanted.lower()
        match = next(
            (item for item in items
             if str(item.get("thread_id") or "").lower() == lowered),
            None,
        )
        if not match:
            match = next(
                (item for item in items
                 if str(item.get("name") or "").strip().lower() == lowered
                 or str(item.get("lane") or "").strip().lower() == lowered),
                None,
            )
        if not match:
            lanes = _get("/api/lanes").get("items", [])
            lane_match = next(
                (
                    lane for lane in lanes
                    if lowered == str(lane.get("key") or "").lower()
                    or lowered == str(lane.get("name") or "").lower()
                    or lowered in {
                        part.strip().lower()
                        for part in str(lane.get("aliases") or "").split(",")
                        if part.strip()
                    }
                ),
                None,
            )
            if lane_match:
                match = next(
                    (item for item in items
                     if str(item.get("lane") or "").lower()
                     == str(lane_match.get("key") or "").lower()),
                    None,
                )
        if not match:
            raise ToolError(f"no thread found for recipient {wanted!r}; pass thread_id")
        resolved = str(match.get("thread_id") or "").strip()
        thread_name = str(match.get("name") or "").strip()
        if not resolved:
            raise ToolError(f"no thread found for recipient {wanted!r}; pass thread_id")
    payload = {
        "thread_id": resolved,
        "message": text,
        "approval_id": approval,
        "force": bool(force),
    }
    if idempotency_key:
        payload["idempotency_key"] = str(idempotency_key).strip()
    if thread_name:
        payload["thread_name"] = thread_name
    return _post("/api/outbound", payload)


@mcp.tool()
def add_lane(name: str, key: str = "", aliases: str = "", card: str = "") -> dict:
    """Add a lane/person. Auto-replies start off; use set_lane_enabled after.

    name: display name, for example "Kaida".
    key: optional lowercase slug; derived from name when omitted.
    aliases: optional comma-separated Discord names that map to this lane.
    card: optional short style note used when no lane card file exists.
    """
    return _post("/api/lane/new", {
        "name": name,
        "key": key,
        "aliases": aliases,
        "card": card,
    })


@mcp.tool()
def set_lane_enabled(lane: str, enabled: bool) -> dict:
    """Turn auto-replies on or off for one lane, including pivonka/Suyog.

    lane: roger, mynameisegg, pivonka, tomatofu, or imnotthatsmart.
    """
    return _post("/api/lane", {"lane": lane, "enabled": enabled})


@mcp.tool()
def set_harness_paused(paused: bool) -> dict:
    """Pause or resume the whole harness. Pausing stops polling and sends."""
    return _post("/api/pause", {"paused": paused})


@mcp.tool()
def set_chat_paused(thread_id: str, paused: bool) -> dict:
    """Pause or resume AI replies in one DM.

    A pause is soft: the next incoming message reopens the thread.
    """
    return _post("/api/thread", {"thread_id": thread_id, "paused": paused})


@mcp.tool()
def set_chat_ai(thread_id: str, enabled: bool) -> dict:
    """Turn AI takeover on or off for one DM."""
    return _post("/api/thread", {"thread_id": thread_id, "ai": enabled})


@mcp.tool()
def get_proactive(episode_id: str) -> dict:
    """Return the latest draft, queued opener, or sent opener for an episode."""
    return _get(f"/api/proactive?episode_id={_quote(episode_id)}")


@mcp.tool()
def read_log(lines: int = 120) -> dict:
    """Tail the harness log."""
    return {"lines": _get(f"/api/log?lines={max(1, min(lines, 500))}").get("lines", [])}


@mcp.resource("dispatch://status")
def status_resource() -> str:
    """Current harness state as JSON."""
    return json.dumps(_get("/api/status"), indent=2)


@mcp.resource("dispatch://personas")
def personas_resource() -> str:
    """Switchable voices and the active one."""
    data = _get("/api/personas")
    items = [
        {key: value for key, value in item.items() if key != "samples"}
        for item in data.get("items", [])
    ]
    return json.dumps({"active": data.get("active"), "items": items}, indent=2)


@mcp.resource("dispatch://advice")
def advice_resource() -> str:
    """Persistent goal advice."""
    return json.dumps({"items": _get("/api/advice").get("items", [])}, indent=2)


@mcp.resource("dispatch://threads")
def threads_resource() -> str:
    """Current thread rows as JSON."""
    return json.dumps(_get("/api/threads").get("items", []), indent=2)


@mcp.resource("dispatch://goals")
def goals_resource() -> str:
    """Current lane goals as JSON."""
    return json.dumps(_get("/api/standing").get("items", []), indent=2)


@mcp.resource("dispatch://needs")
def needs_resource() -> str:
    """Held messages as JSON."""
    return json.dumps(list_needs(20)["items"], indent=2)


@mcp.resource("dispatch://conversation/{thread_id}")
def conversation_resource(thread_id: str) -> str:
    """One current conversation as JSON."""
    conv = _conversation(thread_id)
    conv["goal"] = conv.get("standing")
    return json.dumps(conv, indent=2)


if __name__ == "__main__":
    mcp.run()
