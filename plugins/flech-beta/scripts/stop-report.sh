#!/bin/sh
# Flech (beta): Stop, when the agent is about to end its turn. When files in a git checkout changed in this session (an edit, or a
# git commit) and no unit.work.report has gone to Flech since, it holds the end of the turn once, with a reason;
# stop_hook_active (the turn going on because of this hook) and the note's own record let every later end through. A report
# starts a new batch: a change after it may bring the note once more. A session that never reports is held once.
# It can never hold every turn: the note is given only after its record (stop_asked=1) was written and read back with the
# same test that decides "asked already" next time, so a read-only folder or a full disk means no note at all (a shell's
# printf may not report a write a full disk dropped; the read-back does not depend on it).
# No state file means no edit or commit hook recorded anything in this session: nothing is said. A file that is there but
# whose first line is not v=1 counts as nothing reported, and the note is given once (only in a git checkout); "once" is then
# a stop_asked=1 line found in the file as it is. A file that cannot be read at all gives no note: once could not be kept.
# Where work.here said the repository is not in Flech, it says nothing. Nothing is sent anywhere.

trap 'exit 0' EXIT
. "${0%/*}/flech-state.sh" 2>/dev/null || exit 0

ONCE="A change no user would notice (a refactor, a typo, a test, a build fix) needs no report. When Flech cannot be reached, no report can be sent, and a line at the end of this turn saying so takes its place. This note comes once for the changes since the last report, and again only after a report and a later change."

main() {
  fh_read_input
  fh_fields "session_id cwd stop_hook_active"
  [ "$F_stop_hook_active" = true ] && return 0
  fh_state_open || return 0
  [ -f "$FH_FILE" ] || return 0
  fh_repo_of "$F_cwd" || FH_REMOTE=

  if fh_state_load; then
    asked_again() { fh_state_load && [ "$S_stop_asked" = 1 ]; }
    [ "$S_stop_asked" = 1 ] && return 0
    [ "$S_changed" = 1 ] || return 0
    fh_not_in_flech && return 0
    if [ "$S_reported" = 1 ]; then
      what="files changed in this session after its last unit.work.report to Flech"
    else
      what="files changed and the local hook saw no unit.work.report for them. Saved reports can be checked with unit.work.reports before retrying"
    fi
    if fh_unit_here; then
      said="Flech: $what. Unit $S_unit${S_attempt:+ (attempt $S_attempt)} is in work in this session. A report records what was done and the checks that ran. $ONCE"
    else
      said="Flech: $what. The local hook has no Unit hint. work.here says where a change to what the product does for its users belongs, and a report records it there. $ONCE"
    fi
  else
    # There, but not of the known shape. grep answers 0 (asked already), 1 (not asked) or 2 (cannot be read): only 1 goes on.
    asked_again() { grep -q '^stop_asked=1' "$FH_FILE" 2>/dev/null; }
    grep -q '^stop_asked=1' "$FH_FILE" 2>/dev/null
    [ $? -eq 1 ] || return 0
    [ -n "$FH_TOP" ] || return 0
    said="Flech: this session's record could not be read, so whether files changed and whether a report went to Flech is not known. A change to what the product does for its users is recorded with unit.work.report against the Unit in work. $ONCE"
  fi

  # Recorded, and read back, before it is said: a note that could not be recorded is not given, so it never comes every turn.
  fh_state_add stop_asked=1 || return 0
  asked_again || return 0
  fh_say_block "$said"
}

main
exit 0
