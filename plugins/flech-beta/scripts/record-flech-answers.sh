#!/bin/sh
# Flech (beta): PostToolUse on Flech's own tools work.here, unit.work.begin, unit.work.report, unit.task.update, and the
# tools that record a decision, a question or a proposed answer (unit.engineering.apply, unit.product.apply,
# unit.decision.reversal.propose, intent.question.ask, intent.question.answer). Keeps the facts of each answer in the
# session's state file: ids, counts and flags only (the Unit in work, the attempt, the task and its state, whether a report
# was sent, whether the repository is in Flech, how many decisions, questions and answers went to Flech). It says nothing to
# the agent and sends nothing anywhere.
# The answer is parsed, never searched: each fact is read at its own path in the answer (keep[n] of work.here; id, unitId,
# attemptId and state of the others: WorkHereDto, WorkAttemptDto, WorkReportDto and UnitTaskDto in Flech's API; the change
# receipts, ChangeResultDto and DecisionDto for the recording tools), so a title,
# a specification or a question that holds the same words is only ever text. An answer with isError true, or without the
# shape of a success (its ids where they belong), changes nothing: a refused report does not count as a report.
# Only this plugin's server's tools are read, by the names the clients give them (see own_tool).

trap 'exit 0' EXIT
. "${0%/*}/flech-state.sh" 2>/dev/null || exit 0

H='[0-9a-f]'
HEX12=$H$H$H$H$H$H$H$H$H$H$H$H

# The tool's own name (unit_work_begin) when F_tool_name is one of this plugin's server's tools; fails otherwise.
#   Claude Code: mcp__plugin_<plugin>_<server>__<tool> (code.claude.com/docs/en/mcp, "Plugin-provided MCP servers": a
#   character outside A-Z, a-z, 0-9, _ and - becomes _; the plugin's and server's names hold none).
#   Codex: mcp__<server>__<tool>; mcp__<hash>__<server>__<tool> with the environment's 12-character hash first; and
#   mcp__<server>_<hash>__<tool> when two servers share the name (openai/codex, codex-rs/codex-mcp/src/tools.rs and
#   codex-rs/core/src/tools/handlers/mcp.rs).
# shellcheck disable=SC2295 # HEX12 is a pattern on purpose: twelve hex characters.
own_tool() {
  case $F_tool_name in
    mcp__plugin_"$FH_PLUGIN"_"$FH_SERVER"__*) TOOL=${F_tool_name#mcp__plugin_"$FH_PLUGIN"_"$FH_SERVER"__} ;;
    mcp__"$FH_SERVER"__*) TOOL=${F_tool_name#mcp__"$FH_SERVER"__} ;;
    mcp__${HEX12}__"$FH_SERVER"__*) TOOL=${F_tool_name#mcp__${HEX12}__"$FH_SERVER"__} ;;
    mcp__"$FH_SERVER"_${HEX12}__*) TOOL=${F_tool_name#mcp__"$FH_SERVER"_${HEX12}__} ;;
    *) return 1 ;;
  esac
  case $TOOL in
    work_here | unit_work_begin | unit_work_report | unit_task_update) return 0 ;;
    unit_engineering_apply | unit_product_apply | unit_decision_reversal_propose) return 0 ;;
    intent_question_ask | intent_question_answer) return 0 ;;
  esac
  return 1
}

# read_answer "field ...": A_<field> for each field asked for (A_keep: work.here's keep lines, one per line), each read at
# its path in the answer and nowhere else. The answer is found where the client puts it, in this order: isError true is an
# error; structuredContent beside content (the MCP result as it is); the answer as JSON text in content[0].text, or in the
# first block of a list of blocks; the answer as one JSON string; the answer object itself. Fails on an error or none of these.
read_answer() {
  A_id='' A_unitId='' A_attemptId='' A_state='' A_keep=''
  A_operationId='' A_changedIds='' A_replayed='' A_tool='' A_targetId='' A_repeated='' A_changed='' A_blockId='' A_proposedReversal=''
  _want="tool_response tool_response.isError tool_response.structuredContent tool_response.content[0].text tool_response[0].text"
  for _f in $1; do _want="$_want tool_response.structuredContent.$_f tool_response.$_f"; done
  _first=$( { printf '%s' "$FH_IN" | awk -v want="$_want" "$FH_AWK_JSON"; } 2>/dev/null) || _first=
  _error='' _structured='' _text='' _list='' _top=''
  IFS='
'
  set -f
  for _line in $_first; do
    _value=${_line#*=}
    case ${_line%%=*} in
      tool_response.isError) [ "$_value" = true ] && _error=1 ;;
      tool_response.structuredContent) [ "$_value" = "$FH_OBJECT" ] && _structured=1 ;;
      'tool_response.content[0].text') [ "$_value" = "$FH_OBJECT" ] || [ "$_value" = "$FH_ARRAY" ] || _text=1 ;;
      'tool_response[0].text') [ "$_value" = "$FH_OBJECT" ] || [ "$_value" = "$FH_ARRAY" ] || _list=1 ;;
      tool_response) _top=$_value ;;
    esac
  done
  set +f
  unset IFS
  [ -z "$_error" ] || return 1

  _stream='' _base=''
  if [ -n "$_structured" ]; then
    _base=tool_response.structuredContent.
  elif [ -n "$_text" ]; then
    _stream='tool_response.content[0].text'
  elif [ -n "$_list" ]; then
    _stream='tool_response[0].text'
  elif [ "$_top" = "$FH_OBJECT" ]; then
    _base=tool_response.
  elif [ -n "$_top" ] && [ "$_top" != "$FH_ARRAY" ]; then
    _stream=tool_response
  else
    return 1
  fi
  if [ -n "$_stream" ]; then
    _first=$( { printf '%s' "$FH_IN" | awk -v stream="$_stream" "$FH_AWK_JSON" | awk -v want="$1" "$FH_AWK_JSON"; } 2>/dev/null) || _first=
  fi

  IFS='
'
  set -f
  for _line in $_first; do
    _path=${_line%%=*} _value=${_line#*=}
    if [ -n "$_base" ]; then
      case $_path in "$_base"*) _path=${_path#"$_base"} ;; *) continue ;; esac
    fi
    case $_path in
      id) A_id=$_value ;;
      unitId) A_unitId=$_value ;;
      attemptId) A_attemptId=$_value ;;
      state) A_state=$_value ;;
      operationId) A_operationId=$_value ;;
      changedIds) A_changedIds=$_value ;;
      replayed) A_replayed=$_value ;;
      tool) A_tool=$_value ;;
      targetId) A_targetId=$_value ;;
      repeated) A_repeated=$_value ;;
      changed) A_changed=$_value ;;
      blockId) A_blockId=$_value ;;
      proposedReversal) A_proposedReversal=$_value ;;
      'keep['[0-7]']') A_keep="$A_keep$_value
" ;;
    esac
  done
  set +f
  unset IFS
  return 0
}

# A task's state as Flech names it, in lower case: the word in the answer (or its number, 1 to 5).
task_state() {
  case $(printf '%s' "$1" | tr '[:upper:]' '[:lower:]') in
    todo | 1) printf 'todo' ;;
    doing | 2) printf 'doing' ;;
    done | 3) printf 'done' ;;
    blocked | 4) printf 'blocked' ;;
    dropped | 5) printf 'dropped' ;;
  esac
}

# The id the agent sent, when it sent one; the answer's id must then be the same.
same_as_sent() {
  _sent=$(fh_id "$1")
  [ -z "$_sent" ] || [ "$_sent" = "$2" ]
}

main() {
  fh_read_input
  fh_fields "session_id cwd tool_name tool_input.unitId tool_input.taskId tool_input.attemptId tool_input.request.operationId tool_input.request.blockId"
  own_tool || return 0
  fh_state_open || return 0
  fh_repo_of "$F_cwd" || FH_REMOTE=

  case $TOOL in
    work_here)
      read_answer 'keep[0] keep[1] keep[2] keep[3] keep[4] keep[5] keep[6] keep[7]' || return 0
      connected='' branch='' workspace=''
      IFS='
'
      set -f
      for keep in $A_keep; do
        case $keep in
          connected=yes | connected=no) [ -n "$connected" ] || connected=${keep#connected=} ;;
          workspace_id=*) workspace=$(fh_id "${keep#workspace_id=}") ;;
          branch_unit_id=*) [ -n "$branch" ] || branch=$(fh_id "${keep#branch_unit_id=}") ;;
        esac
      done
      set +f
      unset IFS
      [ -n "$connected" ] || return 0
      # Both one and several matches carry connected=yes. Only one has a workspace_id.
      [ "$connected" = yes ] || workspace=''
      set -- "connected=$connected" "connected_remote=$FH_REMOTE" "workspace=${workspace:-unresolved}"
      if [ -n "$workspace" ] && [ -n "$branch" ]; then
        set -- "$@" "unit=$branch" "unit_remote=$FH_REMOTE"
      fi
      ;;
    unit_work_begin)
      read_answer 'id unitId' || return 0
      attempt=$(fh_id "$A_id") unit=$(fh_id "$A_unitId")
      [ -n "$attempt" ] && [ -n "$unit" ] || return 0
      same_as_sent "$F_tool_input_unitId" "$unit" || return 0
      set -- "unit=$unit" "unit_remote=$FH_REMOTE" "attempt=$attempt"
      ;;
    unit_work_report)
      read_answer 'id attemptId' || return 0
      report=$(fh_id "$A_id") attempt=$(fh_id "$A_attemptId")
      [ -n "$report" ] && [ -n "$attempt" ] || return 0
      same_as_sent "$F_tool_input_attemptId" "$attempt" || return 0
      # A report ends a batch of changes: the end-of-turn note may come once more, after the next change.
      set -- "reported=1" "changed=0" "stop_asked=0" "attempt=$attempt"
      unit=$(fh_id "$F_tool_input_unitId")
      [ -n "$unit" ] && set -- "$@" "unit=$unit" "unit_remote=$FH_REMOTE"
      ;;
    unit_task_update)
      read_answer 'id unitId state' || return 0
      task=$(fh_id "$A_id") unit=$(fh_id "$A_unitId")
      [ -n "$task" ] && [ -n "$unit" ] || return 0
      same_as_sent "$F_tool_input_taskId" "$task" && same_as_sent "$F_tool_input_unitId" "$unit" || return 0
      set -- "unit=$unit" "unit_remote=$FH_REMOTE" "task=$task"
      state=$(task_state "$A_state")
      [ -n "$state" ] && set -- "$@" "task_state=$state"
      ;;
    unit_engineering_apply | unit_product_apply)
      # A batch counts when it was saved now (not replayed) and holds a Decision.
      read_answer 'operationId changedIds replayed' || return 0
      operation=$(fh_id "$A_operationId")
      [ -n "$operation" ] && [ "$A_changedIds" = "$FH_ARRAY" ] && [ "$A_replayed" = false ] || return 0
      same_as_sent "$F_tool_input_request_operationId" "$operation" || return 0
      lens=${TOOL#unit_}
      count=$( { printf '%s' "$FH_IN" | awk -v decisions="${lens%_apply}" "$FH_AWK_JSON"; } 2>/dev/null) || return 0
      count=${count#decided=}
      [ "$count" -gt 0 ] 2>/dev/null || return 0
      set -- "decided=$count"
      ;;
    unit_decision_reversal_propose)
      # A proposed reversal waits for the person's confirmation, as a decision does.
      read_answer 'blockId proposedReversal' || return 0
      block=$(fh_id "$A_blockId")
      [ -n "$block" ] && [ "$A_proposedReversal" = "$FH_OBJECT" ] || return 0
      same_as_sent "$F_tool_input_request_blockId" "$block" || return 0
      set -- "decided=1"
      ;;
    intent_question_ask | intent_question_answer)
      read_answer 'tool targetId repeated changed' || return 0
      [ -n "$A_tool" ] && fh_id "$A_targetId" >/dev/null && [ "$A_repeated" = false ] && [ "$A_changed" != false ] || return 0
      if [ "$TOOL" = intent_question_ask ]; then set -- "asked=1"; else set -- "answered=1"; fi
      ;;
  esac
  fh_state_add "$@"
}

main
exit 0
