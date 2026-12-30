# Flech plugins for Claude Code and Codex

One install connects your agent to Flech. You type no address and no client id: the plugin carries them. Then you sign in through your browser, as you do for Flech itself.

## Flech (beta)

Claude Code:

```
claude plugin install flech-beta --marketplace Flech-ai/agent-plugins
```

Then start `claude`, type `/mcp`, choose the Flech server (`plugin:flech-beta:flech-beta`) and sign in.

Codex:

```
codex plugin marketplace add Flech-ai/agent-plugins && codex plugin add flech-beta@flech
codex mcp login flech-beta
```

To check it, ask your agent to call `accounts.list`. Signing out, removing it and the rest are in [plugins/flech-beta/README.md](plugins/flech-beta/README.md).

Nothing needs pasting into `CLAUDE.md` or `AGENTS.md`: the plugin brings a short session-start note, a `start` skill (Claude Code `/flech-beta:start`, Codex `$start`) and hooks that keep your agent and Flech in step while it works. Codex asks you to allow the hooks: type `/hooks` and trust them. On Claude Code 2.1.287 or later a mod lets you start a Unit's work from its card on Flech's Roadmap and answer your agent there; everything else works without it.

## For maintainers

Everything here is written by `scripts/build.py` from these sources:

- `environments.json`: one entry per Flech environment (plugin name, server name, address, public client id), plus the marketplace's name and the repository people install from.
- `templates/plugin/skills/working-in-flech/SKILL.md`: the one copy of the working essentials. The full guide is sent by Flech when an agent connects, so this page stays short.
- `templates/plugin/skills/start/SKILL.md` supplies the existing `start` command.
- `templates/plugin/skills/flech-*/SKILL.md` contains the 17 named workflows for [Claude Code and Codex](plugins/flech-beta/README.md#workflow-skills). Keep the name and directory identical. The reconciliation checker reads two local JSON inventories.
- `templates/plugin/hooks/hooks.json` and `templates/plugin/scripts/`: the hooks both agents run (POSIX sh with awk, sed, git, cksum, wc and tail, and find in `session-start.sh`; local only; always exit 0). Besides the edit nudge, the commit reminder and the report note, they count the decisions, questions and proposed answers Flech took and show the person that count at Stop (`systemMessage`, which [Claude Code](https://code.claude.com/docs/en/hooks) shows as a warning message and [Codex](https://learn.chatgpt.com/docs/hooks) surfaces as a warning), and on Claude Code hold the end of a turn once when private notes changed and nothing was recorded. The notes are read in two folders (counted once when they are one): `memory/` beside the transcript, and `memory/` of the main checkout (from `git rev-parse --git-common-dir`, `<projects>` taken from the transcript path), which [Claude Code shares](https://code.claude.com/docs/en/memory) between a repository's worktrees and subfolders. Three cases stay unseen: a project folder name over 200 characters, the `autoMemoryDirectory` setting and `CLAUDE_CODE_PROJECT_DIR_NAME`. A session that moved into another repository compares nothing. `flech-state.sh` is what they share: the session's state file (ids, counts, flags and checksums only, made with `umask 077`, in `CLAUDE_PLUGIN_DATA` on Claude Code and `PLUGIN_DATA` on Codex, told apart by Codex setting `PLUGIN_ROOT` to the same folder as `CLAUDE_PLUGIN_ROOT`) and a small JSON reader that reads one object and gives the values at exact paths, so `record-flech-answers.sh` reads Flech's answers (`structuredContent`, or the JSON in `content[0].text`) at their real field names and never matches text the team wrote. It takes only this plugin's server's tools: Claude Code's `mcp__plugin_<plugin>_<server>__<tool>`, and Codex's `mcp__<server>__<tool>` with or without its 12-hex environment or collision suffix (from `codex-rs`, `codex-mcp/src/tools.rs` and `core/src/tools/handlers/mcp.rs`); a call Flech answers with `isError` changes nothing. The hooks are built from the clients' documented shapes: Claude Code's [hooks reference](https://code.claude.com/docs/en/hooks) and [plugin manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference) (its environment variables), Codex's [hooks](https://learn.chatgpt.com/docs/hooks) and [plugin packaging](https://developers.openai.com/plugins/build/plugins) pages and its generated hook schemas (openai/codex, `codex-rs/hooks/schema/generated`). One `hooks.json` serves both: matchers use only names both read alike (`Edit|Write|MultiEdit|NotebookEdit|apply_patch`, `Bash`, and one regular expression for Flech's tools), and Codex ignores Claude Code's `if`.
- `templates/plugin/hooks/start-mod.ts` and `start-mod.json`: the mod (Claude Code's function hooks, 2.1.287 or later). `start-mod.json` is named only by Claude Code's manifest (`"hooks"`, loaded together with `hooks/hooks.json`), so `hooks.json`, which Codex reads too, never names a module. Flech's tool names (`unit.start.check`, `.take`, `.update`, `.wait`) and the events it sends are spelled once, at the top of the file. `tests/mod/start-mod.test.mjs` runs it on Node 22.18 or later against a stand-in engine and a stand-in Flech; `scripts/test_hooks.py` runs that too. Type-check it with the `tsconfig.json` in the header of the `claude-code` types Claude Code writes.
- `tests/hooks/fixtures/<client>/`: recorded hook input for each client, from those same shapes. `scripts/test_hooks.py` runs every hook on them.
- `templates/`: the READMEs.

After any change, run:

```
python3 scripts/build.py          # writes the plugins and both marketplace files
python3 scripts/build.py --check  # exit 1 when what is on disk is not what the sources give
claude plugin validate . && claude plugin validate plugins/flech-beta
python3 tests/test_skills.py     # check packaged skills and exercise the reconciliation checker
python3 scripts/test_hooks.py     # every hook on both clients' recorded input, and the mod on Node 22.18 or later
scripts/prove-mod.sh --dry-run    # the owner's proof of the mod, walked on a simulated session; starts no agent
```

To add production: put its client id in the `flech` entry of `environments.json` (it is `null` until production has one; an entry without a client id is not built), then run the build. Never guess a client id.

The address must stay byte for byte as Flech's sign-in knows it: lower case, no trailing slash. The build refuses any other shape. Codex derives its sign-in callback from that exact text.

Both agents read the same plugin folder: `.claude-plugin/plugin.json` is Claude Code's manifest, `.codex-plugin/plugin.json` is Codex's, and they share `.mcp.json` and `skills/`. `.claude-plugin/marketplace.json` is Claude Code's catalogue and `.agents/plugins/marketplace.json` is Codex's.

The shared `.mcp.json` also carries the plugin's name and version as a request header, `X-Flech-Plugin: <plugin>/<version>`, under two keys: `headers` (Claude Code reads it) and `http_headers` (Codex reads it). Each agent leaves the other's key alone. Flech uses it for one thing: telling a person whose plugin is behind how to update it.

`version` lives in `environments.json` and reaches the two plugin manifests only. A marketplace entry never carries one; `--check` fails if it does.

### How a change reaches people

- Claude Code, Copilot and Gemini: only when the plugin's `version` goes up, and then only when the person updates (or has switched auto-update on). Files changed under the same version reach nobody.
- Codex: every commit on `main` reaches people the next time they start Codex, whatever the version says.

So `main` is the release channel, and every commit on it is a release.

### Releasing

1. Work on a branch. Batch what is ready: one release, not several small ones.
2. Raise `version` in `environments.json` for each plugin whose files change, and add a heading `## <plugin> <version>` to `CHANGELOG.md` saying what changes for the person.
3. Run the build, `--check` and the validator (above). `--check` fails when a plugin's files differ from its last `<plugin>--v*` tag under the same version, when the version is lower than that tag's, when the changelog has no heading for the version, or when a marketplace entry carries a version. With no tag yet it says so and skips the first two.
4. Merge the branch to `main`, then tag the merge `<plugin>--v<version>` (for example `flech-beta--v0.2.0`) and push the tag.
5. Tell Flech the newest version: set the deployment's `mcp_plugin` (name and version) in its apps root, and deploy. From then on a person on an older plugin is told how to update.

The plugin carries hooks, so never push a change that is only a README or a comment to `main`: Codex asks people to review a plugin's hooks again whenever any file in the plugin's folder changes.

`python3 scripts/build.py --self-test` tries the checks themselves on invented repositories in a temporary folder, and runs `scripts/test_hooks.py` on the plugin it builds there: each hook picked as each client picks it, run on the recorded input with that client's variables, and checked for the first edit held once, Stop held once for each batch of changes (a report ends a batch, a commit counts as a change), old session files removed and nothing else, the nudge failing open, the end-of-turn note never holding every turn (a read-only folder, a write the disk dropped, a garbled file asked about once), team content in Flech's answers spelling ids, flags and errors changing nothing, a refused report leaving the change unreported, the tool names taken and refused, the data folder per client, the file's mode, the answer shapes each client may hand over, and wording (statements of fact, never commands). `python3 scripts/test_hooks.py` alone runs the same on `plugins/`.

`scripts/prove-mod.sh` is for a person with Claude Code (and Codex, for its line) installed and signed in: it runs one real Claude Code session with the mod as `templates/` builds it, pointed at a stand-in Flech on this machine, beside a probe plugin that watches the engine and changes nothing (two throwaway plugins named with `--plugin-dir`, since a plugin names one hooks module; nothing is installed; your own user settings left out with `--setting-sources project,local`, so your permission rules do not decide its steps, and a step a managed rule decides reads NOT RUN), and prints PASS, FAIL or NOT RUN, with the reason, for each thing the mod only assumes (the app-only call, the timer, a hand-over while idle and while busy, ending a turn, an OK held for minutes, the pane in the terminal, the Desktop app and VS Code, Codex loading the hooks). `--dry-run` says what it would do and runs no agent.

`scripts/check-client-facts.sh` is for a person with both agents installed: in a throwaway home it runs each agent once with a throwaway plugin and prints what the hooks only assume (the session id, the data folder, whether a held edit's reason reaches the model, whether Claude Code asks to approve a plugin's hooks). It passes keys over a pipe and exports them inside the clean shell that starts the agent (never on a command line), keeps Codex on its file credential store, removes the `auth.json` its own Codex login wrote when it ends, and refuses a `FACTS_*` folder that is, is inside or holds your own `~/.claude*`, `~/.codex*` or `~/.config/flech*` (links resolved, case ignored). `--dry-run` tries all of that on invented input and runs no agent.
