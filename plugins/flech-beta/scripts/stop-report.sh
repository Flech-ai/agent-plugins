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
#
# Private notes (Claude Code): when their checksum is not the stored one, in a git checkout in Flech, and no decision, question
# or answer went to Flech since the person was last told of one, the end of the turn is held once. The new checksum is written
# and read back first, so these changes are never asked about twice. Notes changed while the turn goes on because of a hook
# (stop_hook_active) are stored and not asked about. Both reasons come in one block.
# When the turn is let through and something was recorded, the person (not the agent) is told how much, once.

trap 'exit 0' EXIT
. "${0%/*}/flech-state.sh" 2>/dev/null || exit 0

ONCE="A change no user would notice (a refactor, a typo, a test, a build fix) needs no report. When Flech cannot be reached, no report can be sent, and a line at the end of this turn saying so takes its place. This note comes once for the changes since the last report, and again only after a report and a later change."

NOTES="private notes changed in this session and no decision, question or answer went to Flech. Product decisions are kept in Flech first (a Decision in the Unit, or an answer on the Intent), and a private note only points to them. A note that holds no product decision needs one line at the end of this turn saying so. This comes once for these changes."

# What went to Flech since the person was last told.
recorded() {
  printf '%s' $((S_decided + S_asked + S_answered))
}

# Whether the notes are not as the stored checksum has them. A session with no checksum from its start is never asked.
notes_changed() {
  [ -n "$S_notes" ] && fh_notes_sum && [ "${FH_NOTES%-*}" = "${S_notes%-*}" ] && [ "$FH_NOTES" != "$S_notes" ]
}

# "2 decisions, waiting for you to confirm": count, word, what they wait for.
part() {
  _s=s
  [ "$1" -eq 1 ] && _s=
  printf '%s %s%s, %s' "$1" "$2" "$_s" "$3"
}

# Tells the person what was recorded. The count is reset, and read back, first: a line that could repeat every turn is not given.
show_recorded() {
  fh_state_load && [ "$(recorded)" -gt 0 ] || return 0
  _d=$S_decided _q=$S_asked _a=$S_answered
  fh_state_add shown=1 || return 0
  fh_state_load && [ "$(recorded)" -eq 0 ] || return 0
  set --
  [ "$_d" -gt 0 ] && set -- "$@" "$(part "$_d" decision 'waiting for you to confirm')"
  [ "$_q" -gt 0 ] && set -- "$@" "$(part "$_q" question 'waiting for your answer')"
  [ "$_a" -gt 0 ] && set -- "$@" "$(part "$_a" answer 'waiting for you to take it')"
  case $# in
    1) _line=$1 ;;
    2) _line="$1, and $2" ;;
    *) _line="$1, $2, and $3" ;;
  esac
  fh_say_person "Recorded in Flech: $_line."
}

# Sets said to the note about an unreported change, recorded as given; empty when none is due.
report_note() {
  said=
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
  # Recorded, and read back, before it is said: a note that could not be recorded is not given, so it never comes every turn.
  fh_state_add stop_asked=1 && fh_state_load && [ "$S_stop_asked" = 1 ] || said=
}

main() {
  fh_read_input
  fh_fields "session_id cwd stop_hook_active transcript_path"
  fh_state_open || return 0
  [ -f "$FH_FILE" ] || return 0

  # The turn goes on because of a hook: nothing is held. What changed in it is stored, so the same work is not asked about.
  if [ "$F_stop_hook_active" = true ]; then
    fh_state_load || return 0
    notes_changed && fh_state_add "notes=$FH_NOTES"
    show_recorded
    return 0
  fi
  fh_repo_of "$F_cwd" || FH_REMOTE=

  if fh_state_load; then
    ask=
    if notes_changed; then
      if [ "$(recorded)" -gt 0 ] || [ -z "$FH_TOP" ] || fh_not_in_flech; then
        fh_state_add "notes=$FH_NOTES"
      else
        ask=1
      fi
    fi
    report_note
    if [ -n "$ask" ] && fh_state_add "notes=$FH_NOTES" && fh_state_load && [ "$S_notes" = "$FH_NOTES" ]; then
      if [ -n "$said" ]; then said="$said Also, $NOTES"; else said="Flech: $NOTES"; fi
    fi
    if [ -n "$said" ]; then fh_say_block "$said"; else show_recorded; fi
  else
    # There, but not of the known shape. grep answers 0 (asked already), 1 (not asked) or 2 (cannot be read): only 1 goes on.
    asked_again() { grep -q '^stop_asked=1' "$FH_FILE" 2>/dev/null; }
    grep -q '^stop_asked=1' "$FH_FILE" 2>/dev/null
    [ $? -eq 1 ] || return 0
    [ -n "$FH_TOP" ] || return 0
    said="Flech: this session's record could not be read, so whether files changed and whether a report went to Flech is not known. A change to what the product does for its users is recorded with unit.work.report against the Unit in work. $ONCE"

    fh_state_add stop_asked=1 || return 0
    asked_again || return 0
    fh_say_block "$said"
  fi
}

main
exit 0
