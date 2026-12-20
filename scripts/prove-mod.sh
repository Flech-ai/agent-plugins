#!/bin/sh
# The owner's proof of the plugin's mod: one real Claude Code session against a stand-in Flech on this machine, one line per
# thing the mod only assumes (PASS, FAIL or NOT RUN, with the reason). Everything is in scripts/prove_mod.py; this is its door.
#
#   scripts/prove-mod.sh                     the terminal session, then Codex (OPENAI_API_KEY, or PROVE_CODEX_HOME)
#   scripts/prove-mod.sh --surface vscode    the pane in VS Code's Claude Code panel (also: desktop)
#   scripts/prove-mod.sh --dry-run           what it would do; runs no agent, signs in nowhere, needs no Claude Code
#   scripts/prove-mod.sh --help              every option
#
# Needs python3. The run itself needs Claude Code 2.1.287 or later, signed in, in a terminal 144 columns wide or more.
exec python3 "$(dirname "$0")/prove_mod.py" "$@"
