#!/bin/sh
# Flech (beta): what the agent is told when a session starts in a git checkout.
# Local only: no network, no sign-in, nothing written. It looks at the working folder and nothing else.
# It never fails the session: any error prints nothing, and the exit status is always 0.
# Keep this file and hooks.json stable: Codex asks the person to trust them again whenever either changes.

trap 'exit 0' EXIT
GIT_TERMINAL_PROMPT=0
GIT_OPTIONAL_LOCKS=0
export GIT_TERMINAL_PROMPT GIT_OPTIONAL_LOCKS

say() {
  command -v git >/dev/null 2>&1 || return 0
  [ "$(git rev-parse --is-inside-work-tree 2>/dev/null)" = "true" ] || return 0

  # Each fetch address with the user and any token taken off. One that still holds an @ afterwards is left out.
  shown=$(git remote -v 2>/dev/null | awk '$3 == "(fetch)" { print $2 }' | head -n 3 \
    | sed -e 's#^\([A-Za-z][A-Za-z0-9+.-]*://\)[^/]*@#\1#' -e 's#^[^/:]*@##' \
    | awk 'length($0) > 0 && length($0) <= 120 && $0 !~ /@/ && $0 !~ /^[\/.~]/ && $0 !~ /[^A-Za-z0-9_.:\/~+-]/ { printf "%s%s", sep, $0; sep = ", " }')

  if [ -n "$shown" ]; then
    where="This folder is a git checkout (remotes: $shown)."
  else
    where="This folder is a git checkout."
  fi

  printf '%s\n' "The person uses Flech, which keeps what their team promised the people who use the product (Intents) and the work that delivers it (Units). $where Before changing what the product does for its users, the working-in-flech skill applies: its first step is calling work.here. A change no user would notice (a refactor, a typo, a test) needs nothing from Flech. The plugin's start skill shows where this checkout stands."
}

out=$(say 2>/dev/null)
[ -n "$out" ] && printf '%s\n' "$out"
exit 0
