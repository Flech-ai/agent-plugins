# Changes

One heading per release, `## <plugin> <version>`, newest first. A release is tagged `<plugin>--v<version>`.

## flech-beta 0.9.0

- `flech-break-down` splits a Unit into draft plans that can each go Live on their own, with their order, reasons and tasks. You review and approve them in Flech.
- `flech-plan` now adds tasks to one named plan, and a build works on one approved plan at a time.

## flech-beta 0.8.0

- When your agent records decisions, questions or proposed answers in Flech, you now see how many at the end of its turn, and that they wait for you.
- On Claude Code, if the agent changed its private notes and recorded none of those in Flech, the end of its turn is held once, so a product decision does not stay only in a note. The plugin keeps one checksum of the notes and none of their words.

## flech-beta 0.7.0

- Claude Code and Codex can use `flech-domain-language` to resolve workspace terms by scope, check linked work and propose wording for human review.
- New and resumed sessions check the confirmed definitions relevant to their Unit. A local checker pins CONTEXT.md and verifies private review downloads without replacing the file.

## flech-beta 0.6.1

- A new session checks the signed-in account and workspace before product work. A clear checkout match can supply a missing workspace. Ambiguity needs a choice, and an unattended helper can report a blocker.
- The working guide maps requests to skills and keeps product outcomes and agent handovers in Flech. Helpers lose stale Unit and task hints when the repository match changes or becomes ambiguous.

## flech-beta 0.6.0

- Claude Code and Codex gain 16 [Flech workflow skills](plugins/flech-beta/README.md#workflow-skills), from discovery and design through delivery review. Each new name starts with `flech-`. The existing commands keep their names.
- Use `flech-audit-workspace` for a read-only inventory or `flech-reconcile` to compare all owners’ work with a pinned revision. Its optional local checker flags missing versions, pending decisions and gaps across two scans. People still accept proposals.

## flech-beta 0.5.3

- An OK in the pane is given only by choosing Allow on purpose; no single key approves. The pane opens on "Leave it to Claude Code", so Enter there hands the OK to Claude Code's own prompt.
- The plugin now also tells Flech how each OK ended: answered on the card, in the pane, or in Claude Code's own dialog, closed without an answer, or closed by Claude Code. It is one word, with nothing of the command, and helps tell why an OK did not reach the card.

## flech-beta 0.5.2

- Your agent records as it works, not afterwards: before it changes a Unit it asks Flech what relies on it; a choice it makes itself (a default, a limit, a trade-off) is written as a Decision for you to confirm, with the options it turned down; a question it puts to you carries its recommendation and the trade-off; its report names every check it ran and how it went; a lesson worth keeping is proposed to your team; and finished work is proposed for you to accept.

## flech-beta 0.5.1

- The Roadmap card shows an OK only when Claude Code really asks you. Before, every call the plugin, or another plugin, made to its own server showed there for a moment as an OK waiting for you, many times a minute while work ran.
- An OK you answer in Claude Code's own dialog now leaves the card when the call runs, instead of being cleared early by those calls, which left Flech unsure you had answered.

## flech-beta 0.5.0

- Start a Unit's work from its card on Flech's Roadmap and follow it there (Claude Code 2.1.287 or later). The plugin brings a mod, code that runs inside Claude Code: while a session is open in a checkout of your workspace's repository it checks in with Flech every 5 seconds, so the card's Start menu lists it. Pick it and the session takes the work, handed over as a message from the Flech plugin, never as if you had typed it. Your answers on the card reach the session the same way, and Stop ends the turn that is running.
- When your agent needs your OK to run a shell command Claude Code would ask you about anyway, the OK shows on the card and in a pane in Claude Code: answer it in either place, and the other one closes. Escape leaves it to Claude Code's own prompt, and the card says to answer it on your machine. A file change or another tool's call is asked in Claude Code only, since only its dialog shows the change. In auto mode, plan mode, or for a rule you or your organisation set, the OK stays with Claude Code.
- The mod sends Flech only a key for the session, the folder's name, the checkout's remotes without any user name or token, whether the session is busy, and an OK's command when it fits whole on one line of 200 characters (a longer one is asked on your machine only, never cut); never your code. It uses the plugin's own sign-in.
- Without the mod nothing changes: Codex never loads it, nor does Claude Code where an organisation allows only its own mods (`allowManagedModsOnly`). The Start menu's "Open in Claude Code", "Open in Codex" and "Copy the line" work everywhere.

## flech-beta 0.4.0

- Your agent and Flech stay in step while it works, through hooks that run on your machine and send nothing anywhere. The first time your agent edits a file in a checkout with no Unit in work, the edit is held once with a note saying where the change belongs; a change no user would notice goes through when tried again. After a commit or push, your agent is reminded that the task it finishes can be marked Done in Flech. When files changed (by an edit or a commit) and nothing was reported to Flech since, the end of the turn is held once so your agent reports the work, or says that Flech could not be reached; after a report it is held again only when more files change. Helper agents are told the same.
- The edit note comes once in a session, the end-of-turn note once for each batch of changes, and none speaks in a repository Flech does not know. A note the plugin cannot record (a read-only or full disk) is not given, so none comes every turn. A report counts only when Flech took it. Session files older than 30 days are removed when a session starts.
- The plugin keeps one small file per session in its own data folder, readable by you only: ids and yes-or-no flags only, never your code, a specification's words or a token. It reads Flech's answers at fixed places, so what your team wrote in a title or a specification never changes it.
- Codex asks you to allow the new hooks: type `/hooks` and trust them. Until you do, Codex skips them and everything else works as before.

## flech-beta 0.3.2

- In Claude Code, asking Flech where something belongs no longer fails after a minute. Flech takes up to about three minutes to look through what your team has, and Claude Code now waits for it (up to ten minutes) instead of giving up at 60 seconds. Codex already waited.

## flech-beta 0.3.1

- Your agent never answers a question Flech asked, makes a choice you were asked, or confirms anything for you. When it asks you to choose what the product does or how the work is cut, it keeps the question on the Intent, relays your answer as a proposal you take in Flech, and writes the decision it settles in the Unit for you to confirm. Questions about code only are left out.

## flech-beta 0.3.0

- A new `start` skill answers "where does this checkout stand in Flech?": it says what is in work here and offers the next step. Nothing to paste into CLAUDE.md or AGENTS.md any more; it never writes either file unless you say yes.
- Your agent is told, when a session starts in a git checkout, that you use Flech and to ask it before changing what the product does for its users. This runs on your machine only: no network, no sign-in, and it never shows a remote that holds a password or token.
- Codex asks you once to allow Flech's start hook (type `/hooks` and trust it). Until you do, Codex skips it and everything else works as before.

## flech-beta 0.2.0

- Your agent now asks Flech where a change belongs before it changes what the product does for its users, without you having to mention Flech.
- The plugin tells Flech its version, so Flech can say when a newer plugin is out and how to get it.
- The README says how to keep the plugin up to date.

## flech-beta 0.1.0

- The first plugin: the connection to Flech (beta), the sign-in through your browser, and a short page on how to work there.
