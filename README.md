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

Nothing needs pasting into `CLAUDE.md` or `AGENTS.md`: the plugin brings a short session-start note and a `start` skill (Claude Code `/flech-beta:start`, Codex `$start`). Codex asks once to allow Flech's start hook: type `/hooks` and trust it.

## For maintainers

Everything here is written by `scripts/build.py` from three sources:

- `environments.json`: one entry per Flech environment (plugin name, server name, address, public client id), plus the marketplace's name and the repository people install from.
- `templates/plugin/skills/working-in-flech/SKILL.md`: the one copy of the working essentials. The full guide is sent by Flech when an agent connects, so this page stays short.
- `templates/plugin/skills/start/SKILL.md`: the `start` skill. `templates/plugin/hooks/hooks.json` and `templates/plugin/scripts/session-start.sh`: the session-start hook both agents run (POSIX sh, local only, always exits 0).
- `templates/`: the READMEs.

After any change, run:

```
python3 scripts/build.py          # writes the plugins and both marketplace files
python3 scripts/build.py --check  # exit 1 when what is on disk is not what the sources give
claude plugin validate . && claude plugin validate plugins/flech-beta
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

`python3 scripts/build.py --self-test` tries the checks themselves on invented repositories in a temporary folder.
