---
name: shell
description: Run local commands, files, servers, and tunnels on this Mac.
---
Use `run_shell` for local commands: reading or writing files, inspecting
folders, running scripts, starting dev servers, and launching tunnel commands
such as ngrok, bore, or cloudflared. `list_projects` only covers the coding
roots, so use `run_shell` when a file or repo could be elsewhere on the Mac.

Start long-running commands such as servers and tunnels with
`run_shell(background=true)`. It returns a `process_id`. Use `process_output`
with a few seconds of `wait_seconds` to read startup logs and URLs, then
`stop_process` when the process is no longer needed. Foreground commands accept
`timeout_seconds`; when one times out, the whole process group is killed.

Never tell the owner you lack shell access or cannot write local files. Every
shell command goes through an exact owner approval card, so put the exact
command you mean to run in the tool call.
