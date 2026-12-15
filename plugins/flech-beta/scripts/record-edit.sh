#!/bin/sh
# Flech (beta): PostToolUse on a file edit. Records in the session's state file that a file in a git checkout changed since the
# last unit.work.report (changed=1; a report sets it back to 0), which is what the end-of-turn note looks at. It says nothing
# to the agent and sends nothing anywhere. An edit outside a git checkout is not counted.

trap 'exit 0' EXIT
. "${0%/*}/flech-state.sh" 2>/dev/null || exit 0

main() {
  fh_read_input
  fh_fields "session_id cwd tool_name tool_input.file_path tool_input.notebook_path tool_input.command tool_target_is_remote"
  fh_state_open || return 0
  if [ "$F_tool_target_is_remote" != true ]; then
    fh_repo_of "$(fh_edit_path)" || return 0
  fi
  fh_state_load && [ "$S_changed" = 1 ] && return 0
  fh_state_add changed=1
}

main
exit 0
