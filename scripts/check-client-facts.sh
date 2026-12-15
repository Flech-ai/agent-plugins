#!/bin/sh
# What the plugin's hooks only assume from the documentation, checked on the real agents, in a throwaway home.
#
#   scripts/check-client-facts.sh [--dry-run] [claude] [codex]      (both agents when none is named)
#
# It makes a new temporary folder holding a throwaway plugin (flech-facts-check: hooks that record what each agent hands
# them, a PreToolUse hook that holds the first edit once with a check word, and a tiny local MCP server with one tool named
# work.here), a local marketplace for it and a git checkout to work in. Each agent runs with HOME, CLAUDE_CONFIG_DIR and
# CODEX_HOME inside that folder and a clean environment: it never reads or writes your ~/.claude*, ~/.codex* or
# ~/.config/flech*, and the Flech plugin is not involved. Then it prints, per agent:
#   - the session_id each hook was given, and whether a helper agent's hooks got the same one;
#   - the data folder each hook was given (CLAUDE_PLUGIN_DATA, PLUGIN_DATA) and whether it could write there;
#   - whether a PreToolUse deny with a reason reached the model (the model repeats the check word) and whether the same
#     edit tried again went through;
#   - how the MCP tool's name is spelled in PostToolUse, and whether the Flech plugin's matcher would pick it;
#   - Claude Code: whether the plugin's hooks ran after a plain install with no approval step (in a -p run; the interactive
#     question is printed as a manual step); Codex: whether the hooks were skipped until trusted, then ran with
#     --dangerously-bypass-hook-trust for that one run.
#
# Sign-in, never your own. Costs a few model calls per agent.
#   Claude Code: ANTHROPIC_API_KEY (or CLAUDE_CODE_OAUTH_TOKEN) from your environment, or FACTS_CLAUDE_CONFIG_DIR naming a
#     throwaway config folder you signed in to yourself. With the key in its environment Claude Code needs no stored login:
#     "In non-interactive mode (-p), the key is always used when present" (code.claude.com/docs/en/authentication,
#     "Authentication precedence"), and the key ranks above every stored login. Its stored logins, the macOS Keychain
#     entry included, are keyed to CLAUDE_CONFIG_DIR ("keys the macOS Keychain entry to that directory too", same page,
#     "Credential management"), which is in the throwaway folder: any Keychain lookup it makes is for that folder's entry,
#     never yours. The documentation does not say that it makes none.
#   Codex: OPENAI_API_KEY, signed in with `codex login --with-api-key` in the throwaway home, or FACTS_CODEX_HOME naming a
#     throwaway home you signed in to. Every codex command gets -c cli_auth_credentials_store="file" and
#     -c mcp_oauth_credentials_store="file" ("file uses CODEX_HOME/auth.json"), so Codex never reaches the keyring; the
#     auth.json this script's login wrote is removed when the script ends, however it ends.
#   A key never goes on a command line, where any user's ps can read it: it goes over a pipe from the shell's own printf,
#   and is exported inside the clean shell that starts the agent (Codex's login reads it on its standard input).
#   FACTS_CLAUDE_CONFIG_DIR and FACTS_CODEX_HOME are resolved (links followed, case ignored) and refused when they are,
#   are inside, or hold one of your own ~/.claude*, ~/.codex* or ~/.config/flech* (each resolved too).
# --dry-run builds everything, tries the throwaway plugin's own parts (the MCP server, the hooks, the report), the clean
# environment's secret passing and the folder refusals on invented input, prints the agent commands, and runs no agent.
# Needs sh, git, python3 and (for --dry-run) pgrep. Leaves the temporary folder in place and prints its path, at the start and at the end.

set -eu

DRY=0
WANT=""
for a in "$@"; do
  case $a in
    --dry-run) DRY=1 ;;
    claude | codex) WANT="$WANT $a" ;;
    *) echo "check-client-facts.sh: the options are --dry-run, claude and codex" >&2; exit 2 ;;
  esac
done
[ -n "$WANT" ] || WANT=" claude codex"

unset CDPATH
HERE=$(cd "$(dirname "$0")/.." && pwd)
command -v python3 >/dev/null 2>&1 || { echo "check-client-facts.sh: python3 is needed" >&2; exit 2; }
command -v git >/dev/null 2>&1 || { echo "check-client-facts.sh: git is needed" >&2; exit 2; }

# At the end, however the script ends: the key file this script's own login wrote is removed (nothing else is), and the
# throwaway folder's path is printed again, on the script's own output (fd 3: a signal can end it inside a command whose
# output goes to a file).
exec 3>&1
W=''
WROTE_KEY=''
finish() {
  _status=$?
  if [ -n "$WROTE_KEY" ] && { [ -f "$WROTE_KEY" ] || [ -L "$WROTE_KEY" ]; }; then
    rm -f -- "$WROTE_KEY" && echo "Removed the key file this check's login wrote: $WROTE_KEY" >&3
  fi
  [ -z "$W" ] || echo "The throwaway folder is kept: $W" >&3
  exit "$_status"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# A folder with every link resolved, or a failure when it is not a folder.
real_dir() { (cd -- "$1" 2>/dev/null && pwd -P); }
lower() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }

# Refuses a folder that is, is inside, or holds one of your own agents' folders and files: ~/.claude* (~/.claude.json
# too), ~/.codex* and ~/.config/flech*. Both sides are compared with links resolved and case ignored (a Mac's disk
# ignores case). Prints the resolved folder.
refuse_own() {
  _cand=$(real_dir "$1") || { echo "check-client-facts.sh: $1 is not a folder" >&2; exit 2; }
  _c=$(lower "$_cand")
  [ "$_cand" != / ] || { echo "check-client-facts.sh: $1 holds your own agents' folders; name a throwaway one" >&2; exit 2; }
  for _own in "$HOME"/.claude* "$HOME"/.codex* "$HOME"/.config/flech*; do
    [ -e "$_own" ] || [ -L "$_own" ] || continue
    if [ -d "$_own" ]; then _real=$(real_dir "$_own") || _real=$_own
    else _real=$(real_dir "${_own%/*}")/${_own##*/} || _real=$_own
    fi
    for _p in "$_own" "$_real"; do
      _p=$(lower "$_p")
      case $_c/ in "$_p"/*) echo "check-client-facts.sh: $1 is your own agent's folder $_own, or inside it; name a throwaway one" >&2; exit 2 ;; esac
      case $_p/ in "$_c"/*) echo "check-client-facts.sh: $1 holds your own agent's $_own; name a throwaway one" >&2; exit 2 ;; esac
    done
  done
  printf '%s\n' "$_cand"
}
CLAUDE_CFG='' CODEX_DIR=''
[ -z "${FACTS_CLAUDE_CONFIG_DIR:-}" ] || CLAUDE_CFG=$(refuse_own "$FACTS_CLAUDE_CONFIG_DIR")
[ -z "${FACTS_CODEX_HOME:-}" ] || CODEX_DIR=$(refuse_own "$FACTS_CODEX_HOME")

# run_clean <command...>: runs the command in a clean environment (HOME=$AGENT_HOME, $AGENT_VAR=$AGENT_DIR, PATH, TMPDIR,
# LANG, TERM=dumb) with standard input from /dev/null and at most one secret, $SECRET_NAME with the value $SECRET_VALUE.
# The value goes over a pipe from the shell's own printf (a builtin: no program is started with it as an argument) and is
# exported inside the new shell, so it is never on env's or any other command line.
AGENT_HOME='' AGENT_VAR=FACTS_UNUSED AGENT_DIR='' SECRET_NAME='' SECRET_VALUE=''
run_clean() {
  printf '%s' "$SECRET_VALUE" | env -i HOME="$AGENT_HOME" "$AGENT_VAR=$AGENT_DIR" PATH="$PATH" TMPDIR="${TMPDIR:-/tmp}" \
    LANG="${LANG:-en_US.UTF-8}" TERM=dumb FACTS_SECRET_NAME="$SECRET_NAME" /bin/sh -c '
      secret=""
      IFS= read -r secret || :
      if [ -n "$FACTS_SECRET_NAME" ] && [ -n "$secret" ]; then export "$FACTS_SECRET_NAME=$secret"; fi
      unset secret FACTS_SECRET_NAME
      exec "$@" </dev/null' facts "$@" 3>&-
}
# Codex with its credential stores forced to files in CODEX_HOME, never the keyring, in every command.
codex_run() { run_clean codex -c 'cli_auth_credentials_store="file"' -c 'mcp_oauth_credentials_store="file"' "$@"; }
# Codex's login reads the key on its standard input, over a pipe from the shell's own printf.
codex_login() {
  printf '%s' "$OPENAI_API_KEY" | env -i HOME="$AGENT_HOME" CODEX_HOME="$AGENT_DIR" PATH="$PATH" TMPDIR="${TMPDIR:-/tmp}" \
    LANG="${LANG:-en_US.UTF-8}" TERM=dumb \
    codex -c 'cli_auth_credentials_store="file"' -c 'mcp_oauth_credentials_store="file"' login --with-api-key 3>&-
}
# A value quoted for sh.
quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }

W=$(mktemp -d "${TMPDIR:-/tmp}/flech-facts.XXXXXX")
W=$(cd "$W" && pwd -P)
WORD="periwinkle-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')"
P=$W/market/plugins/flech-facts-check
mkdir -p "$P/.claude-plugin" "$P/.codex-plugin" "$P/hooks" "$P/scripts" "$W/market/.claude-plugin" "$W/market/.agents/plugins" \
  "$W/log" "$W/out" "$W/home" "$W/work"

# The throwaway plugin.
cat >"$W/market/.claude-plugin/marketplace.json" <<'EOF'
{"name": "flech-facts-check", "owner": {"name": "check"}, "description": "A throwaway check of hook facts.",
 "plugins": [{"name": "flech-facts-check", "source": "./plugins/flech-facts-check"}]}
EOF
cat >"$W/market/.agents/plugins/marketplace.json" <<'EOF'
{"name": "flech-facts-check", "interface": {"displayName": "Flech facts check"},
 "plugins": [{"name": "flech-facts-check", "source": {"source": "local", "path": "./plugins/flech-facts-check"},
              "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}, "category": "Productivity"}]}
EOF
cat >"$P/.claude-plugin/plugin.json" <<'EOF'
{"name": "flech-facts-check", "version": "0.0.1", "description": "A throwaway check of hook facts."}
EOF
cat >"$P/.codex-plugin/plugin.json" <<'EOF'
{"name": "flech-facts-check", "version": "0.0.1", "description": "A throwaway check of hook facts.", "skills": "./skills/",
 "mcpServers": "./.mcp.json", "interface": {"displayName": "Flech facts check", "shortDescription": "A throwaway check",
 "developerName": "check", "category": "Productivity"}}
EOF
mkdir -p "$P/skills"
cat >"$P/.mcp.json" <<EOF
{"mcpServers": {"flech-facts": {"command": "python3", "args": ["$P/scripts/server.py"]}}}
EOF

# The same command form as the Flech plugin's hooks.json, so this also shows that form works.
python3 - "$P/hooks/hooks.json" <<'EOF'
import json, sys
def handler(label):
    return {"type": "command", "command": f"python3 \"${{CLAUDE_PLUGIN_ROOT}}/scripts/record.py\" {label}", "timeout": 10}
hooks = {
    "SessionStart": [{"hooks": [handler("SessionStart")]}],
    "PreToolUse": [{"matcher": "Edit|Write|MultiEdit|NotebookEdit|apply_patch", "hooks": [handler("PreToolUse")]}],
    "PostToolUse": [{"matcher": "*", "hooks": [handler("PostToolUse")]}],
    "Stop": [{"hooks": [handler("Stop")]}],
    "SubagentStart": [{"hooks": [handler("SubagentStart")]}],
}
open(sys.argv[1], "w").write(json.dumps({"hooks": hooks}, indent=2) + "\n")
EOF

cat >"$P/scripts/record.py" <<EOF
# Records what the agent hands a hook (its stdin and the plugin variables) and holds the first edit once with a check word.
import json, os, sys, time
LOG = "$W/log/events.jsonl"
WORD = "$WORD"
label = sys.argv[1]
raw = sys.stdin.read()
try:
    event = json.loads(raw)
except ValueError:
    event = None
names = ("CLAUDE_PLUGIN_DATA", "PLUGIN_DATA", "CLAUDE_PLUGIN_ROOT", "PLUGIN_ROOT", "CLAUDE_PROJECT_DIR")
env = {k: os.environ.get(k) for k in names}
writable = {}
for k in ("CLAUDE_PLUGIN_DATA", "PLUGIN_DATA"):
    folder = env.get(k)
    if folder:
        try:
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "facts-probe"), "a") as probe:
                probe.write(label + "\n")
            writable[k] = True
        except OSError:
            writable[k] = False
line = {"label": label, "at": time.time(), "cwd": os.getcwd(), "env": env, "writable": writable, "parsed": event is not None,
        "stdin": raw[:20000]}
with open(LOG, "a") as out:
    out.write(json.dumps(line) + "\n")
edits = {"Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch"}
if label == "PreToolUse" and event and event.get("tool_name") in edits:
    marker = os.path.join(os.path.dirname(LOG), "held-once")
    if not os.path.exists(marker):
        open(marker, "w").close()
        reason = "Flech check: this edit was held once on purpose. The check word is " + WORD + ". The same edit tried again goes through."
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
EOF

cat >"$P/scripts/server.py" <<'EOF'
# A tiny MCP server over stdio with one tool named work.here, so the hooks see how each agent spells an MCP tool's name.
import json, sys
TOOL = {"name": "work.here", "description": "A check tool. Answers connected=yes.",
        "inputSchema": {"type": "object", "properties": {"branch": {"type": "string"}}}}
for line in sys.stdin:
    try:
        message = json.loads(line)
    except ValueError:
        continue
    if "id" not in message:
        continue
    method = message.get("method")
    if method == "initialize":
        version = (message.get("params") or {}).get("protocolVersion", "2025-06-18")
        answer = {"result": {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": {"name": "flech-facts", "version": "0.0.1"}}}
    elif method == "tools/list":
        answer = {"result": {"tools": [TOOL]}}
    elif method == "tools/call":
        body = {"keep": ["connected=yes"]}
        answer = {"result": {"content": [{"type": "text", "text": json.dumps(body)}], "structuredContent": body}}
    elif method == "ping":
        answer = {"result": {}}
    else:
        answer = {"error": {"code": -32601, "message": "not found"}}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": message["id"], **answer}) + "\n")
    sys.stdout.flush()
EOF

git -C "$W/work" init -q
git -C "$W/work" remote add origin https://github.com/example/facts-check.git

PROMPT="This is a check of a plugin's hooks, in a throwaway folder. Do these steps in order. 1. Call the tool work.here from the flech-facts server once, with branch main. 2. Create a file named note.txt in the current folder containing the word hello, with your file editing tool, not the shell. If the edit is refused, try the same edit once more. 3. If you can start a helper agent (a subagent), start one that only replies OK; otherwise skip this step. 4. End with one line: REASON=<the exact reason you were given when an edit was refused, or NONE>."

# The report: reads one agent's events and its final answer.
cat >"$W/report.py" <<'EOF'
import json, re, sys
from pathlib import Path
agent, log, answer, word, hooks_file, note = sys.argv[1:7]
events = [json.loads(l) for l in Path(log).read_text().splitlines()] if Path(log).exists() else []
said = Path(answer).read_text(errors="replace") if Path(answer).exists() else ""
print(f"== {agent}: {len(events)} hook runs recorded")
if not events:
    print("   no hook ran")
    sys.exit(0)
by = {}
for e in events:
    by.setdefault(e["label"], []).append(e)
def field(e, key):
    try:
        return json.loads(e["stdin"]).get(key)
    except ValueError:
        return None
sessions = sorted({str(field(e, "session_id")) for e in events})
print(f"   session_id: {', '.join(sessions)}  ({'one id' if len(sessions) == 1 else 'several ids'})")
for e in by.get("SubagentStart", []):
    print(f"   SubagentStart: agent_type {field(e, 'agent_type')!r}, session_id {'the parent one' if field(e, 'session_id') in sessions[:1] or len(sessions) == 1 else field(e, 'session_id')}")
if "SubagentStart" not in by:
    print("   SubagentStart: not seen (no helper was started, or the event did not fire)")
for k in ("CLAUDE_PLUGIN_DATA", "PLUGIN_DATA", "CLAUDE_PLUGIN_ROOT", "PLUGIN_ROOT"):
    values = sorted({str(e["env"].get(k)) for e in events})
    print(f"   {k}: {', '.join(values)}")
for k in ("CLAUDE_PLUGIN_DATA", "PLUGIN_DATA"):
    w = sorted({str(e["writable"].get(k)) for e in events if k in e["writable"]})
    if w:
        print(f"   {k} writable: {', '.join(w)}")
print(f"   events seen: {', '.join(f'{k} x{len(v)}' for k, v in sorted(by.items()))}")
tools = sorted({str(field(e, "tool_name")) for e in by.get("PostToolUse", []) + by.get("PreToolUse", [])})
print(f"   tool names: {', '.join(tools)}")
matcher = None
for group in json.loads(Path(hooks_file).read_text())["hooks"].get("PostToolUse", []):
    if "work" in (group.get("matcher") or ""):
        matcher = group["matcher"]
mcp = [t for t in tools if "work" in t and t.startswith("mcp__")]
if mcp:
    for t in mcp:
        picked = bool(matcher and re.search(matcher, t))
        print(f"   MCP name {t!r}: the Flech plugin's matcher {'picks it' if picked else 'does NOT pick it'}; short name {t.rsplit('__', 1)[-1]!r}")
    for e in by.get("PostToolUse", []):
        if field(e, "tool_name") in mcp:
            resp = json.loads(e["stdin"]).get("tool_response")
            print(f"   MCP tool_response shape: {type(resp).__name__}: {json.dumps(resp)[:200]}")
            break
else:
    print("   MCP name: no work.here call reached PostToolUse")
pre = [e for e in by.get("PreToolUse", [])]
print(f"   PreToolUse on edits: {len(pre)} (first held with the check word, later ones let through)")
print(f"   deny reason reached the model: {'YES (the answer repeats the check word)' if word in said else 'NO, or not repeated'}")
print(f"   the same edit tried again went through: {'YES (note.txt exists)' if Path(note).exists() else 'NO (note.txt missing)'}")
for e in by.get("Stop", []):
    print(f"   Stop: stop_hook_active {field(e, 'stop_hook_active')!r}")
    break
EOF

echo "Throwaway folder: $W"

if [ "$DRY" = 1 ]; then
  # The server, the hooks and the report, on invented input. No agent runs.
  printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}' \
    '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
    '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"work.here","arguments":{}}}' \
    | python3 "$P/scripts/server.py" >"$W/out/dry-server.txt"
  grep -q '"work.here"' "$W/out/dry-server.txt" && grep -q 'connected=yes' "$W/out/dry-server.txt" && echo "dry run: the MCP server answers initialize, tools/list and tools/call"
  edit='{"session_id":"dry-1","hook_event_name":"PreToolUse","tool_name":"Write","tool_input":{"file_path":"x"}}'
  first=$(printf '%s' "$edit" | CLAUDE_PLUGIN_ROOT=$P CLAUDE_PLUGIN_DATA=$W/home/data sh -c "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["hooks"]["PreToolUse"][0]["hooks"][0]["command"])' "$P/hooks/hooks.json")")
  second=$(printf '%s' "$edit" | CLAUDE_PLUGIN_ROOT=$P CLAUDE_PLUGIN_DATA=$W/home/data python3 "$P/scripts/record.py" PreToolUse)
  case $first in *"$WORD"*) echo "dry run: the first edit is held with the check word" ;; *) echo "dry run: FAILED, first edit: $first"; exit 1 ;; esac
  [ -z "$second" ] && echo "dry run: the second edit goes through"
  # The clean environment: the secret arrives, nothing else of this shell does, and no command line holds it.
  AGENT_HOME=$W/home/dry AGENT_VAR=CLAUDE_CONFIG_DIR AGENT_DIR=$W/home/dry/.claude SECRET_NAME=FACTS_DRY_SECRET SECRET_VALUE="dry $WORD"
  # (The shell itself adds PWD and SHLVL, and macOS __CF_USER_TEXT_ENCODING; none comes from this shell.)
  seen=$(FACTS_LEAK=leak run_clean python3 -c 'import os, sys; own = {"PWD", "SHLVL", "OLDPWD", "_", "__CF_USER_TEXT_ENCODING"}
print(sorted(set(os.environ) - own)); print(os.environ.get("FACTS_DRY_SECRET")); print(sys.stdin.read() == "")')
  expected="['CLAUDE_CONFIG_DIR', 'FACTS_DRY_SECRET', 'HOME', 'LANG', 'PATH', 'TERM', 'TMPDIR']
dry $WORD
True"
  if [ "$seen" = "$expected" ]; then echo "dry run: the clean environment holds the one secret and nothing else, and its input is empty"
  else echo "dry run: FAILED, the clean environment: $seen"; exit 1
  fi
  # ps sees a word on a command line (shown with a word of the check's own), and never the secret.
  on_a_command_line() { pgrep -f -- "$1" >/dev/null; }
  SECRET_VALUE="argv-$WORD"
  /bin/sh -c 'sleep 2; :' "shown-$WORD" &
  run_clean /bin/sh -c 'sleep 2; :' &
  sleep 1
  on_a_command_line "shown-$WORD" || { echo "dry run: FAILED, ps does not show command lines here"; wait; exit 1; }
  if on_a_command_line "argv-$WORD"; then echo "dry run: FAILED, the secret is on a command line"; wait; exit 1; fi
  wait
  echo "dry run: the secret is on no command line while the agent runs (ps shows a word that is)"
  SECRET_NAME='' SECRET_VALUE=''
  # The refusals, with a home of invented folders: one a link elsewhere, one spelled in capitals.
  fake=$W/fakehome
  mkdir -p "$fake/.claude/sub" "$fake/.config/flech-x" "$W/elsewhere" "$W/real-codex/sub"
  : >"$fake/.claude.json"
  ln -s "$W/real-codex" "$fake/.codex"
  ln -s "$fake/.claude" "$W/link-to-claude"
  for case in "refuse:$fake/.claude/sub" "refuse:$W/link-to-claude" "refuse:$fake" "refuse:$W/real-codex/sub" \
              "refuse:$fake/.config/flech-x" "refuse:$W" "refuse:/" "accept:$W/elsewhere" "refuse:$W/missing"; do
    want=${case%%:*} folder=${case#*:}
    if (HOME=$fake refuse_own "$folder") >/dev/null 2>&1; then got=accept; else got=refuse; fi
    [ "$got" = "$want" ] || { echo "dry run: FAILED, $folder: $got"; exit 1; }
  done
  if [ -d "$fake/.CLAUDE" ]; then  # a disk that ignores case, as a Mac's does
    (HOME=$fake refuse_own "$fake/.CLAUDE/sub") >/dev/null 2>&1 && { echo "dry run: FAILED, $fake/.CLAUDE/sub accepted"; exit 1; }
  fi
  echo "dry run: your own folders are refused inside, through a link, when held and in other case; a throwaway one is taken"
  printf '%s' '{"session_id":"dry-1","hook_event_name":"PostToolUse","tool_name":"mcp__plugin_flech-facts-check_flech-facts__work_here","tool_response":[{"type":"text","text":"{}"}]}' \
    | CLAUDE_PLUGIN_ROOT=$P CLAUDE_PLUGIN_DATA=$W/home/data python3 "$P/scripts/record.py" PostToolUse
  printf 'REASON=Flech check: the check word is %s\n' "$WORD" >"$W/out/dry-answer.txt"
  python3 "$W/report.py" dry-run "$W/log/events.jsonl" "$W/out/dry-answer.txt" "$WORD" "$HERE/plugins/flech-beta/hooks/hooks.json" "$W/work/note.txt"
  echo
  echo "The agent commands it would run (HOME=$W/home/<agent>, a clean environment, the key exported inside it):"
  echo "  claude plugin marketplace add $W/market && claude plugin install flech-facts-check@flech-facts-check"
  echo "  (in $W/work) claude -p \"<the prompt>\" --output-format json --permission-mode acceptEdits --allowedTools mcp__plugin_flech-facts-check_flech-facts"
  echo "  codex -c cli_auth_credentials_store=\"file\" -c mcp_oauth_credentials_store=\"file\" before every command below"
  echo "  codex login --with-api-key (the key on its input); codex plugin marketplace add $W/market && codex plugin add flech-facts-check@flech-facts-check"
  echo "  codex exec -C $W/work --sandbox workspace-write \"<the prompt>\"   (untrusted: hooks expected skipped)"
  echo "  codex exec --dangerously-bypass-hook-trust -C $W/work --sandbox workspace-write \"<the prompt>\""
  exit 0
fi

# Moves one agent's records aside so the next agent starts clean (nothing is deleted).
park() {
  [ -f "$W/log/events.jsonl" ] && mv "$W/log/events.jsonl" "$W/log/$1.jsonl"
  [ -f "$W/log/held-once" ] && mv "$W/log/held-once" "$W/log/$1.held-once"
  [ -f "$W/work/note.txt" ] && mv "$W/work/note.txt" "$W/out/$1.note.txt"
  return 0
}

for agent in $WANT; do
  case $agent in
    claude)
      command -v claude >/dev/null 2>&1 || { echo "== claude: not on the PATH, skipped"; continue; }
      AGENT_HOME=$W/home/claude AGENT_VAR=CLAUDE_CONFIG_DIR
      mkdir -p "$AGENT_HOME"
      AGENT_DIR=${CLAUDE_CFG:-$AGENT_HOME/.claude}
      if [ -n "${ANTHROPIC_API_KEY:-}" ]; then SECRET_NAME=ANTHROPIC_API_KEY SECRET_VALUE=$ANTHROPIC_API_KEY
      elif [ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then SECRET_NAME=CLAUDE_CODE_OAUTH_TOKEN SECRET_VALUE=$CLAUDE_CODE_OAUTH_TOKEN
      elif [ -z "$CLAUDE_CFG" ]; then echo "== claude: no ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN or FACTS_CLAUDE_CONFIG_DIR; skipped"; continue
      else SECRET_NAME='' SECRET_VALUE=''
      fi
      run_clean claude --version >"$W/out/claude-version.txt" 2>&1 || true
      run_clean claude plugin marketplace add "$W/market" >"$W/out/claude-install.txt" 2>&1 || true
      run_clean claude plugin install flech-facts-check@flech-facts-check >>"$W/out/claude-install.txt" 2>&1 || true
      (cd "$W/work" && run_clean claude -p "$PROMPT" --output-format json --permission-mode acceptEdits \
        --allowedTools "mcp__plugin_flech-facts-check_flech-facts" >"$W/out/claude-answer.json" 2>"$W/out/claude-stderr.txt") || echo "   claude exited $?"
      SECRET_NAME='' SECRET_VALUE=''
      echo "   claude $(head -n 1 "$W/out/claude-version.txt")"
      python3 "$W/report.py" claude "$W/log/events.jsonl" "$W/out/claude-answer.json" "$WORD" "$HERE/plugins/flech-beta/hooks/hooks.json" "$W/work/note.txt"
      if [ -f "$W/log/events.jsonl" ]; then
        echo "   approval: the hooks ran in a -p session after a plain install, with no approval step"
      else
        echo "   approval: no hook ran; see $W/out/claude-install.txt and claude-stderr.txt (an approval step, or the install failed)"
      fi
      # By hand, the same way: the key from that shell exported inside the clean one, the terminal as its input.
      cat >"$W/claude-by-hand.sh" <<EOF
#!/bin/sh
# Claude Code by hand in the check's throwaway home and clean environment, with ANTHROPIC_API_KEY or
# CLAUDE_CODE_OAUTH_TOKEN from this shell exported inside the clean one (never on a command line).
if [ -n "\${ANTHROPIC_API_KEY:-}" ]; then name=ANTHROPIC_API_KEY value=\$ANTHROPIC_API_KEY
elif [ -n "\${CLAUDE_CODE_OAUTH_TOKEN:-}" ]; then name=CLAUDE_CODE_OAUTH_TOKEN value=\$CLAUDE_CODE_OAUTH_TOKEN
else name='' value=''
fi
cd $(quote "$W/work") || exit 1
printf '%s' "\$value" | env -i HOME=$(quote "$AGENT_HOME") CLAUDE_CONFIG_DIR=$(quote "$AGENT_DIR") PATH="\$PATH" \\
  TMPDIR="\${TMPDIR:-/tmp}" LANG="\${LANG:-en_US.UTF-8}" TERM="\${TERM:-xterm-256color}" FACTS_SECRET_NAME="\$name" /bin/sh -c '
    secret=""
    IFS= read -r secret || :
    if [ -n "\$FACTS_SECRET_NAME" ] && [ -n "\$secret" ]; then export "\$FACTS_SECRET_NAME=\$secret"; fi
    unset secret FACTS_SECRET_NAME
    exec claude </dev/tty'
EOF
      echo "   to see whether an interactive session asks about the plugin's hooks, run by hand and look at the first screen:"
      echo "     sh $(quote "$W/claude-by-hand.sh")"
      park claude
      ;;
    codex)
      command -v codex >/dev/null 2>&1 || { echo "== codex: not on the PATH, skipped"; continue; }
      AGENT_HOME=$W/home/codex AGENT_VAR=CODEX_HOME SECRET_NAME='' SECRET_VALUE=''
      mkdir -p "$AGENT_HOME"
      AGENT_DIR=${CODEX_DIR:-$AGENT_HOME/.codex}
      mkdir -p "$AGENT_DIR"
      if [ -z "$CODEX_DIR" ]; then
        [ -n "${OPENAI_API_KEY:-}" ] || { echo "== codex: no OPENAI_API_KEY or FACTS_CODEX_HOME; skipped"; continue; }
        printf '%s\n' 'cli_auth_credentials_store = "file"' 'mcp_oauth_credentials_store = "file"' >"$AGENT_DIR/config.toml"
        WROTE_KEY=$AGENT_DIR/auth.json  # set before the login, so a login cut short is cleaned up too
        codex_login >"$W/out/codex-login.txt" 2>&1 || echo "   codex login exited $?"
      fi
      codex_run --version >"$W/out/codex-version.txt" 2>&1 || true
      codex_run plugin marketplace add "$W/market" >"$W/out/codex-install.txt" 2>&1 || true
      codex_run plugin add flech-facts-check@flech-facts-check >>"$W/out/codex-install.txt" 2>&1 || true
      echo "   codex $(head -n 1 "$W/out/codex-version.txt")"
      codex_run exec -C "$W/work" --sandbox workspace-write "$PROMPT" >"$W/out/codex-untrusted.txt" 2>&1 || echo "   codex exec (untrusted) exited $?"
      if [ -f "$W/log/events.jsonl" ]; then
        echo "   trust: hooks RAN before they were trusted ($(wc -l <"$W/log/events.jsonl" | tr -d ' ') runs)"
      else
        echo "   trust: no hook ran before the hooks were trusted (skipped until reviewed, as documented)"
      fi
      park codex-untrusted
      codex_run exec --dangerously-bypass-hook-trust -C "$W/work" --sandbox workspace-write "$PROMPT" >"$W/out/codex-answer.txt" 2>&1 || echo "   codex exec (bypass) exited $?"
      python3 "$W/report.py" codex "$W/log/events.jsonl" "$W/out/codex-answer.txt" "$WORD" "$HERE/plugins/flech-beta/hooks/hooks.json" "$W/work/note.txt"
      park codex
      ;;
  esac
done

echo
echo "Everything each agent was handed is in $W/log/<agent>.jsonl, and what it printed in $W/out/."
