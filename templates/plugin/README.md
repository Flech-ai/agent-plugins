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
