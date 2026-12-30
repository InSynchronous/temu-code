---
name: coding
description: Make code changes in an isolated git worktree.
---
Resolve the project path under an allowed root. Write one concrete brief with
the goal, constraints, and acceptance checks, and use allowed paths only when
the task is docs-only or scoped. Coding work continues the repo's active
OpenCode session and worktree by default; pass `fresh_session=true` only when
starting a genuinely new task. Report status plainly (which repo, branch, and
whether it's still running, failed, or ready to merge); avoid dumping raw
internal prompts or supervisor logs unless asked. Check the diff and tests
before asking the owner to merge. Do not merge or push without a separate
approval. When the repo is TemuBot itself (`list_projects` has `self: true`),
merge with `deploy=true` or call `deploy_self` after merging; that schedules the
live redeploy and restart.
