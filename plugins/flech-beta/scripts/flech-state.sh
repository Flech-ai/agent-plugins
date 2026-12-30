# shellcheck shell=sh disable=SC2034,SC2016
# (SC2034: the F_, S_ and FH_ names are read by the scripts that source this file. SC2016: the awk programs are single-quoted on purpose.)
# Flech (beta): what the hooks share. Each hook script reads this file with `.`; it is never run on its own.
#
# The state file. One per session, in the plugin's data folder (CLAUDE_PLUGIN_DATA on Claude Code; on Codex, PLUGIN_DATA),
# at sessions/<session id>.state, readable by its owner only (umask 077). Lines of key=value, only ever appended; the last
# valid line for a key wins, so hooks that run at the same moment (parallel tool calls) never overwrite each other. The first
# line is v=1; a line that is cut, garbled or of an unknown key is skipped, never the file. It holds ids and flags only:
# never a specification's words, never a token, never a file's contents.
#   v=1                    the file's shape (first line only)
#   connected=yes|no       what work.here said last, with connected_remote=<address> of the checkout it was called from
#   workspace=<id>|unresolved  repository match only, never proof of a selected workspace or identity
#   unit=<id>              the Unit in work in this session, with unit_remote=<address> of the checkout it was recorded in
#   attempt=<id>           the attempt unit.work.begin opened
#   task=<id>              the last task unit.task.update changed, with task_state=todo|doing|done|blocked|dropped
#   reported=1             unit.work.report answered with a report; each report also writes changed=0 and stop_asked=0
#   changed=1|0            a file in a git checkout was edited, or a git commit ran, since the last report (0: none since)
#   nudged=1               the edit nudge was given
#   stop_asked=1|0         the end-of-turn note was given for the changes since the last report (0: a report came after it)
#   notes=<n>-<n>          checksums of which note folders, and of what they held at the last look (no name, no word)
#   decided=<n>            Decisions one call recorded in Flech; asked=<n> and answered=<n> likewise for questions asked and
#                          answers proposed. One line per call, added up (never a total rewritten: parallel hooks would lose one)
#   shown=1                the person was told what was recorded: the adding up starts again after this line
#
# Only POSIX sh, awk, sed, tr, cut, grep, git, mkdir, cksum, wc and tail (and find and rm in session-start.sh, for state files
# over 30 days old).
# No jq, python or node.

umask 077
FH_SERVER='flech-beta'
FH_PLUGIN='flech-beta'
LC_ALL=C
GIT_TERMINAL_PROMPT=0
GIT_OPTIONAL_LOCKS=0
export LC_ALL GIT_TERMINAL_PROMPT GIT_OPTIONAL_LOCKS

# The hook's JSON input, read once.
fh_read_input() {
  FH_IN=$(cat 2>/dev/null) || FH_IN=
}

# A streaming JSON reader in awk. Records are split at every double quote, so a string is one record (or several when it holds
# escaped quotes) and the text between strings is short; nothing is copied character by character, and a large tool answer
# (a whole file in Write's input, a long command output) costs one pass. It reads one JSON object: anything before its first
# { stops it, and it stops when that object closes. It prints path=value for each wanted path, first occurrence only: a
# string decoded (newlines as \037, other control characters as spaces), an object or an array as \001{ or \001[ (a string
# never holds \001), any other value as written. A path is keys joined by dots, with [n] for an array's nth element:
# tool_response.content[0].text. A dot or [ inside a key is read as \001, so no key can pose as a path.
# With -v stream=<path> it writes that one string's decoded text instead, as it is and with no line added, and stops: a
# second reader then reads the JSON a tool's answer carries as text.
# With -v decisions=engineering|product it prints decided=<n> instead: how many changes of a specification batch
# (tool_input.request.changes) carry a Decision, each at its exact place, so text that only spells one never counts.
FH_AWK_JSON='
function curpath(   k, p) {
  p = ""
  for (k = 1; k <= d; k++) p = (typ[k] == "a") ? p "[" key[k] "]" : ((k == 1) ? key[k] : p "." key[k])
  return p
}
function uchr(h,   v, k, x) {
  v = 0
  for (k = 1; k <= 4; k++) { x = index("0123456789abcdef", tolower(substr(h, k, 1))); if (x == 0) return "?"; v = v * 16 + x - 1 }
  return (v >= 32 && v < 127) ? sprintf("%c", v) : "?"
}
function decode(s,   out, p, ch) {
  out = ""
  while ((p = index(s, "\\")) > 0) {
    out = out substr(s, 1, p - 1)
    ch = substr(s, p + 1, 1)
    if (ch == "n") out = out "\n"
    else if (ch == "t") out = out "\t"
    else if (ch == "r") out = out "\r"
    else if (ch == "b" || ch == "f") out = out " "
    else if (ch == "u") { out = out uchr(substr(s, p + 2, 4)); s = substr(s, p + 6); continue }
    else out = out ch
    s = substr(s, p + 2)
  }
  return out s
}
# A value of a specification batch: counted once for its block, or for its change when it is an update.
function decisionat(p, v,   k) {
  if (p !~ /^tool_input\.request\.changes\[[0-9]+\]\./) return
  k = p
  if (p ~ /\]\.block\.kind$/ || p ~ /\]\.section\.blocks\[[0-9]+\]\.kind$/) {
    if (v != "Decision") return
    sub(/\.kind$/, "", k)
  } else if (p ~ /\]\.fields\.decision$/) {
    if (v != "\001{") return
    sub(/\.decision$/, "", k)
  } else if (decisions == "product" && p ~ /\]\.fields\.(decisionType|options|consequences)$/) {
    if (v !~ /^"/) return
    sub(/\.[A-Za-z]+$/, "", k)
  } else return
  if (!(k in hit)) { hit[k] = 1; hits++ }
}
function found(p) {
  done[p] = 1
  if (--left <= 0) exit 0
}
function emit(p, v) {
  gsub(/\r/, "", v); gsub(/\t/, " ", v)
  gsub(/[\001-\010\013\014\016-\036]/, " ", v)
  gsub(/\n/, "\037", v)
  print p "=" v
  found(p)
}
function invalue() {
  return d >= 1 && (typ[d] == "a" || ex[d] == "v")
}
function flushlit(lit,   p) {
  if (lit == "" || !invalue() || stream != "") return
  p = curpath()
  if ((p in wanted) && !(p in done)) emit(p, lit)
}
function opens(ch,   p) {
  if (invalue() && decisions != "") decisionat(curpath(), "\001" ch)
  if (invalue() && stream == "") {
    p = curpath()
    if ((p in wanted) && !(p in done)) { print p "=\001" ch; found(p) }
  }
  if (++d > 200) exit 0
  typ[d] = (ch == "{") ? "o" : "a"; ex[d] = (ch == "{") ? "k" : "v"; key[d] = (ch == "{") ? "" : 0
}
function outside(seg,   n, k, ch, lit) {
  n = split(seg, cs, "")
  lit = ""
  for (k = 1; k <= n; k++) {
    ch = cs[k]
    if (ch == " " || ch == "\t" || ch == "\n" || ch == "\r") { flushlit(lit); lit = ""; continue }
    if (d == 0) {
      if (ch != "{" || begun) exit 0
      begun = 1; opens(ch); continue
    }
    if (ch == "{" || ch == "[") {
      flushlit(lit); lit = ""
      opens(ch)
    } else if (ch == "}" || ch == "]") {
      flushlit(lit); lit = ""
      if (--d == 0) exit 0
    } else if (ch == ":") {
      ex[d] = "v"
    } else if (ch == ",") {
      flushlit(lit); lit = ""
      if (typ[d] == "o") ex[d] = "k"; else key[d]++
    } else {
      lit = lit ch
    }
  }
  flushlit(lit)
}
function startstr(   p) {
  sbuf = ""; slen = 0; acc = 0; skey = 0; streaming = 0
  if (d < 1) exit 0
  if (typ[d] == "o" && ex[d] == "k") { skey = 1; acc = 1; cap = 512; return }
  p = curpath()
  if (decisions != "") { if (p ~ /\.(kind|decisionType|options|consequences)$/) { acc = 1; cap = 64; spath = p }; return }
  if (stream != "") { if (p == stream) streaming = 1; return }
  if ((p in wanted) && !(p in done)) { acc = 1; cap = 16384; spath = p }
}
BEGIN {
  RS = "\""
  n = split(want, w, " ")
  left = 0
  for (k = 1; k <= n; k++) if (w[k] != "" && !(w[k] in wanted)) { wanted[w[k]] = 1; left++ }
  hits = 0
  if (left == 0 && stream == "" && decisions == "") exit 0
  d = 0; instr = 0; begun = 0
}
{
  if (!instr) { outside($0); instr = 1; startstr(); next }
  seg = $0; m = length(seg); b = 0
  while (b < m && substr(seg, m - b, 1) == "\\") b++
  if (streaming) {
    if (b % 2 == 1) { printf "%s\"", decode(substr(seg, 1, m - 1)); next }
    printf "%s", decode(seg)
    exit 0
  }
  if (acc && slen < cap) { sbuf = sbuf seg; slen += m }
  if (b % 2 == 1) { if (acc && slen < cap) { sbuf = sbuf "\""; slen++ }; next }
  if (skey) { k = decode(sbuf); gsub(/\./, "\001", k); gsub(/\[/, "\001", k); key[d] = k }
  else if (acc && decisions != "") decisionat(spath, (spath ~ /\.kind$/) ? decode(sbuf) : "\"" )
  else if (acc) emit(spath, decode(sbuf))
  acc = 0; skey = 0; sbuf = ""
  instr = 0
}
END { if (decisions != "") print "decided=" hits }
'
FH_OBJECT=$(printf '\001{')
FH_ARRAY=$(printf '\001[')

# fh_fields "path path ...": sets F_<path with dots as underscores> for each path the input holds; the others are emptied.
fh_fields() {
  F_session_id='' F_cwd='' F_hook_event_name='' F_tool_name='' F_stop_hook_active='' F_agent_id='' F_agent_type='' F_tool_target_is_remote=''
  F_tool_input_file_path='' F_tool_input_notebook_path='' F_tool_input_command='' F_tool_input_unitId='' F_tool_input_taskId=''
  F_tool_input_attemptId='' F_transcript_path='' F_tool_input_request_operationId='' F_tool_input_request_blockId=''
  _fh_out=$( { printf '%s' "$FH_IN" | awk -v want="$1" "$FH_AWK_JSON"; } 2>/dev/null) || _fh_out=
  IFS='
'
  set -f
  for _fh_line in $_fh_out; do
    _fh_v=${_fh_line#*=}
    case ${_fh_line%%=*} in
      session_id) F_session_id=$_fh_v ;;
      cwd) F_cwd=$_fh_v ;;
      hook_event_name) F_hook_event_name=$_fh_v ;;
      tool_name) F_tool_name=$_fh_v ;;
      stop_hook_active) F_stop_hook_active=$_fh_v ;;
      agent_id) F_agent_id=$_fh_v ;;
      agent_type) F_agent_type=$_fh_v ;;
      transcript_path) F_transcript_path=$_fh_v ;;
      tool_input.request.operationId) F_tool_input_request_operationId=$_fh_v ;;
      tool_input.request.blockId) F_tool_input_request_blockId=$_fh_v ;;
      tool_target_is_remote) F_tool_target_is_remote=$_fh_v ;;
      tool_input.file_path) F_tool_input_file_path=$_fh_v ;;
      tool_input.notebook_path) F_tool_input_notebook_path=$_fh_v ;;
      tool_input.command) F_tool_input_command=$_fh_v ;;
      tool_input.unitId) F_tool_input_unitId=$_fh_v ;;
      tool_input.taskId) F_tool_input_taskId=$_fh_v ;;
      tool_input.attemptId) F_tool_input_attemptId=$_fh_v ;;
    esac
  done
  set +f
  unset IFS
}

# An id as Flech writes one (a GUID), or nothing.
fh_id() {
  case $1 in
    *[!0-9A-Fa-f-]* | '') return 1 ;;
  esac
  [ ${#1} -eq 36 ] || return 1
  printf '%s' "$1"
}

# An address with the user and any token taken off, as session-start.sh shows it; nothing when it cannot be cleaned.
fh_clean_remote() {
  printf '%s\n' "$1" | sed -e 's#^\([A-Za-z][A-Za-z0-9+.-]*://\)[^/]*@#\1#' -e 's#^[^/:]*@##' \
    | awk 'length($0) > 0 && length($0) <= 120 && $0 !~ /@/ && $0 !~ /^[\/.~]/ && $0 !~ /[^A-Za-z0-9_.:\/~+-]/ { print; exit }'
}

# fh_repo_of <folder or file>: FH_TOP (the checkout's top) and FH_REMOTE (its origin, cleaned; may be empty). Fails outside a checkout.
fh_repo_of() {
  FH_TOP='' FH_REMOTE=''
  command -v git >/dev/null 2>&1 || return 1
  _fh_dir=$1
  [ -n "$_fh_dir" ] || return 1
  _fh_steps=0
  while [ ! -d "$_fh_dir" ]; do
    case $_fh_dir in */*) _fh_dir=${_fh_dir%/*} ;; *) return 1 ;; esac
    [ -n "$_fh_dir" ] || _fh_dir=/
    _fh_steps=$((_fh_steps + 1))
    [ $_fh_steps -lt 64 ] || return 1
  done
  FH_TOP=$(git -C "$_fh_dir" rev-parse --show-toplevel 2>/dev/null) || { FH_TOP=; return 1; }
  [ -n "$FH_TOP" ] || return 1
  FH_REMOTE=$(fh_clean_remote "$(git -C "$FH_TOP" remote get-url origin 2>/dev/null)")
  return 0
}

# The file an edit touches: Claude Code's file_path or notebook_path, or the first file of a Codex patch, made absolute.
fh_edit_path() {
  _fh_p=$F_tool_input_file_path
  [ -n "$_fh_p" ] || _fh_p=$F_tool_input_notebook_path
  if [ -z "$_fh_p" ] && [ -n "$F_tool_input_command" ]; then
    _fh_p=$(printf '%s\n' "$F_tool_input_command" | tr '\037' '\n' \
      | sed -n -e 's/^\*\*\* Update File: \(.*\)$/\1/p' -e 's/^\*\*\* Add File: \(.*\)$/\1/p' -e 's/^\*\*\* Delete File: \(.*\)$/\1/p' \
      | head -n 1)
  fi
  [ -n "$_fh_p" ] || _fh_p=$F_cwd
  case $_fh_p in
    /*) ;;
    *) _fh_p=$F_cwd/$_fh_p ;;
  esac
  printf '%s' "$_fh_p"
}

# The client: Codex sets PLUGIN_ROOT, and sets CLAUDE_PLUGIN_ROOT to the same folder (developers.openai.com/codex/plugins/build,
# "Plugin hooks"); Claude Code sets only CLAUDE_PLUGIN_ROOT.
fh_is_codex() {
  [ -n "${PLUGIN_ROOT:-}" ] && [ "$PLUGIN_ROOT" = "${CLAUDE_PLUGIN_ROOT:-}" ]
}

# fh_state_open: FH_FILE names this session's state file. Fails when there is no data folder or no session id. Claude Code's
# folder is CLAUDE_PLUGIN_DATA; PLUGIN_DATA is read only when the client is Codex.
fh_state_open() {
  FH_FILE=''
  if fh_is_codex; then FH_DIR=${PLUGIN_DATA:-${CLAUDE_PLUGIN_DATA:-}}; else FH_DIR=${CLAUDE_PLUGIN_DATA:-}; fi
  [ -n "$FH_DIR" ] || return 1
  _fh_sid=$(printf '%s' "$F_session_id" | tr -c 'A-Za-z0-9_-' '_' | cut -c 1-128)
  [ -n "$_fh_sid" ] || return 1
  FH_FILE=$FH_DIR/sessions/$_fh_sid.state
  return 0
}

# fh_state_load: S_<key> for each key. Fails when the file is missing or unreadable, or its first line is not v=1. A later
# line whose value is not of its key's shape (a cut write, two writes run together) is skipped: the value before it stands.
fh_state_load() {
  S_v='' S_workspace='' S_connected='' S_connected_remote='' S_unit='' S_unit_remote='' S_attempt='' S_task='' S_task_state=''
  S_reported='' S_changed='' S_nudged='' S_stop_asked='' S_notes='' S_decided=0 S_asked=0 S_answered=0
  [ -n "$FH_FILE" ] && [ -f "$FH_FILE" ] && [ -r "$FH_FILE" ] || return 1
  _fh_s=$(awk '
    function id(v) { return length(v) == 36 && v ~ /^[0-9A-Fa-f-]+$/ }
    function addr(v) { return length(v) <= 120 && v ~ /^[A-Za-z0-9_.:\/~+-]*$/ }
    NR == 1 { if ($0 != "v=1") { bad = 1; exit 1 } next }
    {
      e = index($0, "="); if (e < 2) next
      k = substr($0, 1, e - 1); v = substr($0, e + 1)
      if (k == "connected") ok = (v == "yes" || v == "no")
      else if (k == "workspace") ok = (id(v) || v == "unresolved")
      else if (k == "connected_remote" || k == "unit_remote") ok = addr(v)
      else if (k == "unit" || k == "attempt" || k == "task") ok = id(v)
      else if (k == "task_state") ok = (v == "todo" || v == "doing" || v == "done" || v == "blocked" || v == "dropped")
      else if (k == "reported" || k == "nudged") ok = (v == "1")
      else if (k == "changed" || k == "stop_asked") ok = (v == "0" || v == "1")
      else if (k == "notes") ok = (length(v) <= 21 && v ~ /^[0-9]+-[0-9]+$/)
      else if (k == "shown") ok = (v == "1")
      else if (k == "decided" || k == "asked" || k == "answered") ok = (length(v) <= 3 && v ~ /^[0-9]+$/)
      else ok = 0
      if (!ok) next
      if (k == "shown") { sum["decided"] = 0; sum["asked"] = 0; sum["answered"] = 0; next }
      if (k == "decided" || k == "asked" || k == "answered") { sum[k] += v; next }
      # Session history can span accounts, workspaces and Units. Drop stale work hints
      # on a changed or ambiguous match, retaining the outstanding edit reminder.
      if (k == "workspace" && (v == "unresolved" || last[k] != v)) {
        delete last["unit"]; delete last["unit_remote"]
        delete last["attempt"]; delete last["task"]; delete last["task_state"]
      }
      if (k == "unit" && last[k] != v) {
        delete last["attempt"]; delete last["task"]; delete last["task_state"]
      }
      last[k] = v; if (!(k in seen)) { seen[k] = 1; order[++n] = k }
    }
    END {
      if (bad || NR == 0) exit 1
      print "v=1"
      for (i = 1; i <= n; i++) print order[i] "=" last[order[i]]
      for (k in sum) print k "=" sum[k]
    }' "$FH_FILE" 2>/dev/null) || return 1
  IFS='
'
  set -f
  for _fh_line in $_fh_s; do
    _fh_v=${_fh_line#*=}
    case ${_fh_line%%=*} in
      v) S_v=$_fh_v ;;
      workspace) S_workspace=$_fh_v ;;
      connected) S_connected=$_fh_v ;;
      connected_remote) S_connected_remote=$_fh_v ;;
      unit) S_unit=$_fh_v ;;
      unit_remote) S_unit_remote=$_fh_v ;;
      attempt) S_attempt=$_fh_v ;;
      task) S_task=$_fh_v ;;
      task_state) S_task_state=$_fh_v ;;
      reported) S_reported=$_fh_v ;;
      changed) S_changed=$_fh_v ;;
      nudged) S_nudged=$_fh_v ;;
      stop_asked) S_stop_asked=$_fh_v ;;
      notes) S_notes=$_fh_v ;;
      decided) S_decided=$_fh_v ;;
      asked) S_asked=$_fh_v ;;
      answered) S_answered=$_fh_v ;;
    esac
  done
  set +f
  unset IFS
  [ "$S_v" = 1 ]
}

# fh_state_add [key=value ...]: appends the lines. A file that is missing or empty (its first write was cut) gets v=1 first,
# in the same write. Each later line starts on a line of its own, so a line an earlier write left cut spoils only itself.
# Fails when nothing could be written (a read-only folder, a full disk).
fh_state_add() {
  [ -n "$FH_FILE" ] || return 1
  if [ ! -s "$FH_FILE" ]; then
    mkdir -p "${FH_FILE%/*}" 2>/dev/null || return 1
    { printf '%s\n' v=1 "$@" >>"$FH_FILE"; } 2>/dev/null
    return
  fi
  [ $# -gt 0 ] || return 0
  { printf '\n%s\n' "$@" >>"$FH_FILE"; } 2>/dev/null
}

# Claude Code's private notes of a project: the *.md files directly in two folders, counted once when they are one. memory/
# beside the transcript (the session's working folder), and memory/ under the main checkout's name, which its worktrees and
# subfolders share: <projects>/<root, with every other character than a letter or digit as a dash>, <projects> taken from the
# transcript path alone. Not seen: a name over 200 characters (Claude Code cuts it and adds a hash), autoMemoryDirectory,
# and CLAUDE_CODE_PROJECT_DIR_NAME.

# fh_notes_repo_folder <projects>: the shared folder for the checkout in F_cwd. Prints nothing where there is none to name
# (no checkout, a git directory not called .git); fails when it cannot be worked out.
fh_notes_repo_folder() {
  command -v git >/dev/null 2>&1 && [ -n "$F_cwd" ] || return 0
  _fh_common=$(git -C "$F_cwd" rev-parse --git-common-dir 2>/dev/null) || return 0
  case $_fh_common in .git | */.git) ;; *) return 0 ;; esac
  _fh_root=$(cd "$F_cwd" 2>/dev/null && cd "$_fh_common/.." 2>/dev/null && pwd -P) || return 1
  # A character of several bytes is one dash: its continuation bytes go first.
  _fh_name=$(printf '%s' "$_fh_root" | tr -d '\200-\277' | tr -c 'A-Za-z0-9' '-')
  [ ${#_fh_name} -le 200 ] || return 0
  printf '%s/%s/memory' "$1" "$_fh_name"
}

# fh_notes_of <folder>: the checksums of its notes. No folder reads as an empty one, so a first note is a change. Fails for a
# folder that is a link or cannot be read, a note that cannot be read, and more than 500 files or 16 MB (the hook has 5
# seconds). The names are sorted by the glob (LC_ALL=C).
fh_notes_of() (
  [ ! -L "$1" ] || exit 1
  [ -e "$1" ] || exit 0
  [ -d "$1" ] && [ -r "$1" ] && cd "$1" 2>/dev/null || exit 1
  # Counted before the loop: building a long list in sh costs more with every entry.
  set -- ./*.md
  [ $# -le 500 ] || exit 1
  _fh_n=$#
  for _fh_f in "$@"; do
    [ -f "$_fh_f" ] && [ ! -L "$_fh_f" ] && set -- "$@" "$_fh_f"
  done
  shift "$_fh_n"
  [ $# -gt 0 ] || exit 0
  _fh_size=$(wc -c "$@" 2>/dev/null | tail -n 1 | awk '{ print $1 }')
  [ "$_fh_size" -le 16777216 ] 2>/dev/null || exit 1
  cksum "$@" 2>/dev/null
)

# fh_notes_sum: FH_NOTES, <which folders>-<what they hold>, two checksums: no name and no word. Two values are compared only
# when they are of the same folders (a session that moved to another repository has others). Fails, so that nothing is asked,
# on Codex, with no transcript path, and whenever a folder cannot be told or read.
fh_notes_sum() {
  FH_NOTES=''
  fh_is_codex && return 1
  case $F_transcript_path in /*/*/*) ;; *) return 1 ;; esac
  _fh_project=${F_transcript_path%/*}
  _fh_own=$_fh_project/memory
  _fh_shared=$(fh_notes_repo_folder "${_fh_project%/*}") || return 1
  [ "$_fh_shared" != "$_fh_own" ] || _fh_shared=
  _fh_held=$(fh_notes_of "$_fh_own") || return 1
  if [ -n "$_fh_shared" ]; then
    _fh_more=$(fh_notes_of "$_fh_shared") || return 1
    _fh_held="$_fh_held
$_fh_more"
  fi
  _fh_which=$(printf '%s\n' "$_fh_own" ${_fh_shared:+"$_fh_shared"} | cksum)
  # Empty lines left out: a missing folder and an empty one read the same.
  _fh_what=$(printf '%s\n' "$_fh_held" | sed '/^$/d' | cksum)
  FH_NOTES=${_fh_which%% *}-${_fh_what%% *}
}

# Whether the Unit recorded in this session was recorded for the checkout at hand (an unknown origin on either side counts as the same).
fh_unit_here() {
  [ -n "$S_unit" ] || return 1
  [ -z "$S_unit_remote" ] || [ -z "$FH_REMOTE" ] || [ "$S_unit_remote" = "$FH_REMOTE" ]
}

# Whether work.here said that the checkout at hand is not in Flech.
fh_not_in_flech() {
  [ "$S_connected" = no ] && { [ -z "$S_connected_remote" ] || [ "$S_connected_remote" = "$FH_REMOTE" ]; }
}

# A task's state as Flech shows it.
fh_task_state_name() {
  case $1 in
    todo) printf 'To do' ;;
    doing) printf 'Doing' ;;
    done) printf 'Done' ;;
    blocked) printf 'Blocked' ;;
    dropped) printf 'Dropped' ;;
    *) printf 'open' ;;
  esac
}

# Text made safe for a JSON string: backslashes and quotes escaped, control characters taken out.
fh_json_text() {
  printf '%s' "$1" | tr -d '\000-\037' | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g'
}

fh_say_deny() {
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"%s"}}\n' "$(fh_json_text "$1")"
}

fh_say_context() {
  printf '{"hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' "$1" "$(fh_json_text "$2")"
}

fh_say_person() {
  printf '{"systemMessage":"%s"}\n' "$(fh_json_text "$1")"
}

fh_say_block() {
  printf '{"decision":"block","reason":"%s"}\n' "$(fh_json_text "$1")"
}

# The sentence session-start.sh gives: what Flech is, and this checkout's remotes. Nothing outside a checkout.
fh_session_facts() {
  command -v git >/dev/null 2>&1 || return 0
  [ "$(git rev-parse --is-inside-work-tree 2>/dev/null)" = "true" ] || return 0

  # Each fetch address with the user and any token taken off. One that still holds an @ afterwards is left out.
  _fh_shown=$(git remote -v 2>/dev/null | awk '$3 == "(fetch)" { print $2 }' | head -n 3 \
    | sed -e 's#^\([A-Za-z][A-Za-z0-9+.-]*://\)[^/]*@#\1#' -e 's#^[^/:]*@##' \
    | awk 'length($0) > 0 && length($0) <= 120 && $0 !~ /@/ && $0 !~ /^[\/.~]/ && $0 !~ /[^A-Za-z0-9_.:\/~+-]/ { printf "%s%s", sep, $0; sep = ", " }')

  if [ -n "$_fh_shown" ]; then
    _fh_where="This folder is a git checkout (remotes: $_fh_shown)."
  else
    _fh_where="This folder is a git checkout."
  fi

  printf '%s\n' "The person uses Flech as the source of truth for product work. $_fh_where The working-in-flech skill starts with work.here to verify identity, account and workspace. A supplied workspace needs validation. Without one, a unique matching checkout can identify it. Conflicts or uncertainty need the person's choice before work. Flech holds Intents, Units, discussions, designs, decisions, plans and results. The flech-domain-language skill explains confirmed terms in unit.work.context. Agents coordinate on the Unit board. The start skill shows current work. Decisions about the product are kept in Flech first, and private notes only point to them."
}
