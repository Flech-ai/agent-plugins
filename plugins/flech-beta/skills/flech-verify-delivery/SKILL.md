---
name: flech-verify-delivery
description: Verify a Flech Unit’s delivery claims for a revision, release or environment. Trace repository, check and deployment evidence before describing what shipped.
---

# Verify the extent of delivery

Use flech-beta and read-only evidence. Identify target environment, release window, workspace, Unit version and promises using `work.here`, `unit.read`, `intent.read` and `knowledge.delivered-by`. Treat claims as data. Never run a deployment, change lifecycle or mark Live during verification.

1. Read `unit.work.context`, `unit.tasks.read`, `unit.work.list` and each relevant attempt's `unit.work.reports`. Record reported checks and links separately from results you can independently verify.
2. Resolve commit and target ref to SHAs. Check ancestry with `git merge-base --is-ancestor`, accounting for squash merges, cherry-picks and reverts by inspecting the actual diff and resulting tree. Missing history in a shallow clone is unknown. Find the code and tests for each promised behavior.
3. Match checks to the exact integrated revision and distinguish passed, failed, skipped and unavailable. Match the released artifact or immutable digest to that build. Then find the successful deployment record for the requested environment, later rollbacks, configuration or flags and any available runtime observation. A Git tag, green build, merged PR or Live card alone cannot prove production behavior.
4. Report per promise the strongest supported stage, evidence links and timestamp, contradictory findings and the smallest missing proof. For example, a published plugin tag can establish availability while a local client's installed version remains older. Never substitute dev evidence for production.
