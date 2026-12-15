# ahsan clone

Read `PROMPT.md` first. It is the brief.

Status: data collected, nothing trained. The prompt-only baseline, live DM
harness, dashboard, MCP server, and recovery tests exist.

Orientation:

- `data/blog/all-posts.md` — 5,819 words total, 5,219 of body text, four edited posts.
- `data/blog/blog-body.txt` — body text, one paragraph per block. Use this for style stats.
- `data/discord/corpus/all-your-messages.txt` — 2,446 unique short messages, one per line.
- `data/discord/corpus/messages.jsonl` — 2,568 messages with conversation and timestamp.
- `data/discord/corpus/pairs.jsonl` — 2,832 replies, each with up to 6 previous messages in `context`.
- `data/instagram/tamim-reels.jsonl` — 27 Tamim reels from a 359-message window; see `eval/instagram-analysis.md`.
- `eval/` — prompt-only baseline, per-friend lane cards, practice chat, held-out split, and blind grading site. Read `eval/README.md`, `eval/personality-analysis.md`, and `eval/research-similar-products.md`.
- `harness/store.py` owns hyper sessions, goal plans, and persistent goal advice; `harness/run.py` owns the fast reply loop and the final send guards. The dashboard exposes both in the goal form and conversation header.
- `harness/persona.py` — switchable voice clones. The Voices tab builds one from a Discord export, a live thread, or pasted lines; the active row drives replies and proactive openers. The default is `ahsan`.

- `agent/` — personal agent daemon on `127.0.0.1:8792` (dashboard proxies `/api/agent/*`): chat channels, identity/skills, policy approvals, memory/reminders/routines, MCP registry, coding worktrees, and the harness outbound queue consumer. See `docs/agent/README.md`.
- `dashboard/static/` — `/` is the agent-focused harness (`index.html`, `ui.css`, `app.js`); `/harness.html` keeps the DM console (`harness.html`, `harness.css`, `harness.js`). UI smoke cases live in `tests/ui/tests.py` (DM console) and `tests/ui/agent_tests.py` (agent harness).
- `deploy/` — LaunchAgents for dashboard, harness, and agent (`./deploy/install.sh`); runtime data under `~/.dispatch`.
- `tests/agent/` — fake-service unit and end-to-end agent tests; never touches live state.

MCP: `mcp_server/README.md` and `.mcp.json`. The server needs the dashboard at
`http://127.0.0.1:8789` and `mcp>=2` in `harness/.venv`.

Rebuild:

```
python3 tools/discord_corpus.py combined data/discord/raw/full --out data/discord/corpus
python3 tools/blog_corpus.py
```

Tests: `scripts/test.sh` runs recovery, rule, backend, outbound, agent unit/e2e,
fake DM smoke, and UI smoke suites. See `README.md` for setup and commands.
