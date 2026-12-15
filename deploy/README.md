# Deploy

Dispatch runs as three per-user macOS LaunchAgents from a self-contained copy at
`~/.dispatch/app` (override the root with `DISPATCH_HOME`):

- `ai.dispatch.dashboard`: the HTTP dashboard on `0.0.0.0:8789`, LAN reachable.
- `ai.dispatch.harness`: the Discord poller and sender (`harness/run.py --send`) with the approved outbound queue enabled.
- `ai.dispatch.agent`: the personal agent daemon on `127.0.0.1:8792` (`python -m agent`). The daemon owns chat, approvals, memory, reminders, routines, MCP servers, coding jobs, and its own SQLite database at `~/.dispatch/agent/agent.db`. Its bearer token is at `~/.dispatch/agent/agent.token`.

The copy lives outside `~/Documents` because launchd jobs get `Operation not
permitted` when they try to read TCC-protected folders without Full Disk Access.
Runtime state lives under `~/.dispatch/app/harness/`: `harness.db`, `logs/`,
`media/`, `profiles/`, and `notifications.log`. Agent state lives under
`~/.dispatch/agent/` and coding projects under `~/.dispatch/projects/` (the
first install clones this repo there for coding jobs). Code updates are synced
from this repo on each install; runtime state is preserved.

## Install

Stop any manually started dashboard or harness first, then:

```
./deploy/install.sh
```

The script boots out old agents, checks that ports 8789 and 8792 are free (so
a manually started instance cannot mask a launchd bind failure), syncs
code/assets into `~/.dispatch/app`, copies `.env` with mode 600, renders the
plists from `deploy/*.plist.in` into `~/Library/LaunchAgents/`, validates them
with `plutil`, bootstraps all three agents into the `gui/$UID` launchd domain,
and waits for the dashboard and agent health endpoints. The dashboard and
harness plists set `DISPATCH_AGENT_DB` explicitly so outbound approvals are
verified against the live agent database; the same verification defaults to
`~/.dispatch/agent/agent.db` when the env var is unset.

Open `http://127.0.0.1:8789` on the Mac, or `http://172.17.56.161:8789` from a
phone on the same LAN. Open the **Agent** tab and paste the token from
`~/.dispatch/agent/agent.token` once to enable chat, approvals, and the agent
control panels. Telegram is optional: set `TELEGRAM_BOT_TOKEN` and either
`TELEGRAM_ALLOWED_USER_IDS` or `TELEGRAM_ALLOWED_USERNAMES` in `.env` and rerun
`./deploy/install.sh`. Approval prompts use inline buttons for allowlisted
admins. If you use a hostname instead of an IP, add it to
`DASHBOARD_ALLOWED_HOSTS` in `.env`. Public internet exposure is not part of
this deployment: the dashboard has no login and holds private DMs.

## Operate

```
launchctl print gui/$(id -u)/ai.dispatch.dashboard
launchctl print gui/$(id -u)/ai.dispatch.harness
launchctl print gui/$(id -u)/ai.dispatch.agent
launchctl kickstart -k gui/$(id -u)/ai.dispatch.dashboard
launchctl kickstart -k gui/$(id -u)/ai.dispatch.harness
launchctl kickstart -k gui/$(id -u)/ai.dispatch.agent
tail -f ~/.dispatch/app/harness/logs/dashboard.log
tail -f ~/.dispatch/app/harness/logs/dashboard.error.log
tail -f ~/.dispatch/app/harness/logs/harness.log
tail -f ~/.dispatch/app/harness/logs/agent.log
tail -f ~/.dispatch/app/harness/logs/agent.error.log
```

The dashboard API publishes state at `/api/status` and the held queue at
`/api/needs`. To redeploy after code changes, run `./deploy/install.sh` again;
the script keeps the deployed database, logs, media, profiles, and virtualenv.
The clone at `~/.dispatch/projects/ahsan-clone` is marked `self: true` for the
agent; merging a self-repo coding job with `deploy: true` or calling
`deploy_self` runs that clone's `deploy/install.sh` (using the deployed venv
when the clone has no venv), syncing the live app and restarting the
LaunchAgents. The detached deploy logs to `~/.dispatch/agent/deploy.log`.

## Backup

```
./scripts/backup.sh
```

Uses SQLite's online backup API to write `harness.db` and `agent.db` to
`~/.dispatch/backups/<timestamp>/` and removes backup directories older than 14
days.

## Uninstall

```
./deploy/uninstall.sh
```

This boots out both services and removes the installed plists. The deployed
app and database under `~/.dispatch` are left in place.

## Notes

- The harness keeps its headed Chromium profile under
  `~/.dispatch/app/harness/profiles/discord/`. macOS must be logged in for the
  Aqua session; launchd restarts the process if it exits, and the harness
  relaunches a closed Playwright page.
- The plists are templates with `__APP__` and `__HOME__` placeholders and are
  rendered into `~/Library/LaunchAgents/` by `install.sh`.
