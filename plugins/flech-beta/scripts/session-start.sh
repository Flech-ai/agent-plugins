#!/bin/sh
# Flech (beta): what the agent is told when a session starts in a git checkout.
# Local only: no network, no sign-in. It looks at the working folder, and starts this session's state file in the plugin's
# data folder (its first line, v=1; see flech-state.sh), which the other hooks read: the edit nudge comes only in a session
# whose file was started. A session that is resumed keeps its file.
# On Claude Code the file also gets one checksum of the private notes, once, which stop-report.sh compares with: a resumed
# or summarised session keeps its first one, and a file from before this check gets one now.
# It removes this plugin's own state files untouched for more than 30 days: only *.state files directly in the data folder's
# sessions/ (no folder below it, no link, never this session's file, nothing when sessions/ is itself a link).
# It never fails the session: any error prints nothing, and the exit status is always 0.
# Codex asks the person to trust the plugin's hooks again whenever the plugin changes; keep this file and hooks.json stable.

trap 'exit 0' EXIT
. "${0%/*}/flech-state.sh" 2>/dev/null || exit 0

out=$(fh_session_facts 2>/dev/null)
[ -n "$out" ] && printf '%s\n' "$out"

# Old state files: `sessions/.` with `! -name . -prune` keeps find out of any folder below it; -type f leaves links alone.
clean_old_states() {
  _dir=$FH_DIR/sessions
  [ -d "$_dir" ] && [ ! -L "$_dir" ] || return 0
  find "$_dir/." ! -name . -prune -type f -name '*.state' ! -name "${FH_FILE##*/}" -mtime +30 -exec rm -f {} + 2>/dev/null
  return 0
}

start_state() {
  fh_read_input
  fh_fields "session_id cwd transcript_path"
  fh_state_open || return 0
  clean_old_states
  if [ ! -f "$FH_FILE" ]; then
    # shellcheck disable=SC2119 # with no lines, fh_state_add writes the first line (v=1) only
    fh_state_add || return 0
  fi
  fh_state_load && [ -z "$S_notes" ] && fh_notes_sum && fh_state_add "notes=$FH_NOTES"
}
start_state >/dev/null 2>&1
exit 0
