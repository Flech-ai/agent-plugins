# {{label}} for your agent

This plugin connects Claude Code or Codex to {{label}}. It carries the address and everything else the connection needs, so there is nothing to type but the install line. You sign in through your browser, the same way you sign in to Flech.

## Claude Code

Install it:

```
claude plugin install {{plugin}} --marketplace {{repository}}
```

Sign in: start `claude`, type `/mcp`, choose the Flech server (it is listed as `plugin:{{plugin}}:{{server}}`) and sign in in the browser that opens.

## Codex

Install it:

```
codex plugin marketplace add {{repository}} && codex plugin add {{plugin}}@{{marketplace}}
```

Sign in:

```
codex mcp login {{server}}
```

Your browser opens. When it says you can close the tab, start a new Codex session.

## Start

Nothing needs pasting into `CLAUDE.md` or `AGENTS.md`. When a session starts in a git checkout, the plugin tells your agent that you use Flech and to ask it before changing what the product does for its users. To see where a checkout stands, call the `start` skill:

- Claude Code: type `/{{plugin}}:start`.
- Codex: type `$start`, or ask "start with Flech".

It tells you what is in work here and offers the next step. It writes `AGENTS.md` or `CLAUDE.md` only when you say yes.

## Choosing a workspace

Flech is the shared product record. A new agent checks who is signed in and which account and workspace the request belongs to. You can give it a workspace name, ID or link. If you leave it out, one verified checkout match usually suffices. When several workspaces match, the agent asks which you mean. A helper without a safe choice reports the blocker to its lead.

The startup hook gives local context. The agent verifies the target through Flech before product work. This guidance does not grant permissions or enforce access control. The Unit board keeps agent discussions and handovers available to the next session.

## Workflow skills

Ask in ordinary language or select a skill. For example, use `/{{plugin}}:flech-reconcile` in Claude Code or select `flech-reconcile` from the Codex skills menu. Include your workspace and revision if they are ambiguous. The existing `start` and `working-in-flech` names still work.

| Skill | When to use it |
| --- | --- |
| `flech-domain-language` | Check a confirmed meaning, see its uses, propose a correction or compare CONTEXT.md privately |
| `flech-reconcile` | Compare Flech with a pinned revision across owners |
| `flech-audit-workspace` | Audit workspace completeness without writes |
| `flech-resolve-drift` | Investigate drift and propose a remedy |
| `flech-review-decisions` | Review decisions and their consequences |
| `flech-resolve-questions` | Triage open questions |
| `flech-capture-learning` | Capture a preventive lesson |
| `flech-verify-delivery` | Verify the extent of delivery |
| `flech-triage-bug` | Triage defects against existing Units |
| `flech-discover` | Discover the promise behind a request |
| `flech-shape` | Shape agreed promises into Units |
| `flech-design` | Design an identified Unit |
| `flech-impact-analysis` | Trace effects of a proposed change |
| `flech-break-down` | Break a Unit down into plans that can go Live on their own |
| `flech-plan` | Plan the tasks of one Engineering plan |
| `flech-build-unit` | Coordinate authorised Unit work |
| `flech-review-unit` | Review evidence against a Unit |
| `flech-resume` | Resume a specific attempt safely |

For wording, try “What does Subject mean for this Unit, and where would a change matter?” The agent checks the scope and confirmed revision. Proposed wording waits for review under Knowledge → Ontology → Domain language. A [private CONTEXT.md comparison](skills/flech-domain-language/references/preview.md) leaves the repository and workspace unchanged.

For a read-only check, ask “Audit outstanding work across all owners in this workspace.” For a comparison, ask “Reconcile all owners against origin/main. Keep a private checklist and show me proposals before writing.” Reconciliation can use a local Python 3 helper to compare two inventories. It reads only the files you provide. Neither workflow starts a build.

The agent follows the connected Flech guide. You still decide which proposals to accept in Flech.

## While your agent works

The plugin's hooks keep your agent and Flech in step. They run on your machine and send nothing anywhere:

- The first time your agent edits a file in a checkout and no Unit is in work in the session, the edit is held once with a note: `work.here` says where the change belongs. A change no user would notice (a refactor, a typo, a test, a build fix) needs nothing from Flech; the same edit tried again goes through.
- After a `git commit` or `git push`, your agent is reminded that the task the commit finishes can be marked Done in Flech.
- When files changed (by an edit or a `git commit`) and nothing was reported to Flech since, the end of the turn is held once so your agent can report the work, or say that Flech could not be reached. After a report, it is held again only when more files change; an agent that never reports is held once in the session. A report counts only when Flech took it: a refused or failed one leaves the change unreported.
- Your agent is told, when a session starts, resumes or is summarised, that decisions about the product are kept in Flech first and that private notes only point to them.
- At the end of a turn you see what went to Flech since you were last told, for example `Recorded in Flech: 2 decisions, waiting for you to confirm.` Decisions, proposed reversals, questions and proposed answers are counted.
- On Claude Code only: when the agent's private notes of the project changed and no decision, question or answer went to Flech, the end of the turn is held once, so a product decision is recorded there too, or the agent says the note holds none. The notes read are the `*.md` files directly in `memory/` beside the session's transcript and in the repository's shared `memory/` folder, which worktrees and subfolders use. Notes moved elsewhere by a Claude Code setting are not seen. A linked or unreadable folder, or more than 500 files or 16 MB, is left alone.
- A helper agent your agent starts is told the same facts.

In a repository `work.here` says is not in Flech, the hooks stay quiet.

To do this, the plugin keeps one small file per session in its data folder (on Claude Code `~/.claude/plugins/data/`, on Codex the folder Codex gives it), readable by you only. It holds ids, counts, yes-or-no flags and checksums of the private notes (no name and no word of them) only: the repository's address with any user name or token taken off, the most recent repository workspace match, the Unit and task in work, and whether a report was sent. Never your code, a specification's words or a token: Flech's answers are read at fixed places (an id, a task's state, whether this repository is in Flech), so nothing your team wrote in a title or a specification can change what the file says. When a session starts, the plugin removes its own session files that have not changed for 30 days, and nothing else.

The notes never come every turn. Each is written to the file before it is given, and not given when that write fails (a read-only folder, a full disk). With no file at all (no edit or commit was seen in the session) the end of the turn is not held; a file that cannot be made sense of holds it once.

Codex asks you to allow the plugin's hooks before they run: type `/hooks` and trust them. Until you do, Codex skips them and everything else works as before. It asks again after each plugin update, because Codex checks the whole plugin folder before it runs a hook.

## Start work from the Roadmap (Claude Code)

On Claude Code 2.1.287 or later the plugin also brings a mod: code that runs inside Claude Code (`hooks/start-mod.ts`). It lets you start a Unit's work from its card on the Roadmap and follow it there:

- While a Claude Code session is open in a checkout of a repository your workspace has, and the plugin is signed in, the session checks in with Flech every 5 seconds. The card's Start menu then lists it, as "Your Claude Code" and the folder's name.
- When you pick it, the session takes the work and is handed Flech's instruction as a message from the Flech plugin, never as if you had typed it. A session in the middle of a turn takes it at once and starts on it when the turn ends.
- An answer you give on the card is handed to the session the same way, quoted as you wrote it. Stop on the card ends the turn that is running.
- When your agent needs your OK to run a shell command Claude Code would ask you about anyway (its own prompt, not a rule you or your organisation set), the OK shows on the card and in a pane in Claude Code at once. Answer it in either place: the first answer counts and the other one closes. In the pane, choose Allow or Deny on purpose: no single key approves, and the pane opens on "Leave it to Claude Code", so Enter as it opens, or Escape, hands the OK to Claude Code's own prompt, and the card then says "Answer it on your machine.". In auto mode or plan mode the mod never holds an OK. The card holds an OK only when it shows everything Allow approves: an OK for a file change or for another tool's call (whose diff or arguments only Claude Code's dialog shows) is asked in Claude Code, and the card says "Answer it on your machine.".

What it sends Flech, through the plugin's own signed-in connection and nothing else: a key for the session (made from Claude Code's session id), the working folder's name, the checkout's remotes with any user name or token taken off, whether the session is busy, and for an OK the shell command, whole and with any credential Claude Code finds masked, when it fits on one line of 200 characters (for any other OK, a fixed text only). A longer or multi-line command, or one with characters the card cannot show as they are, is never cut: the card says "Answer it on your machine." and Claude Code asks you. For each OK it also says, in one word, how it ended (on the card, in the pane, in Claude Code's dialog, or closed). Never your code, a file or what your agent writes.

Everything else in this plugin works without the mod, and the Start menu still offers "Open in Claude Code", "Open in Codex" and "Copy the line", where your agent takes the work itself. That is how it goes:

- in Codex, which never loads the mod;
- on Claude Code older than 2.1.287;
- where your organisation's managed settings set `allowManagedModsOnly` (Claude Code then refuses mods a person installed, this one included), `allowManagedHooksOnly` or `disableAllHooks`;
- in a session with nothing on screen (`claude -p`, a script), which never checks in;
- while the plugin is not signed in (it looks again each minute).

Without the mod the card still shows what your agent reports, and your agent hears your answers and a Stop when it reads the Unit's work in Flech, but an OK is asked on your machine only.

## Check it

Ask your agent to call `accounts.list`. It should answer with your Flech accounts.

## Keeping it up to date

New tools and guidance come from Flech itself: your agent has them when it starts a new session. The plugin changes less often.

Claude Code does not update this plugin by itself. To get the newest:

```
claude plugin marketplace update {{marketplace}}
claude plugin update {{plugin}}@{{marketplace}}
```

Then start a new session. To have Claude Code do this for you from now on, type `/plugin`, open Marketplaces, choose `{{marketplace}}` and switch on auto-update.

Codex checks for a newer plugin each time it starts, so there is usually nothing to do. To get it now:

```
codex plugin marketplace upgrade {{marketplace}}
```

Then start a new session.

If your agent asks you to sign in again after an update, sign in as before.

To see which version you have: `claude plugin list` or `codex plugin list`. When yours is behind, Flech tells your agent, and your agent tells you.

## If you connected by hand before

If you once pasted a `claude mcp add` or `codex mcp add` line for `{{server}}`, nothing breaks: your agent connects once and keeps using that older entry. To let the plugin's entry take over, remove the older one and sign in once more:

```
claude mcp remove {{server}}
codex mcp remove {{server}}
```

## Sign out

- Claude Code: type `/mcp`, choose the Flech server, then "Clear authentication".
- Codex: `codex mcp logout {{server}}`

## Remove it

```
claude plugin uninstall {{plugin}}@{{marketplace}}
codex plugin remove {{plugin}}@{{marketplace}}
```

## What it holds

- `.mcp.json`: the server's address, the public sign-in client, and the plugin's name and version, which your agent sends with each request so Flech can tell you when a newer plugin is out. There is no secret in this plugin.
- `skills/working-in-flech`: a short page that tells your agent how to work in Flech. The full guide comes from Flech itself each time your agent connects.
- `skills/start`: the skill you call to see where this checkout stands in Flech.
- `hooks/start-mod.json` and `hooks/start-mod.ts`: the mod (Claude Code 2.1.287 or later), named only in Claude Code's manifest. It runs inside Claude Code, reaches Flech only through the plugin's own connection, and writes no file.
- `hooks/hooks.json` and `scripts/`: the hooks above, in plain `sh` (they need only `sh`, `awk`, `sed`, `grep`, `tr`, `cut`, `git`, `cksum`, `wc`, `tail` and, at session start, `find`). `session-start.sh` looks only at your working folder (whether it is a git checkout, and its remotes with any user name or token taken off) and prints a few lines for your agent; `pre-edit-nudge.sh`, `record-edit.sh`, `record-flech-answers.sh`, `commit-reminder.sh`, `stop-report.sh` and `subagent-start.sh` share `flech-state.sh`, which reads and writes the session's file. None sends anything anywhere, and none fails your session: a hook that cannot read or write its file lets the edit through and holds nothing.
