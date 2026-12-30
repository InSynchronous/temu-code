# Agent tests

Two suites run without touching live TemuBot state. They use temp homes,
temp ports, fake model/TemuBot/Telegram services, a fixture git repo, a fake
coding worker, and a real stdio MCP test server.

```
harness/.venv/bin/python tests/agent/test_unit.py
harness/.venv/bin/python tests/agent/test_agent.py
```

`test_unit.py` covers policy risk tiers, schedule parsing, approval hashing and
expiry, and interrupted-run recovery.

`test_agent.py` starts the real `python -m agent` daemon as a subprocess and
covers:

- bearer auth, status, WebChat messages, memory, skills, events
- approval deny, approve, expiry, sensitive-lane sends with exact payload approval
- coding work in reusable per-repo worktrees/sessions, supervisor turn continuation, scope redirect and live interrupt, wake-up runs, merge approval, allowed-path checks
- safe local tools skip approval cards while external and irreversible actions stay gated
- a combined README + Roger request with parallel branches
- Telegram inbound/outbound with an allowlisted owner
- restricted guest secretary mode, tool allowlist enforcement, owner notes, rate limits
- screenshot capture and approved Telegram photo delivery through the outbox
- message checks force a fresh harness poll before reading threads/conversations
- Telegram /clear, /context, and /yolo commands, 100k context trimming, secretary peer cap/cheap model
- YOLO mode local auto-approval with real approved approval rows, audit/event logging, pending local approval auto-resolve, external sends staying gated and waiting for yea/nay, and toggling back off
- self-deploy scheduling for the TemuBot project clone
- reminders, routines, pause kill switch, stop
- stdio MCP discovery, read-only auto-allow, and tool calls
- job heartbeat, allowed_paths normalization, graceful shutdown requeue, and connection-reset LLM retries
- memory writes after tool output requiring approval

`fake_services.py` holds the fake model, fake TemuBot dashboard, fake Telegram
Bot API, git fixture, and fake OpenCode worker. `fake_mcp_server.py` is a tiny
stdio MCP server with one read-only tool and one mutating tool.
