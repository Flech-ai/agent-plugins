#!/bin/sh
# Flech (beta): SubagentStart. Gives a helper agent the facts the session has: what session-start.sh says about Flech and this
# checkout, and, from the session's state file, whether a Unit is in work and which task. Ids only, never a specification's
# words. It cannot hold anything up; outside a git checkout it says nothing. Nothing is sent anywhere.

trap 'exit 0' EXIT
. "${0%/*}/flech-state.sh" 2>/dev/null || exit 0

main() {
  fh_read_input
  fh_fields "session_id cwd agent_type"
  facts=$(fh_session_facts 2>/dev/null)
  [ -n "$facts" ] || return 0
  fh_repo_of "$F_cwd" || FH_REMOTE=

  if fh_state_open && fh_state_load; then
    if [ -n "$FH_REMOTE" ] && [ "$S_connected_remote" = "$FH_REMOTE" ]; then
      case $S_workspace in
        unresolved) facts="$facts The last lookup had no unique workspace match." ;;
        '') ;;
        *) facts="$facts The last repository match was workspace $S_workspace. This is a hint pending verification against the assignment." ;;
      esac
    fi
    if fh_unit_here; then
      facts="$facts The local session suggests Unit $S_unit is in work${S_task:+, and its task $S_task is marked $(fh_task_state_name "$S_task_state")}."
    else
      facts="$facts The local session has no matching Unit hint."
    fi
  fi
  fh_say_context SubagentStart "$facts"
}

main
exit 0
