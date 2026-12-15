#!/bin/sh
# Flech (beta): PostToolUse on a shell command (Bash). After a `git commit` or `git push`, it adds a sentence to the agent's
# context: the task this change finishes can be marked Done in Flech with the commit. On Claude Code the hook's `if` runs it
# only for git commands; Codex ignores that field, so the script itself looks for the commit or push and is quiet otherwise.
# Quiet too where work.here said the repository is not in Flech. A `git commit` also counts as a change in the session's
# state file (changed=1), as an edit does, so work done through the shell reaches the end-of-turn note; a push alone does not.
# Nothing is sent anywhere.

trap 'exit 0' EXIT
. "${0%/*}/flech-state.sh" 2>/dev/null || exit 0

# Prints commit or push when one of the simple commands in the line runs git commit or git push (git -C <dir>, -c <k=v> and
# other options before the subcommand are skipped; so are leading VAR=value, env and sudo).
# shellcheck disable=SC2016 # an awk program, single-quoted on purpose
FH_AWK_GIT='
BEGIN { RS = "\001" }
{
  s = $0
  gsub(/\037/, "\n", s)
  n = split(s, parts, /[;&|\n()`]/)
  for (k = 1; k <= n; k++) {
    m = split(parts[k], w, /[ \t]+/)
    i = 1
    while (i <= m && (w[i] == "" || w[i] ~ /^[A-Za-z_][A-Za-z0-9_]*=/ || w[i] == "env" || w[i] == "command" || w[i] == "sudo" || w[i] == "time" || w[i] == "nice")) i++
    if (i > m) continue
    if (w[i] != "git" && w[i] !~ /\/git$/) continue
    i++
    while (i <= m) {
      if (w[i] == "-C" || w[i] == "-c" || w[i] == "--git-dir" || w[i] == "--work-tree" || w[i] == "--namespace") { i += 2; continue }
      if (w[i] == "" || w[i] ~ /^-/) { i++; continue }
      break
    }
    if (i <= m) {
      x = w[i]
      gsub(/["\047]/, "", x)
      if (x == "commit" || x == "push") { print x; exit 0 }
    }
  }
}
'

main() {
  fh_read_input
  fh_fields "session_id cwd tool_name tool_input.command"
  [ -n "$F_tool_input_command" ] || return 0
  ran=$( { printf '%s' "$F_tool_input_command" | awk "$FH_AWK_GIT"; } 2>/dev/null) || ran=
  [ -n "$ran" ] || return 0

  fh_repo_of "$F_cwd" || FH_REMOTE=
  if fh_state_open; then
    loaded=no
    fh_state_load && loaded=yes
    [ "$ran" = commit ] && [ "$S_changed" != 1 ] && fh_state_add changed=1
    [ "$loaded" = yes ] && fh_not_in_flech && return 0
  fi

  said="Flech: a git $ran ran in this session."
  if [ -n "$S_task" ] && fh_unit_here; then
    state=$(fh_task_state_name "$S_task_state")
    case $S_task_state in
      done | dropped)
        said="$said In Flech, the last task changed in this session, $S_task of Unit $S_unit, is marked $state. When this $ran finishes another task of that Unit, unit.task.update marks it Done with the commit." ;;
      *)
        said="$said In Flech, task $S_task of Unit $S_unit is marked $state. When this $ran finishes it, unit.task.update marks it Done with the commit." ;;
    esac
  elif fh_unit_here; then
    said="$said Unit $S_unit is in work in this session. When this $ran finishes one of its tasks, unit.task.update marks that task Done with the commit."
  else
    said="$said When it finishes a task of a Unit in Flech, unit.task.update marks that task Done with the commit."
  fi
  fh_say_context PostToolUse "$said"
}

main
exit 0
