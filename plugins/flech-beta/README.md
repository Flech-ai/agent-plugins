# Flech (beta) for your agent

This plugin connects Claude Code or Codex to Flech (beta). It carries the address and everything else the connection needs, so there is nothing to type but the install line. You sign in through your browser, the same way you sign in to Flech.

## Claude Code

Install it:

```
claude plugin install flech-beta --marketplace Flech-ai/agent-plugins
```

Sign in: start `claude`, type `/mcp`, choose the Flech server (it is listed as `plugin:flech-beta:flech-beta`) and sign in in the browser that opens.

## Codex

Install it:

```
codex plugin marketplace add Flech-ai/agent-plugins && codex plugin add flech-beta@flech
```

Sign in:

```
codex mcp login flech-beta
```

Your browser opens. When it says you can close the tab, start a new Codex session.

## Check it

Ask your agent to call `accounts.list`. It should answer with your Flech accounts.

## If you connected by hand before

If you once pasted a `claude mcp add` or `codex mcp add` line for `flech-beta`, nothing breaks: your agent connects once and keeps using that older entry. To let the plugin's entry take over, remove the older one and sign in once more:

```
claude mcp remove flech-beta
codex mcp remove flech-beta
```

## Sign out

- Claude Code: type `/mcp`, choose the Flech server, then "Clear authentication".
- Codex: `codex mcp logout flech-beta`

## Remove it

```
claude plugin uninstall flech-beta@flech
codex plugin remove flech-beta@flech
```

## What it holds

- `.mcp.json`: the server's address and the public sign-in client. There is no secret in this plugin.
- `skills/working-in-flech`: a short page that tells your agent how to work in Flech. The full guide comes from Flech itself each time your agent connects.
