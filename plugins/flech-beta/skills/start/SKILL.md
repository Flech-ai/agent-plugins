---
name: start
description: Start here with Flech (beta). Use when the person asks to start with Flech, to "flech start", or where this checkout stands in Flech, and at the beginning of a session in a repository when they want to know what is in work.
---

# Start with Flech (beta)

The person has asked where this checkout stands in Flech. Be short and warm, and speak of what the product does for its users, not of how Flech works inside.

1. Find the remotes and the branch. Run `git remote -v` and `git branch --show-current`. If this folder is not a git checkout, say so in one sentence and offer to look in Flech by name instead (`workspaces.list`); stop there.
2. Call `work.here` on the `flech-beta` server with:
   - `remotes`: every address `git remote -v` prints. Leave out anything before an `@`: never send a token or a user name.
   - `branch`: the current branch. Leave it out on a detached head.
3. Tell the person its `say`, in its own words. Do not add counts or ids it did not give.
4. Offer the one next step its `next` points to, as a question the person can answer yes or no to. For example:
   - a Unit in work that is theirs: offer to pick it up (`unit.work.context` with its id);
   - several workspaces: ask which one this work is for;
   - this repository is not in Flech yet: say so, and offer to look through their workspaces (`workspaces.list`) in case it belongs under another name. If it does not belong in Flech, carry on without it.
5. When its answer carries a `block` for AGENTS.md or CLAUDE.md, offer it, and write it only after the person says yes. Never write either file without that yes. When it carries a `notice`, pass it on once.

If the tools are not there, the person has not signed in yet: follow "If the tools are not there" in the working-in-flech skill. If Flech cannot be reached, say so once and carry on with their work.
