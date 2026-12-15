#!/bin/sh
# Flech (beta): PreToolUse on a file edit (Edit, Write, MultiEdit, NotebookEdit; apply_patch on Codex).
# When no Unit is in work in this session for the checkout being edited, the first edit is held once, with a reason; the same
# edit tried again goes through, and the nudge does not come back in this session.
# It fails open: no data folder, no session id, a state file that is missing or cannot be read, a folder that is not a git
# checkout, or any error means no nudge. Nothing is sent anywhere.

trap 'exit 0' EXIT
. "${0%/*}/flech-state.sh" 2>/dev/null || exit 0

REASON="Flech: no Unit is in work in this session for this repository, so this one edit was held. work.here says which workspace the repository belongs to and where a change to what the product does for its users belongs. A change no user would notice (a refactor, a typo, a test, a build fix) needs nothing from Flech: the same edit tried again goes through, and this note does not come back in this session."

main() {
  fh_read_input
  fh_fields "session_id cwd tool_name tool_input.file_path tool_input.notebook_path tool_input.command tool_target_is_remote"
  fh_state_open || return 0
  [ "$F_tool_target_is_remote" = true ] && return 0
  fh_repo_of "$(fh_edit_path)" || return 0
  fh_state_load || return 0
  [ "$S_nudged" = 1 ] && return 0
  fh_not_in_flech && return 0
  fh_unit_here && return 0
  # Recorded, and read back, before it is said: a nudge that could not be recorded (a read-only folder, a full disk whose
  # dropped write the shell's printf did not report) is not given, so it can never come twice.
  fh_state_add nudged=1 || return 0
  fh_state_load && [ "$S_nudged" = 1 ] || return 0
  fh_say_deny "$REASON"
}

main
exit 0
