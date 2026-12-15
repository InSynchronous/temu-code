# Dispatch MCP server

A local MCP server for the Dispatch dashboard. Any MCP-capable coding agent can
read the harness, open conversations, manage lane goals, and queue openers. It
uses the same HTTP API as the UI, so the dashboard and the agent always see one
state.

The dashboard must be running:

```
python3 dashboard/server.py
```

The MCP server is read/write through that API. It never contacts Discord and
never sends directly. Queueing an opener or an approved outbound DM puts the
message on the harness outbound queue; the harness sends it on its next poll.

## Run

```
harness/.venv/bin/python mcp_server/server.py
```

Install the SDK once if the venv does not have it:

```
harness/.venv/bin/pip install 'mcp>=2'
```

The server uses stdio. `DISPATCH_URL` defaults to `http://127.0.0.1:8789`.
`DISPATCH_TIMEOUT` defaults to 120 seconds.

## Tools

| Tool | Purpose |
| --- | --- |
| `dispatch_status` | running, paused, send mode, lanes, last poll |
| `poll_now` | force an immediate harness poll and wait for fresh messages |
| `list_lanes` | lane counts and auto-reply state |
| `list_personas` | switchable voices, active voice, available sources |
| `clone_persona` | measure, draft, and save a voice from an export, thread, or text |
| `activate_persona` | switch the active voice (`ahsan` restores the default) |
| `preview_persona` | generate a sample reply without sending |
| `list_threads` | one row per person or group |
| `get_conversation` | messages, controls, goal, latest draft |
| `list_needs` | held messages that need a human |
| `list_decisions` | decision log with reasons |
| `list_goals` | per-lane goals, active or done |
| `set_goal` | save a lane goal and queue its opener; `start: false` drafts first |
| `list_advice` | persistent planning notes for a lane or thread |
| `add_advice` | save a lasting goal note |
| `delete_advice` | forget an advice note |
| `regenerate_opener` | rewrite a draft, optionally with advice |
| `set_hyper` | start or stop fast back-and-forth mode; six silence nudges by default |
| `complete_goal` | clear a finished lane goal |
| `clear_goal` | clear a lane goal |
| `queue_opener` | queue a draft (`confirm: true`; `force: true` overrides the quiet guard) |
| `cancel_opener` | cancel a draft or queued opener |
| `dispatch_send_dm` | queue an approved outbound DM by `thread_id` or `recipient` |
| `add_lane` | add a lane/person; auto-replies start off |
| `set_lane_enabled` | auto-replies on or off for one lane |
| `set_harness_paused` | pause or resume the whole harness |
| `set_chat_paused` | pause or resume AI in one DM; resume forces one reply |
| `set_chat_ai` | AI takeover on or off in one DM |
| `get_proactive` | latest draft, queued, or sent opener |
| `read_log` | tail the harness log |

Tool results are JSON. List tools return `{"items": [...]}`; `read_log` returns
`{"lines": [...]}`. `list_threads`, `get_conversation`, and `list_needs` request
a fresh poll first, so message checks always run the polling before reading.

Voice cloning runs through the same dashboard API as the Voices tab. It
never trains and never sends; `activate_persona` changes the voice used by the
next generated reply or opener.

## Resources

- `dispatch://status`
- `dispatch://threads`
- `dispatch://goals`
- `dispatch://needs`
- `dispatch://personas`
- `dispatch://advice`
- `dispatch://conversation/{thread_id}`

## Connect

### OpenCode

Add to `opencode.json` (global or project):

```json
{
  "mcp": {
    "servers": {
      "dispatch": {
        "type": "local",
        "command": ["/Users/aa103869/Documents/ahsan-clone/mcp_server/run.sh"],
        "enabled": true,
        "environment": {
          "DISPATCH_URL": "http://127.0.0.1:8789"
        }
      }
    }
  }
}
```

### Claude Code

The repo already has `.mcp.json`. Start Claude Code in the repo and approve the
`dispatch` server.

### Cursor

Add to `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "dispatch": {
      "command": "/Users/aa103869/Documents/ahsan-clone/mcp_server/run.sh",
      "env": {
        "DISPATCH_URL": "http://127.0.0.1:8789"
      }
    }
  }
}
```

## Sync and safety

- Writes go through the dashboard API. The UI polls every 5 seconds, so a goal,
  a draft, a pause, or a lane switch appears in the page within one poll.
- `set_goal` queues by default; the harness sends when the thread is clear. Use `start: false` to review a draft, then `queue_opener`.
- There is no authentication on the dashboard. The MCP server talks to
  localhost, but the dashboard itself still trusts the LAN.
- A pause set from the dashboard is soft: the next incoming message reopens it.
  A pause triggered by Ahsan sending a manual message has source `human` and
  stays stopped until you resume it from the conversation header.
