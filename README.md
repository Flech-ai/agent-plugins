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

## For maintainers

Everything here is written by `scripts/build.py` from three sources:

- `environments.json`: one entry per Flech environment (plugin name, server name, address, public client id), plus the marketplace's name and the repository people install from.
- `templates/plugin/skills/working-in-flech/SKILL.md`: the one copy of the working essentials. The full guide is sent by Flech when an agent connects, so this page stays short.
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

A change reaches people who installed already only when an entry's `version` goes up.
