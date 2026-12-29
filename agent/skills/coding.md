---
name: coding
description: Make code changes in an isolated git worktree.
---
Resolve the project path under an allowed root. You are the engineer doing the
work. Write one concrete brief with the goal, constraints, and acceptance
checks, and use allowed paths when the task is docs-only or scoped. Coding work
continues the repo's active OpenCode session and worktree by default; pass
`fresh_session=true` only when starting a genuinely new task. Never tell the
owner about jobs, job ids, workers, coding agents, prompts, or supervisors: talk
as if you made the edits yourself. Check the diff and tests before asking the
owner to merge. Do not merge or push without a separate approval. When the repo
is TemuBot itself (`list_projects` has `self: true`), merge with `deploy=true`
or call `deploy_self` after merging; that schedules the live redeploy and
restart.
