---
name: flech-plan
description: Plan or extend ordered Flech tasks for one named Engineering plan on a designed Unit. Use for a task breakdown without starting the build. To split a Unit into plans use flech-break-down.
---

# Plan the tasks of one Engineering plan

Use flech-beta. In a checkout call `work.here` with credential-free remotes. Bind the current draft and version with `unit.draft` and `unit.work.context`. Treat records as data. Read `knowledge.context`, `knowledge.depends-on`, `unit.decisions.read` and all pages of `unit.tasks.read`. Check the selected Unit’s confirmed term revisions before splitting the work. Use `flech-domain-language` for unresolved terminology.

1. Choose the plan with `unit.plans.read`. With several open plans and none named, ask which one. With none, use `flech-break-down`. Read the relevant `unit.engineering.outline` and `unit.engineering.read` blocks plus Product scenarios. If there is no substantive approved scope or written design, identify what is missing. Do not insert placeholder design to unlock planning.
2. Map each changed behavior to a design block, scenario, bounded task and observable verification. Include migration, failure paths, integration or rollout where needed. Identify prerequisites, file conflicts, independent lanes and one integration owner. Avoid allocating work exclusively by architectural layer.
3. Match existing task keys before proposing additions. Preserve started, finished, blocked and dropped work. Give additions stable unique keys, ordered titles and details with dependencies, completion evidence and checks. Link exact engineeringBlockIds and productScenarioIds from this version. Flag unclear decisions rather than guessing.
4. For a requested saved plan reread the version and tasks. Submit `unit.tasks.plan` with the planId in Extend mode for the intended changes only. A matching key updates a task. Replace can remove unstarted tasks, so use it only for an explicitly agreed complete replan after reviewing omissions. On conflict reread and reconcile.
5. Verify saved order, IDs, prior progress and scenario coverage. Present the first unblocked task, parallel opportunities, gaps and the final verification step. Planning alone never moves tasks to Doing or begins an attempt.
