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

## While your agent works

The plugin's hooks keep your agent and Flech in step. They run on your machine and send nothing anywhere:

- The first time your agent edits a file in a checkout and no Unit is in work in the session, the edit is held once with a note: `work.here` says where the change belongs. A change no user would notice (a refactor, a typo, a test, a build fix) needs nothing from Flech; the same edit tried again goes through.
- After a `git commit` or `git push`, your agent is reminded that the task the commit finishes can be marked Done in Flech.
- When files changed (by an edit or a `git commit`) and nothing was reported to Flech since, the end of the turn is held once so your agent can report the work, or say that Flech could not be reached. After a report, it is held again only when more files change; an agent that never reports is held once in the session. A report counts only when Flech took it: a refused or failed one leaves the change unreported.
- A helper agent your agent starts is told the same facts.

In a repository `work.here` says is not in Flech, the hooks stay quiet.

To do this, the plugin keeps one small file per session in its data folder (on Claude Code `~/.claude/plugins/data/`, on Codex the folder Codex gives it), readable by you only. It holds ids and yes-or-no flags only: the repository's address with any user name or token taken off, the Unit and task in work, and whether a report was sent. Never your code, a specification's words or a token: Flech's answers are read at fixed places (an id, a task's state, whether this repository is in Flech), so nothing your team wrote in a title or a specification can change what the file says. When a session starts, the plugin removes its own session files that have not changed for 30 days, and nothing else.

The notes never come every turn. Each is written to the file before it is given, and not given when that write fails (a read-only folder, a full disk). With no file at all (no edit or commit was seen in the session) the end of the turn is not held; a file that cannot be made sense of holds it once.

Codex asks you to allow the plugin's hooks before they run: type `/hooks` and trust them. Until you do, Codex skips them and everything else works as before. It asks again after each plugin update, because Codex checks the whole plugin folder before it runs a hook.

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
- `hooks/hooks.json` and `scripts/`: the hooks above, in plain `sh` (they need only `sh`, `awk`, `sed`, `grep`, `tr`, `cut`, `git` and, at session start, `find`). `session-start.sh` looks only at your working folder (whether it is a git checkout, and its remotes with any user name or token taken off) and prints a few lines for your agent; `pre-edit-nudge.sh`, `record-edit.sh`, `record-flech-answers.sh`, `commit-reminder.sh`, `stop-report.sh` and `subagent-start.sh` share `flech-state.sh`, which reads and writes the session's file. None sends anything anywhere, and none fails your session: a hook that cannot read or write its file lets the edit through and holds nothing.
