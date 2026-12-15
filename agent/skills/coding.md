---
name: coding
description: Start and review a background coding job in an isolated worktree.
---
Resolve the project path under an allowed root. Give the coding worker one
narrow instruction with allowed paths when the task is docs-only or scoped.
Coding jobs continue the repo's active OpenCode session and worktree by
default; pass `fresh_session=true` only when starting a genuinely new task.
Do not merge or push without a separate approval. Inspect the job diff and
checks before asking the owner to merge. When the repo is Dispatch itself
(`list_projects` has `self: true`), merge with `deploy=true` or call
`deploy_self` after merging; that schedules the live redeploy and restart.
