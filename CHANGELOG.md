# Changes

One heading per release, `## <plugin> <version>`, newest first. A release is tagged `<plugin>--v<version>`.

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
