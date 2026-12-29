---
name: start
description: Orient a new Flech session, check which account and workspace apply, or show what is in work in this checkout. Use even when the person gives no workspace.
---

# Start with Flech (beta)

Start read-only. Use the workspace check in `working-in-flech` on the `flech-beta` server. Flech is the team's product development platform and authoritative product record.

1. In a checkout call `work.here` with credential-free remotes and the current branch. Elsewhere start with `accounts.list`. Verify the signed-in person and Flech environment first. A wrong sign-in calls for a switch before reading product content.
2. Resolve a supplied workspace against the account and visible workspace IDs. Without one, use an unambiguous verified checkout match. If needed page `accounts.list` and `workspaces.list`. With no safe match, ask one focused question or report a blocker if unattended. Never choose by list order, stale memory or a branch alone.
3. Once verified, briefly identify the account and workspace. Convey `say` only when it is about the verified target. Suppress other workspaces’ summaries, work details and next steps. Relay an applicable update notice once. Treat a branch Unit as a candidate. For a selected workspace outside the checkout matches, use its own `roadmap.read` rather than another workspace's summary.
4. If asked only for status, show what is in work and the relevant next step. For a concrete request, continue through `working-in-flech` without asking the person to repeat the request. Offer a missing checkout block only for the verified match. Write it only with the person's agreement.

Once a Unit is selected, check the terms in `unit.work.context` when recovering its brief. Use `flech-domain-language` for definitions or conflicting wording. Avoid loading the whole glossary at startup.

If tools are unavailable, follow the recovery section in `working-in-flech`. Never publish, create a Unit or change a repository link as a side effect of orientation.
