#!/usr/bin/env python3
"""The plugin's hooks, run for real on recorded input from both clients.

    python3 scripts/test_hooks.py                 every built plugin under plugins/
    python3 scripts/test_hooks.py <plugin folder>  one plugin folder (build.py --self-test passes its own)

Each hook in hooks/hooks.json is picked the way each client picks it (its matcher rules, Claude Code's `if`, Codex's
apply_patch aliases) and run with `sh -c` and the client's own variables, in invented checkouts in a temporary folder, on the
fixtures in tests/hooks/fixtures/<client>/ (stdin recorded from each client's documented input shapes; the placeholders
@REPO@, @OUTSIDE@, @SESSION@, @TRANSCRIPT@, @PLUGIN@ and @SERVER@ are filled in here). Standard library only; needs sh, git
and awk, as the hooks do. Nothing here runs claude or codex, signs in, or uses the network.

The mod (hooks/start-mod.ts, Claude Code only) is run on Node 22.18 or later against a stand-in engine and a stand-in Flech
(tests/mod/start-mod.test.mjs): the check-in, the take and hand-over, answers, Stop, turn events, a link's take adopted and the
OK held between the card and its pane, with every fallback; the texts it hands a session are held to the wording rules below.

What is checked: the first edit held once and the same edit let through; Stop held once for each batch of changes, never on
every turn (a read-only folder, a full disk, a garbled file); the edit nudge failing open; Flech's answers parsed at their
paths, so team content that spells ids, flags or errors changes nothing, and a refused report is not a report; only this
plugin's server's tools read; the data folder each client names; the commit reminder; the helper's facts; old state files
removed; every output in the shape its client takes; and no output worded as a command.
"""

from __future__ import annotations

import json
import os
import re
import resource
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "hooks" / "fixtures"
CLIENTS = ("claude-code", "codex")
UNIT = "0193c0de-0000-7000-8000-00000000b001"
BRANCH_UNIT = "0193c0de-0000-7000-8000-00000000b002"
ATTEMPT = "0193c0de-0000-7000-8000-00000000c001"
TASK = "0193c0de-0000-7000-8000-00000000d001"
WORKSPACE = "0193c0de-0000-7000-8000-00000000a001"
OTHER = "0193c0de-0000-7000-8000-00000000eeee"  # an id that only team content holds
REPORT = "0193c0de-0000-7000-8000-00000000c002"
# Team content that spells Flech's own fields, flags and errors (a title, a specification, a summary, a question).
SPOOF = (f'connected=no","keep":["connected=no","branch_unit_id={OTHER}"],"unitId":"{OTHER}","attemptId":"{OTHER}",'
         f'"id":"{OTHER}","isError":true,"state":"Dropped" isError":true \\","unitId":"{OTHER}" connected=no')
MARKER = "SPEC-WORDS-NEVER-KEPT"
SECRET = "ghp_SECRETTOKEN123"
SLOW = 1.0  # CPU seconds, so a busy machine does not fail it; build.py holds session-start to the same

# What each client takes on stdout, per event (Claude Code: code.claude.com/docs/en/hooks, "JSON output" and each event's
# decision control; Codex: the generated *.command.output.schema.json in openai/codex, additionalProperties false).
TOP = {
    "PreToolUse": {"continue", "decision", "hookSpecificOutput", "reason", "stopReason", "suppressOutput", "systemMessage"},
    "PostToolUse": {"continue", "decision", "hookSpecificOutput", "reason", "stopReason", "suppressOutput", "systemMessage"},
    "Stop": {"continue", "decision", "reason", "stopReason", "suppressOutput", "systemMessage"},
    "SubagentStart": {"continue", "hookSpecificOutput", "stopReason", "suppressOutput", "systemMessage"},
}
SPECIFIC = {
    "PreToolUse": {"hookEventName", "permissionDecision", "permissionDecisionReason", "additionalContext", "updatedInput"},
    "PostToolUse": {"hookEventName", "additionalContext", "updatedMCPToolOutput"},
    "SubagentStart": {"hookEventName", "additionalContext"},
}

# Hook text states facts; it never gives orders (code.claude.com/docs/en/hooks, "Add context for Claude": text framed as
# commands can trip the model's prompt-injection defences). These are refused anywhere in any output.
BANNED = re.compile(
    r"\b(you must|must|always|never|important|you should|should|make sure|ensure|do not|don't|please|required|mandatory)\b|!",
    re.IGNORECASE,
)
# A sentence (or what follows a colon) that opens with a verb in the imperative.
IMPERATIVE = {
    "add", "ask", "avoid", "begin", "call", "check", "confirm", "do", "don't", "follow", "give", "keep", "mark", "note", "open",
    "read", "record", "remember", "report", "run", "say", "send", "set", "start", "stop", "tell", "try", "update", "use",
    "write", "wait", "make", "create", "go", "let", "put", "see", "look", "find", "fix", "commit", "push",
}


def wording_faults(text: str) -> list[str]:
    faults = [f"says {m.group(0)!r}" for m in BANNED.finditer(text)]
    for piece in re.split(r"(?<=[.:;?])\s+", text):
        words = re.findall(r"[A-Za-z']+", piece)
        if words and words[0].lower() in IMPERATIVE:
            faults.append(f"opens with {words[0]!r}: {piece[:60]!r}")
    return faults


class Faults(Exception):
    pass


def check(condition: bool, what: str) -> None:
    if not condition:
        raise Faults(what)


def cpu_seconds() -> float:
    """The CPU time (user and system) of every child waited for so far, their children with them."""
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return used.ru_utime + used.ru_stime


def client_matches(client: str, matcher: str | None, tool: str) -> bool:
    """A matcher as each client reads it. Claude Code: only letters, digits, _, -, space, comma and | is a list of exact names,
    anything else an unanchored JavaScript regular expression. Codex (codex-rs/hooks/src/engine/matcher.rs): only ASCII letters,
    digits, _ and | is an exact list, anything else an unanchored regex; apply_patch also answers to Edit and Write."""
    if matcher in (None, "", "*"):
        return True
    names = [tool] + (["Write", "Edit"] if client == "codex" and tool == "apply_patch" else [])
    plain = r"[A-Za-z0-9_\- ,|]*" if client == "claude-code" else r"[A-Za-z0-9_|]*"
    if re.fullmatch(plain, matcher):
        listed = {n.strip() for n in re.split(r"[|,]", matcher)}
        return any(n in listed for n in names)
    return any(re.search(matcher, n) for n in names)


def if_allows(client: str, rule: str | None, tool: str, event: dict) -> bool:
    """Claude Code's `if` (permission rule syntax; only Bash(git *) is used here): any simple command starting with git.
    Codex has no such field and ignores it (codex-rs/protocol/src/hooks.rs: HookHandlerConfig does not refuse unknown fields)."""
    if client == "codex" or not rule:
        return True
    check(rule == "Bash(git *)", f"an `if` this test does not model: {rule}")
    if tool != "Bash":
        return False
    command = str(event.get("tool_input", {}).get("command", ""))
    return any(part.strip().startswith("git ") for part in re.split(r"&&|\|\||;|\||\n", command))


class Session:
    """One client's session over invented checkouts: picks the hooks hooks.json gives an event and runs them."""

    def __init__(self, plugin: Path, client: str, top: Path, name: str, remote: str = "https://github.com/acme/shop.git") -> None:
        self.plugin, self.client, self.name = plugin, client, name
        self.hooks = json.loads((plugin / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]
        self.home = top / f"{client}-{name}"
        self.repo = self.home / "shop"
        self.outside = self.home / "outside"
        self.data = self.home / "data"
        for folder in (self.repo / "src", self.outside, self.data):
            folder.mkdir(parents=True)
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin", remote], check=True, capture_output=True)
        (self.repo / "src/refunds.ts").write_text("export const limit = 3;\n", encoding="utf-8")
        self.session = f"{client}-{name}-0193c0de"
        self.transcript = self.home / "transcript.jsonl"
        self.memory = self.home / "memory"  # Claude Code's private notes: beside the transcript
        manifest = json.loads((plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        mcp = json.loads((plugin / ".mcp.json").read_text(encoding="utf-8"))
        self.plugin_name, self.server = manifest["name"], next(iter(mcp["mcpServers"]))
        self.with_data = True
        self.extra_env: dict[str, str | None] = {}
        self.outputs: list[tuple[str, str]] = []

    def env(self) -> dict[str, str]:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1"}
        # Claude Code: CLAUDE_PLUGIN_ROOT and CLAUDE_PLUGIN_DATA (code.claude.com/docs/en/plugins-reference, "Environment
        # variables"). Codex: PLUGIN_ROOT and PLUGIN_DATA, and the CLAUDE_ names too (codex-rs/hooks/src/environment.rs).
        if self.client == "claude-code":
            env["CLAUDE_PLUGIN_ROOT"] = str(self.plugin)
            env["CLAUDE_PROJECT_DIR"] = str(self.repo)
            if self.with_data:
                env["CLAUDE_PLUGIN_DATA"] = str(self.data)
        else:
            env["PLUGIN_ROOT"] = env["CLAUDE_PLUGIN_ROOT"] = str(self.plugin)
            if self.with_data:
                env["PLUGIN_DATA"] = env["CLAUDE_PLUGIN_DATA"] = str(self.data)
        for key, value in self.extra_env.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
        return env

    def event(self, fixture: str) -> tuple[str, dict]:
        text = (FIXTURES / self.client / f"{fixture}.json").read_text(encoding="utf-8")
        for key, value in {"@REPO@": self.repo, "@OUTSIDE@": self.outside, "@SESSION@": self.session,
                           "@TRANSCRIPT@": self.transcript, "@PLUGIN@": self.plugin_name, "@SERVER@": self.server}.items():
            text = text.replace(key, json.dumps(str(value))[1:-1])
        return text, json.loads(text)

    def handlers(self, event: dict) -> list[dict]:
        name, tool = event["hook_event_name"], event.get("tool_name", "")
        chosen = []
        for group in self.hooks.get(name, []):
            matcher = group.get("matcher") if name in ("PreToolUse", "PostToolUse") else None
            if name == "SubagentStart":
                matcher = group.get("matcher")
                tool = event.get("agent_type", "")
            if not client_matches(self.client, matcher, tool):
                continue
            for handler in group["hooks"]:
                check(handler["type"] == "command", f"{name}: a handler that is not a command")
                if if_allows(self.client, handler.get("if"), tool, event):
                    chosen.append(handler)
        return chosen

    def scripts(self, fixture: str) -> list[str]:
        return [re.search(r"scripts/([a-z-]+\.sh)", h["command"]).group(1) for h in self.handlers(self.event(fixture)[1])]

    def run(self, fixture: str, stdin: str | None = None, cwd: Path | None = None, limit: int | None = None) -> list[str]:
        """Runs every hook the event picks; returns their stdout. Each must exit 0, write nothing to stderr, be quick, and
        answer in its client's shape. limit: no file may grow past that many bytes (a full disk: writes fail)."""
        text, event = self.event(fixture)
        if cwd is not None:  # the session works in another folder: the event says so too
            event["cwd"] = str(cwd)
            text = json.dumps(event)
        said = []
        for handler in self.handlers(event):
            started = cpu_seconds()
            done = subprocess.run(["/bin/sh", "-c", handler["command"]], cwd=cwd or self.repo, env=self.env(),
                                  input=(text if stdin is None else stdin).encode(), capture_output=True, timeout=20,
                                  preexec_fn=None if limit is None else full_disk(limit))
            seconds = cpu_seconds() - started
            out = done.stdout.decode("utf-8")
            where = f"{self.client} {self.name} {fixture} ({handler['command'].split('/')[-1].rstrip(chr(34))})"
            check(done.returncode == 0, f"{where}: exit {done.returncode}")
            check(done.stderr == b"", f"{where}: stderr {done.stderr[:300]!r}")
            check(seconds < SLOW, f"{where}: took {seconds:.2f} s")
            self.shape(where, event["hook_event_name"], out)
            if out:
                self.outputs.append((where, self.text_of(event["hook_event_name"], out)))
            said.append(out)
        return said

    def say(self, fixture: str, **kwargs: object) -> str:
        return "".join(self.run(fixture, **kwargs))

    def dropping(self, script: str, fixture: str, line: str) -> str:
        """Runs one hook with a printf that drops the state line `line` and still answers 0: a write a full disk ate without
        the shell's printf reporting it. Everything else is written as usual."""
        wrapper = f'printf() {{ case "$*" in *{line}*) return 0 ;; esac; command printf "$@"; }}; . "$0"'
        done = subprocess.run(["/bin/sh", "-c", wrapper, str(self.plugin / "scripts" / script)], cwd=self.repo, env=self.env(),
                              input=self.event(fixture)[0].encode(), capture_output=True, timeout=20)
        check(done.returncode == 0 and done.stderr == b"", f"{self.client} {self.name} {script}: exit {done.returncode}, {done.stderr[:200]!r}")
        return done.stdout.decode()

    def record(self, fixture: str, answer: object, shape: str, tool: str | None = None, **tool_input: str) -> str:
        """Runs record-flech-answers.sh itself (whatever hooks.json would pick) on a fixture's event with another answer in
        one client shape, and optionally another tool name or tool_input fields."""
        _, event = self.event(fixture)
        event["tool_response"] = shaped(answer, shape)
        if tool is not None:
            event["tool_name"] = tool
        event["tool_input"].update(tool_input)
        done = subprocess.run(["/bin/sh", str(self.plugin / "scripts/record-flech-answers.sh")], cwd=self.repo, env=self.env(),
                              input=json.dumps(event).encode(), capture_output=True, timeout=20)
        where = f"{self.client} {self.name} {fixture} as {shape}"
        check(done.returncode == 0 and done.stderr == b"" and done.stdout == b"", f"{where}: exit {done.returncode}, {done.stdout[:200]!r} {done.stderr[:200]!r}")
        return done.stdout.decode()

    @staticmethod
    def shape(where: str, event: str, out: str) -> None:
        if event == "SessionStart":
            check(not out.lstrip().startswith("{"), f"{where}: SessionStart answers in plain text")
            return
        if not out:
            return
        check(out.endswith("\n") and out.count("\n") == 1, f"{where}: one line of JSON and nothing else: {out!r}")
        answer = json.loads(out)
        check(set(answer) <= TOP[event], f"{where}: keys {sorted(answer)} not all allowed for {event}")
        if "hookSpecificOutput" in answer:
            specific = answer["hookSpecificOutput"]
            check(specific.get("hookEventName") == event, f"{where}: hookEventName {specific.get('hookEventName')!r}")
            check(set(specific) <= SPECIFIC[event], f"{where}: hookSpecificOutput keys {sorted(specific)}")
        if event == "Stop" and set(answer) != {"systemMessage"}:
            check(answer.get("decision") == "block" and isinstance(answer.get("reason"), str), f"{where}: a Stop block needs a reason")

    @staticmethod
    def text_of(event: str, out: str) -> str:
        if event == "SessionStart":
            return out
        answer = json.loads(out)
        specific = answer.get("hookSpecificOutput", {})
        said = specific.get("permissionDecisionReason") or specific.get("additionalContext") or answer.get("reason")
        return said or answer.get("systemMessage") or ""

    def state(self) -> dict[str, str]:
        files = list((self.data / "sessions").glob("*.state")) if (self.data / "sessions").exists() else []
        if not files:
            return {}
        check(len(files) == 1, f"{self.client} {self.name}: one state file per session, found {len(files)}")
        lines = files[0].read_text(encoding="utf-8").splitlines()
        kept: dict[str, str] = {}
        allowed = {"v", "workspace", "connected", "connected_remote", "unit", "unit_remote", "attempt", "task", "task_state", "reported",
                   "changed", "nudged", "stop_asked", "notes", "decided", "asked", "answered", "shown"}
        check(lines[:1] == ["v=1"], f"{self.client} {self.name}: the first line is {lines[:1]}")
        for line in lines:
            if line == "":
                continue  # each append starts on a line of its own
            key, _, value = line.partition("=")
            check(key in allowed, f"{self.client} {self.name}: a state line that is not ids or flags: {line!r}")
            check(re.fullmatch(r"[A-Za-z0-9_.:/~+-]*", value) is not None, f"{self.client} {self.name}: a state value of another shape: {line!r}")
            check(MARKER not in line and SECRET not in line and "@" not in line and OTHER not in line,
                  f"{self.client} {self.name}: words, a token, an @ or team content's id kept: {line!r}")
            kept[key] = value
        return kept

    def note(self, name: str, text: str) -> None:
        """A private note, written by a plain shell redirect: no edit tool and no edit hook."""
        self.memory.mkdir(exist_ok=True)
        subprocess.run(["/bin/sh", "-c", 'printf %s "$1" >"$2"', "sh", text, str(self.memory / name)], check=True, capture_output=True)

    def state_file(self) -> Path:
        return self.data / "sessions" / f"{self.session}.state"


def decision(out: str) -> str:
    if not out:
        return "nothing"
    answer = json.loads(out)
    if set(answer) == {"systemMessage"}:
        return "shown"
    return answer.get("hookSpecificOutput", {}).get("permissionDecision") or answer.get("decision") or "context"


def full_disk(limit: int):
    """A child whose files cannot grow past limit bytes, as on a full disk: a write fails (EFBIG) instead of killing it."""
    def apply() -> None:
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
    return apply


def appends_are_limited(top: Path) -> bool:
    """Whether this kernel stops an append at RLIMIT_FSIZE (Linux does; macOS lets an append grow the file past it)."""
    probe = top / "append-probe"
    probe.write_text("1234")
    subprocess.run(["/bin/sh", "-c", 'printf x >>"$0"', str(probe)], preexec_fn=full_disk(4), capture_output=True, timeout=20)
    return probe.stat().st_size == 4


SHAPES = ("result", "result-text", "blocks", "string", "object")


def shaped(answer: object, shape: str) -> object:
    """An MCP tool's answer as a client may hand it to a hook: the MCP result (structuredContent beside content), its content
    alone (the answer as JSON text), a list of blocks, the JSON text alone, or the answer object itself."""
    text = json.dumps(answer)
    return {"result": {"content": [{"type": "text", "text": text}], "structuredContent": answer},
            "result-text": {"content": [{"type": "text", "text": text}]},
            "blocks": [{"type": "text", "text": text}],
            "string": text,
            "object": answer,
            "raw": answer}[shape]


def team_first(answer: dict) -> dict:
    """The same answer with the team's words before Flech's ids: a client may write an object's keys in any order."""
    ids = {"id", "unitId", "attemptId", "state", "keep", "versionId"}
    return {**{k: v for k, v in answer.items() if k not in ids}, **{k: v for k, v in answer.items() if k in ids}}


def here_answer(keep: list[str], words: str) -> dict:
    # WorkHereDto (src/Flech.Application/WorkHere/Dtos/WorkHereDtos.cs), as the API writes it: camelCase, nulls written.
    unit = {"id": OTHER, "intentId": OTHER, "title": words, "state": "Building", "yours": False, "page": "https://app.dev.flech.ai/u/x", "reason": "in-work"}
    workspace = {"id": WORKSPACE, "accountId": OTHER, "name": words, "inWork": 1, "units": [unit], "onThisBranch": None}
    return {"state": "one", "workspaces": [workspace], "say": words, "next": [words], "keep": keep, "block": words,
            "notice": None, "signedInAs": {"email": words, "accounts": [words], "moreAccounts": 0}, "flech": "api.dev.flech.ai"}


def begin_answer(words: str) -> dict:
    # WorkAttemptDto (src/Flech.Application/WorkAttempts/Dtos/WorkAttemptDtos.cs); the brief is the Unit's words.
    return {"id": ATTEMPT, "unitId": UNIT, "actorUserId": OTHER, "operationId": OTHER, "verificationLane": "exploratory",
            "selfReportedLinks": None, "createdAt": "2026-12-15T10:00:00+00:00", "basisToken": "basis-1",
            "brief": {"title": words, "productSpecification": words, "promises": [words]}, "replayed": False, "referencesRedacted": False}


def report_answer(words: str) -> dict:
    # WorkReportDto.
    return {"id": REPORT, "attemptId": ATTEMPT, "actorUserId": OTHER, "operationId": OTHER, "kind": "Result", "summary": words,
            "selfReportedChecks": [{"command": words, "reportedOutcome": "passed", "evidence": words}], "selfReportedLinks": None,
            "createdAt": "2026-12-15T10:00:00+00:00", "replayed": False}


def task_answer(words: str, state: str = "Doing") -> dict:
    # UnitTaskDto (src/Flech.Application/Units/Dtos/UnitTaskDtos.cs); the MCP answer writes its state as a word.
    return {"id": TASK, "unitId": UNIT, "versionId": OTHER, "key": None, "title": words, "detail": words, "position": 1,
            "state": state, "stateReason": words, "engineeringBlocks": [], "productScenarios": [], "workAttemptId": ATTEMPT}


def refusal(words: str) -> dict:
    # How the API refuses a tool call: McpException, which the MCP SDK answers with isError true and the message as text.
    return {"content": [{"type": "text", "text": words}], "isError": True}


def run_client(plugin: Path, client: str, top: Path) -> list[tuple[str, str]]:
    said: list[tuple[str, str]] = []
    sessions: list[Session] = []

    def session(name: str, **kwargs: object) -> Session:
        made = Session(plugin, client, top, name, **kwargs)
        sessions.append(made)
        return made

    # Which hooks each event picks, as the client reads hooks.json.
    s = session("routing")
    expected = {
        "session-start": ["session-start.sh"], "pre-edit": ["pre-edit-nudge.sh"], "post-edit": ["record-edit.sh"],
        "post-work-here": ["record-flech-answers.sh"], "post-work-begin": ["record-flech-answers.sh"],
        "post-work-report": ["record-flech-answers.sh"], "post-task-update": ["record-flech-answers.sh"],
        "post-bash-commit": ["commit-reminder.sh"], "stop": ["stop-report.sh"], "subagent-start": ["subagent-start.sh"],
        "post-bash-status": ["commit-reminder.sh"],  # git, so Claude Code's `if` lets it run; the script then stays quiet
        "session-start-compact": ["session-start.sh"], "session-start-resume": ["session-start.sh"],
    }
    for fixture in ("post-engineering-apply", "post-product-apply", "post-question-ask", "post-question-answer", "post-reversal-propose"):
        expected[fixture] = ["record-flech-answers.sh"]
    for fixture, scripts in expected.items():
        check(s.scripts(fixture) == scripts, f"{client}: {fixture} runs {s.scripts(fixture)}, wanted {scripts}")
    for tool, wanted in (("Read", []), ("Grep", []), ("mcp__other__unit_read", []), ("mcp__flech_beta__work_here", ["record-flech-answers.sh"]),
                         ("mcp__0a1b2c3d__flech-beta__unit_task_update", ["record-flech-answers.sh"])):
        picked = [h["command"].split("/")[-1].rstrip('"') for h in s.handlers({"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": {}})]
        check(picked == wanted, f"{client}: PostToolUse {tool} runs {picked}, wanted {wanted}")
    print(f"ok: {client}: hooks.json picks each hook as the client reads matchers")

    # 1. No Unit in work: the first edit is held once, the same edit goes through; Stop holds once, then lets the turn end.
    s = session("nudge-and-stop")
    facts = s.say("session-start")
    check("work.here" in facts and "github.com/acme/shop.git" in facts, f"{client}: session-start facts: {facts!r}")
    st = s.state()
    kept = st.pop("notes", None)
    check((kept is None if client == "codex" else re.fullmatch(r"[0-9]+-[0-9]+", kept or "") is not None) and st == {"v": "1"},
          f"{client}: state at start {s.state()}")
    first = s.say("pre-edit")
    check(decision(first) == "deny", f"{client}: first edit not held: {first!r}")
    reason = json.loads(first)["hookSpecificOutput"]["permissionDecisionReason"]
    check("no Unit is in work" in reason and "work.here" in reason and "tried again goes through" in reason, f"{client}: reason {reason!r}")
    check(s.state().get("nudged") == "1", f"{client}: nudge not recorded")
    check(s.say("pre-edit") == "", f"{client}: the same edit tried again was held")
    check(s.say("post-edit") == "" and s.state().get("changed") == "1", f"{client}: edit not recorded")
    check(s.say("pre-edit") == "", f"{client}: a later edit was held")
    check(s.say("stop-active") == "" and "stop_asked" not in s.state(), f"{client}: Stop held while stop_hook_active, before any note")
    held = s.say("stop")
    check(decision(held) == "block" and "unit.work.report" in json.loads(held)["reason"], f"{client}: Stop not held: {held!r}")
    check(s.say("stop-active") == "", f"{client}: Stop held again while stop_hook_active")
    check(s.say("stop") == "", f"{client}: Stop held a second time in the session")
    print(f"ok: {client}: first edit held once and the retry goes through; Stop held once, then passes")

    # 2. A Unit in work: Flech's answers are kept, edits go through, the commit reminder names the task, the helper gets the facts.
    s = session("unit-in-work")
    s.say("session-start")
    check(s.say("post-work-here") == "", f"{client}: work.here recorder spoke")
    st = s.state()
    check(st.get("connected") == "yes" and st.get("connected_remote") == "https://github.com/acme/shop.git" and "unit" not in st,
          f"{client}: after work.here {st}")
    check(s.say("post-work-begin") == "", f"{client}: begin recorder spoke")
    st = s.state()
    check(st.get("unit") == UNIT and st.get("attempt") == ATTEMPT and st.get("unit_remote") == "https://github.com/acme/shop.git", f"{client}: after begin {st}")
    check(s.say("pre-edit") == "", f"{client}: edit held with a Unit in work")
    s.say("post-edit")
    s.say("post-task-update")
    st = s.state()
    check(st.get("task") == TASK and st.get("task_state") == "doing", f"{client}: after task update {st}")
    commit = s.say("post-bash-commit")
    context = json.loads(commit)["hookSpecificOutput"]["additionalContext"] if commit else ""
    check(TASK in context and UNIT in context and "unit.task.update" in context and "Done" in context, f"{client}: commit reminder {commit!r}")
    check(s.say("post-bash-status") == "", f"{client}: git status drew a reminder")
    helper = s.say("subagent-start")
    helper_text = json.loads(helper)["hookSpecificOutput"]["additionalContext"] if helper else ""
    check("work.here" in helper_text and f"Unit {UNIT} is in work" in helper_text and TASK in helper_text, f"{client}: helper facts {helper!r}")
    held = s.say("stop")
    check(decision(held) == "block" and UNIT in json.loads(held)["reason"], f"{client}: Stop with a Unit in work and no report: {held!r}")
    print(f"ok: {client}: answers kept as ids; edit, commit reminder and helper facts with a Unit in work")

    # 3. Reported: the turn ends without a note.
    s = session("reported")
    s.say("session-start")
    s.say("post-work-begin")
    s.say("post-edit")
    s.say("post-work-report")
    st = s.state()
    check(st.get("reported") == "1" and st.get("changed") == "0" and st.get("stop_asked") == "0", f"{client}: report not recorded: {st}")
    check(s.say("stop") == "", f"{client}: Stop held after a report")
    print(f"ok: {client}: a report lets the turn end")

    # 3a. A report ends a batch of changes: a change after it brings the note once more, and once only.
    s = session("batches")
    s.say("session-start")
    s.say("post-work-begin")
    s.say("post-edit")
    check(decision(s.say("stop")) == "block", f"{client}: Stop not held for the first batch")
    check(s.say("stop") == "", f"{client}: Stop held twice for the first batch")
    s.say("post-work-report")
    check(s.say("stop") == "", f"{client}: Stop held after a report with no change since")
    s.say("post-edit")
    check(s.state().get("changed") == "1", f"{client}: an edit after a report not recorded: {s.state()}")
    held = s.say("stop")
    reason = json.loads(held)["reason"] if held else ""
    check(decision(held) == "block" and "after its last unit.work.report" in reason and UNIT in reason,
          f"{client}: Stop not held for a change after a report: {held!r}")
    check(s.say("stop-active") == "" and s.say("stop") == "", f"{client}: Stop held twice for the second batch")
    s.say("post-work-report")
    s.say("post-edit")
    check(decision(s.say("stop")) == "block", f"{client}: Stop not held for the third batch")
    print(f"ok: {client}: a report ends a batch; a change after it brings the note once more")

    # 3b. A session that never reports is held once, whatever it changes after the note.
    s = session("never-reports")
    s.say("session-start")
    s.say("post-edit")
    check(decision(s.say("stop")) == "block", f"{client}: Stop not held with an unreported change")
    for _ in range(3):
        s.say("post-edit")
        s.say("post-bash-commit")
        check(s.say("stop") == "", f"{client}: a session that never reports was held twice")
    print(f"ok: {client}: a session that never reports is held once")

    # 3c. A git commit counts as a change, so work done through the shell reaches Stop; a push alone does not.
    s = session("commit-only")
    s.say("session-start")
    s.say("post-work-begin")
    _, event = s.event("post-bash-commit")
    event["tool_input"]["command"] = "git push origin HEAD"
    pushed = s.say("post-bash-commit", stdin=json.dumps(event))
    check("git push ran" in pushed and "changed" not in s.state(), f"{client}: a push counted as a change: {s.state()}")
    check(s.say("stop") == "", f"{client}: Stop held with no change")
    s.say("post-bash-commit")
    check(s.state().get("changed") == "1", f"{client}: a commit not counted as a change: {s.state()}")
    held = s.say("stop")
    check(decision(held) == "block" and UNIT in json.loads(held)["reason"], f"{client}: Stop not held after a commit: {held!r}")
    check(s.say("stop") == "", f"{client}: Stop held twice after a commit")
    s = session("commit-no-state")
    s.say("post-bash-commit")
    check(s.state().get("changed") == "1", f"{client}: a commit with no state file not counted: {s.state()}")
    check(decision(s.say("stop")) == "block", f"{client}: Stop not held after a commit with no state file")
    print(f"ok: {client}: a git commit counts as a change and reaches Stop; a push alone does not")

    # 4. The Unit on this branch, from work.here's keep lines.
    s = session("branch-unit")
    s.say("session-start")
    s.say("post-work-here-branch")
    check(s.state().get("unit") == BRANCH_UNIT, f"{client}: branch Unit not kept: {s.state()}")
    check(s.say("pre-edit") == "", f"{client}: edit held with the branch's Unit in work")
    print(f"ok: {client}: the branch's Unit from work.here counts as in work")

    # A cached Unit only describes its original workspace. Several matches can
    # also return connected=yes, but they carry no unique workspace ID.
    for name, keep in (
        ("switched", ["connected=yes", f"workspace_id={WORKSPACE[:-1]}9"]),
        ("several", ["connected=yes", "workspaces=2"]),
        ("none", ["connected=no"]),
    ):
        s = session("workspace-" + name)
        s.say("session-start")
        s.say("post-work-here")
        s.say("post-work-begin")
        s.say("post-task-update")
        s.say("post-work-here")
        helper = s.say("subagent-start")
        check(all(x in helper for x in (WORKSPACE, UNIT, TASK)), f"{client}: lost valid hints: {helper}")
        s.record("post-work-here", here_answer(keep, SPOOF), "result")
        helper = s.say("subagent-start")
        check(all(x not in helper for x in (WORKSPACE, UNIT, TASK)), f"{client}: stale {name} hints: {helper}")
        expected = WORKSPACE[:-1] + "9" if name == "switched" else "unresolved"
        check(s.state().get("workspace") == expected, f"{client}: workspace {name} not recorded")
        if name == "switched":
            check(expected in helper, f"{client}: missing changed match")
            check(decision(s.say("pre-edit")) == "deny", f"{client}: stale Unit bypassed edit nudge")
    print(f"ok: {client}: same workspace retains hints, new or ambiguous matches clear them")

    # 5. A repository work.here says is not in Flech: no nudge, no reminder, no note.
    s = session("not-in-flech")
    s.say("session-start")
    s.say("post-work-here-not-in-flech")
    check(s.state().get("connected") == "no", f"{client}: connected=no not kept")
    check(s.say("pre-edit") == "", f"{client}: edit held in a repository not in Flech")
    s.say("post-edit")
    check(s.say("post-bash-commit") == "", f"{client}: commit reminder in a repository not in Flech")
    check(s.say("stop") == "", f"{client}: Stop held in a repository not in Flech")
    print(f"ok: {client}: a repository not in Flech draws nothing")

    # 6. An error answer is not kept.
    s = session("error-answer")
    s.say("session-start")
    before = s.state()
    s.say("post-task-update-error")
    check(s.state() == before, f"{client}: an error answer changed the state: {s.state()}")
    check(decision(s.say("pre-edit")) == "deny", f"{client}: an error answer counted as a Unit in work")
    print(f"ok: {client}: an error answer is ignored")

    # 7. The edit nudge fails open.
    s = session("open-missing")
    check(s.say("pre-edit") == "", f"{client}: held with no state file")
    s = session("open-outside")
    s.say("session-start")
    check(s.say("pre-write-outside", cwd=s.outside) == "", f"{client}: held outside a checkout")
    s.say("post-write-outside", cwd=s.outside)
    check("changed" not in s.state(), f"{client}: an edit outside a checkout was counted")
    s = session("open-no-data")
    s.with_data = False
    for fixture in ("session-start", "pre-edit", "post-edit", "post-work-begin", "stop"):
        out = s.say(fixture)
        check(fixture == "session-start" or out == "", f"{client}: {fixture} spoke with no data folder: {out!r}")
    check(not (s.data / "sessions").exists(), f"{client}: a state file written with no data folder")
    s = session("open-garbage")
    s.say("session-start")
    for fixture in ("pre-edit", "post-edit", "post-work-here", "post-bash-commit", "subagent-start"):
        for junk in ("", "not json", '{"session_id":', "\x00\x01", '{"tool_input":"' + "x" * 5000):
            out = s.say(fixture, stdin=junk)
            check(out == "" or fixture == "subagent-start", f"{client}: {fixture} on junk {junk[:12]!r} said {out!r}")
    print(f"ok: {client}: the nudge fails open (no state file, outside a checkout, no data folder, junk input)")

    if os.geteuid() != 0:  # root reads any file, so an unreadable file cannot be made
        s = session("open-unreadable")
        s.say("session-start")
        s.say("post-edit")
        for mode in (0, stat.S_IWUSR):  # unreadable, and unreadable but writable: once cannot be checked, so never
            s.state_file().chmod(mode)
            try:
                check(s.say("pre-edit") == "", f"{client}: held with an unreadable state file")
                for _ in range(3):
                    check(s.say("stop") == "", f"{client}: Stop held with a state file it cannot read (mode {mode:o})")
            finally:
                s.state_file().chmod(stat.S_IRUSR | stat.S_IWUSR)
        print(f"ok: {client}: a state file that cannot be read: no nudge, and no end-of-turn note that could come every turn")

    # 8. No state file: no edit or commit hook recorded anything, so Stop says nothing.
    s = session("closed-missing")
    for _ in range(2):
        check(s.say("stop") == "", f"{client}: Stop held with no state file")
    check(not (s.data / "sessions").exists(), f"{client}: Stop wrote a state file")
    print(f"ok: {client}: no state file, no end-of-turn note")

    # 9. A token in the origin never reaches the state or the words.
    s = session("token", remote=f"https://x-access-token:{SECRET}@github.com/acme/shop.git")
    out = s.say("session-start") + s.say("pre-edit") + s.say("post-work-begin") + s.say("post-bash-commit") + s.say("stop")
    check(SECRET not in out and s.state().get("unit_remote") == "https://github.com/acme/shop.git", f"{client}: token kept or said: {s.state()}")
    print(f"ok: {client}: a token in the origin is never kept or said")

    # 10. A large edit (a 2 MB file written whole) is read in time.
    s = session("large")
    s.say("session-start")
    text, event = s.event("pre-edit")
    event["tool_input"]["content"] = ('const say = "a \\"quoted\\" word";\n' * 60000)
    started = cpu_seconds()
    out = s.say("pre-edit", stdin=json.dumps(event))
    check(decision(out) == "deny", f"{client}: a large edit was not read: {out!r}")
    print(f"ok: {client}: a 2 MB edit is read in {cpu_seconds() - started:.2f} CPU s")

    # 11. Session start removes this plugin's own state files over 30 days old, and nothing else.
    s = session("cleanup")
    folder = s.data / "sessions"
    (folder / "below").mkdir(parents=True)
    long_ago, lately = time.time() - 40 * 86400, time.time() - 10 * 86400
    files = {"old": folder / "old-session.state", "recent": folder / "recent-session.state", "own": s.state_file(),
             "other kind": folder / "notes.txt", "below": folder / "below" / "old.state", "beside": s.data / "old.state",
             "linked to": s.outside / "linked.state"}
    for path in files.values():
        path.write_text("v=1\n", encoding="utf-8")
    files["own"].write_text(f"v=1\nunit={UNIT}\n", encoding="utf-8")  # a session resumed after 40 quiet days
    link = folder / "link.state"
    link.symlink_to(files["linked to"])
    for key, path in files.items():
        os.utime(path, (lately, lately) if key == "recent" else (long_ago, long_ago))
    if os.utime in os.supports_follow_symlinks:
        os.utime(link, (long_ago, long_ago), follow_symlinks=False)
    s.say("session-start")
    check(not files["old"].exists(), f"{client}: a state file 40 days old was kept")
    for key, path in files.items():
        check(key == "old" or path.exists(), f"{client}: session start removed a file it does not own: {key} ({path.name})")
    check(link.is_symlink(), f"{client}: session start removed a link")
    check(f"unit={UNIT}" in files["own"].read_text(encoding="utf-8"), f"{client}: a resumed session's own state file was removed")
    files["recent"].rename(folder / "recent-session.checked")  # moved aside: state() expects this session's file alone
    link.rename(folder / "link.checked")
    s = session("cleanup-linked-folder")
    elsewhere = s.outside / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "old.state").write_text("v=1\n", encoding="utf-8")
    os.utime(elsewhere / "old.state", (long_ago, long_ago))
    (s.data / "sessions").symlink_to(elsewhere)
    s.say("session-start")
    check((elsewhere / "old.state").exists(), f"{client}: session start removed a file through a linked sessions folder")
    (elsewhere / "old.state").rename(elsewhere / "old.checked")
    print(f"ok: {client}: session start removes its own state files over 30 days old, and nothing else")

    # 12. Stop never holds every turn: no note it could not record first, a garbled file asked about once.
    if os.geteuid() != 0:  # root writes anywhere, so a read-only folder cannot be made
        s = session("read-only-from-start")
        s.data.chmod(0o555)
        try:
            for fixture in ("session-start", "pre-edit", "post-edit", "post-bash-commit", "stop", "stop", "stop"):
                out = s.say(fixture)
                check(fixture == "session-start" or decision(out) in ("nothing", "context"), f"{client}: {fixture} in a read-only data folder: {out!r}")
        finally:
            s.data.chmod(0o755)
        s = session("read-only-later")
        s.say("session-start")
        s.say("post-edit")
        for path, mode in ((s.state_file(), 0o444), (s.data / "sessions", 0o555), (s.data, 0o555)):
            path.chmod(mode)
        try:
            check(s.say("pre-edit") == "", f"{client}: a nudge it could not record was given")
            for _ in range(3):
                check(s.say("stop") == "", f"{client}: Stop held when its note could not be recorded")
        finally:
            for path, mode in ((s.data, 0o755), (s.data / "sessions", 0o700), (s.state_file(), 0o600)):
                path.chmod(mode)
        print(f"ok: {client}: a read-only data folder: no nudge and no end-of-turn note, on any turn")
    s = session("write-dropped")
    s.say("session-start")
    s.say("post-edit")
    for _ in range(3):
        check(s.dropping("stop-report.sh", "stop", "stop_asked=1") == "", f"{client}: Stop held when its record was dropped without an error")
        check(s.dropping("pre-edit-nudge.sh", "pre-edit", "nudged=1") == "", f"{client}: the nudge given when its record was dropped")
    check(decision(s.say("stop")) == "block" and s.say("stop") == "", f"{client}: Stop not held once when its record could be written")
    print(f"ok: {client}: a record dropped without an error (a full disk a printf did not report): no note and no nudge, on any turn")
    if appends_are_limited(top):
        s = session("disk-full")
        s.say("session-start")
        s.say("post-edit")
        size = s.state_file().stat().st_size
        for _ in range(3):
            check(s.say("stop", limit=size) == "", f"{client}: Stop held on a full disk")
        check(decision(s.say("stop")) == "block" and s.say("stop") == "", f"{client}: Stop not held once when the disk had room again")
        s = session("disk-full-at-start")
        for fixture in ("session-start", "post-edit"):
            s.say(fixture, limit=0)
        check(s.state_file().exists() and s.state_file().stat().st_size == 0, f"{client}: the cut first write left {s.state_file().exists()}")
        for _ in range(3):
            check(s.say("stop", limit=0) == "", f"{client}: Stop held on a full disk with an empty state file")
        s.say("post-edit")
        check(s.state() == {"v": "1", "changed": "1"}, f"{client}: an empty state file not started again: {s.state()}")
        held = s.say("stop")
        check(decision(held) == "block" and "could not be read" not in json.loads(held)["reason"] and s.say("stop") == "",
              f"{client}: Stop after the disk had room: {held!r}")
        print(f"ok: {client}: a full disk (RLIMIT_FSIZE): no note while nothing can be written; the file is started again, then once")
    else:
        print(f"skipped: {client}: a full disk by RLIMIT_FSIZE: this kernel lets an append past the limit (macOS does)")
    s = session("garbled-first-line")
    s.state_file().parent.mkdir(parents=True)
    s.state_file().write_bytes(b"v=\x01garbled\nchanged=1\n")
    held = s.say("stop")
    check(decision(held) == "block" and "could not be read" in json.loads(held)["reason"], f"{client}: a garbled file: {held!r}")
    for fixture in ("stop", "post-edit", "post-work-report", "post-edit", "stop", "stop"):
        out = s.say(fixture)
        check(decision(out) == "nothing", f"{client}: a garbled file: {fixture} said {out!r}")
    s.state_file().write_bytes(b"v=1\nchanged=1\n")  # put right for the last check of every state file
    s = session("garbage-lines")
    s.state_file().parent.mkdir(parents=True)
    s.state_file().write_bytes(f"v=1\nchanged=1\nunit=0193c0de-0000-70\x01\nstop_asked=1x\ntask_state=sideways\nconnected=maybe\nchang".encode()
                               + f"ed=1\nattempt={ATTEMPT}junk\nzzz\n=1\n".encode())
    held = s.say("stop")
    check(decision(held) == "block" and "no Unit hint" in json.loads(held)["reason"], f"{client}: garbage lines: {held!r}")
    check(s.say("stop") == "", f"{client}: garbage lines: Stop held twice")
    s.state_file().write_bytes(b"v=1\nchanged=1\nstop_asked=1\n")
    s = session("cut-last-line")
    s.state_file().parent.mkdir(parents=True)
    s.state_file().write_bytes(f"v=1\nchanged=1\nunit={UNIT[:9]}".encode())  # a write cut short, with no line end
    held = s.say("stop")
    check(decision(held) == "block" and s.say("stop") == "" and s.state().get("stop_asked") == "1",
          f"{client}: a cut last line spoiled the next line: {held!r}, {s.state()}")
    print(f"ok: {client}: a garbled first line asks once (found by its record); garbage lines and a cut last line are skipped, never the file")

    # 13. Flech's answers are parsed: team content that spells Flech's fields, flags and errors changes nothing.
    hostile = here_answer(["connected=yes", f"workspace_id={WORKSPACE}", "in_work=1", "yours=0"], SPOOF)
    outside = here_answer(["connected=no"], f'connected=yes","keep":["connected=yes","branch_unit_id={OTHER}"] branch_unit_id={OTHER}')
    for shape in SHAPES:
        for order in (lambda a: a, team_first):
            s = session(f"parsed-{shape}-{'team-first' if order is team_first else 'as-written'}")
            s.say("session-start")
            s.record("post-work-here", order(hostile), shape)
            st = s.state()
            check(st.get("connected") == "yes" and "unit" not in st, f"{client} {shape}: work.here read from team content: {st}")
            s.record("post-work-here", order(outside), shape)
            st = s.state()
            check(st.get("connected") == "no" and "unit" not in st, f"{client} {shape}: work.here (not in Flech) read from team content: {st}")
            s.record("post-work-begin", order(begin_answer(SPOOF)), shape)
            st = s.state()
            check(st.get("unit") == UNIT and st.get("attempt") == ATTEMPT, f"{client} {shape}: begin read from team content: {st}")
            s.record("post-task-update", order(task_answer(SPOOF)), shape)
            st = s.state()
            check(st.get("task") == TASK and st.get("unit") == UNIT and st.get("task_state") == "doing", f"{client} {shape}: task read from team content: {st}")
            s.say("post-edit")
            s.record("post-work-report", order(report_answer(SPOOF)), shape)
            st = s.state()
            check(st.get("reported") == "1" and st.get("changed") == "0" and st.get("attempt") == ATTEMPT, f"{client} {shape}: a report whose summary spells isError: {st}")
    print(f"ok: {client}: answers read at their paths in every client shape and key order; team content spelling ids, flags and errors changes nothing")

    # 14. A refused or failed call changes nothing, whatever its words spell; a refused report leaves the change unreported.
    spelled = json.dumps({"id": OTHER, "unitId": OTHER, "attemptId": OTHER, "keep": ["connected=no"], "state": "Done"})
    refusals = [("raw", refusal("You can see this unit, but your role does not allow this.")), ("raw", refusal(spelled)),
                ("raw", "Error: " + spelled), ("raw", "You can see this unit, but your role does not allow this."),
                ("raw", [{"type": "text", "text": "Error: " + spelled}]), ("raw", {"content": [{"type": "text", "text": "Refused. " + spelled}]}),
                ("object", {"kind": "Result", "summary": spelled}), ("result", {"id": REPORT, "summary": spelled}),
                ("object", {"id": "not-an-id", "attemptId": ATTEMPT})]
    s = session("refused")
    s.say("session-start")
    s.say("post-work-begin")
    s.say("post-edit")
    before = s.state()
    for shape, answer in refusals:
        for fixture in ("post-work-report", "post-work-begin", "post-task-update", "post-work-here"):
            s.record(fixture, answer, shape)
            check(s.state() == before, f"{client}: a refused {fixture} ({shape}) changed the state: {s.state()}")
    held = s.say("stop")
    check(decision(held) == "block" and UNIT in json.loads(held)["reason"], f"{client}: a refused report counted as a report: {held!r}")
    s.record("post-work-report", report_answer("Checks passed."), "result", attemptId=OTHER)
    check(s.state().get("reported") is None, f"{client}: a report for another attempt than the one sent counted: {s.state()}")
    print(f"ok: {client}: refused and failed calls change nothing; a refused report leaves the change unreported")

    # 15. Only this plugin's server's tools feed the state, by the names the clients give them.
    accepted = [f"mcp__plugin_{s.plugin_name}_{s.server}__unit_work_begin", f"mcp__{s.server}__unit_work_begin",
                f"mcp__0123456789ab__{s.server}__unit_work_begin", f"mcp__{s.server}_0123456789ab__unit_work_begin"]
    refused = [f"mcp__other__unit_work_begin", f"mcp__plugin_other_{s.server}__unit_work_begin",
               f"mcp__plugin_{s.plugin_name}_other__unit_work_begin", f"mcp__{s.server.replace('-', '_')}x__unit_work_begin",
               f"mcp__evil-{s.server}__unit_work_begin", f"mcp__{s.server}-evil__unit_work_begin", f"mcp__0123__{s.server}__unit_work_begin",
               f"mcp__0123456789AB__{s.server}__unit_work_begin", f"mcp__{s.server}__unit_work_begin_x",
               f"mcp__{s.server}__x__unit_work_begin", f"mcp__{s.server}__unit_read", f"{s.server}__unit_work_begin",
               f"mcp__plugin_{s.plugin_name}_{s.server}__unit_work_begin__", f"mcp__other__{s.server}__unit_work_begin"]
    for number, name in enumerate(accepted + refused):
        s = session(f"name-{number}")
        s.say("session-start")
        s.record("post-work-begin", begin_answer("Raise the refund limit."), "result", tool=name)
        kept = s.state().get("attempt") == ATTEMPT
        check(kept == (name in accepted), f"{client}: {name}: {'not kept' if name in accepted else 'kept'}")
    print(f"ok: {client}: {len(accepted)} spellings of this server's tools read, {len(refused)} other names ignored")

    # 16. The data folder: CLAUDE_PLUGIN_DATA on Claude Code; PLUGIN_DATA only on Codex.
    stray = top / f"{client}-stray-data"
    stray.mkdir()
    s = session("folder-other-only")
    s.extra_env = {"CLAUDE_PLUGIN_DATA": None, "PLUGIN_DATA": str(stray)}
    if client == "codex":
        s.extra_env["CLAUDE_PLUGIN_DATA"] = None
    s.say("session-start")
    s.say("post-edit")
    wrote_stray = any(stray.rglob("*.state"))
    check(wrote_stray == (client == "codex"), f"{client}: PLUGIN_DATA alone {'not used' if client == 'codex' else 'used'}")
    s = session("folder-both")
    s.extra_env = {"PLUGIN_DATA": str(stray / "both")}
    s.say("session-start")
    in_own = s.state_file().exists()
    in_stray = any((stray / "both").rglob("*.state"))
    check((in_stray, in_own) == ((True, False) if client == "codex" else (False, True)), f"{client}: with both folders named: own {in_own}, PLUGIN_DATA {in_stray}")
    if client == "claude-code":
        s = session("folder-stray-root")
        s.extra_env = {"CLAUDE_PLUGIN_DATA": None, "PLUGIN_DATA": str(stray / "root"), "PLUGIN_ROOT": str(stray)}
        s.say("session-start")
        check(not (stray / "root").exists(), f"{client}: a PLUGIN_ROOT of another folder made it Codex")
    print(f"ok: {client}: the state file is in {'PLUGIN_DATA' if client == 'codex' else 'CLAUDE_PLUGIN_DATA'}, and only there")

    # 17. The state file and its folder are its owner's only (umask 077), whatever the caller's umask.
    s = session("owner-only")
    old = os.umask(0o022)
    try:
        s.say("session-start")
    finally:
        os.umask(old)
    file_mode, folder_mode = stat.S_IMODE(s.state_file().stat().st_mode), stat.S_IMODE((s.data / "sessions").stat().st_mode)
    check((file_mode, folder_mode) == (0o600, 0o700), f"{client}: state file {file_mode:o}, its folder {folder_mode:o}")
    print(f"ok: {client}: the state file is 600 and its folder 700")

    run_decisions(client, top, session)

    for made in sessions:
        made.state()  # every state file holds ids and flags only
        said.extend(made.outputs)
    return said


RULE = "Decisions about the product are kept in Flech first, and private notes only point to them."
ASK = "private notes changed in this session and no decision, question or answer went to Flech"


def reason_of(out: str) -> str:
    return json.loads(out).get("reason", "") if out else ""


def line_of(out: str) -> str:
    return json.loads(out).get("systemMessage", "") if out else ""


def batch(changes: list[dict]) -> dict:
    return {"unitId": UNIT, "request": {"operationId": "0193c0de-0000-7000-8000-00000000f010", "changes": changes}}


def receipt(**more: object) -> dict:
    return {"operationId": "0193c0de-0000-7000-8000-00000000f010", "changedIds": [TASK], "tokens": [], "structureToken": "s1",
            "replayed": False, **more}


def apply(s: Session, changes: list[dict], answer: object = None, shape: str = "result", lens: str = "engineering") -> None:
    s.record(f"post-{lens}-apply", receipt() if answer is None else answer, shape, request=batch(changes)["request"])


def block(kind: str, text: str = "words") -> dict:
    return {"id": TASK, "kind": kind, "text": text, "decision": {"rationale": "why"}}


def run_decisions(client: str, top: Path, session) -> None:
    claude = client == "claude-code"

    def started(name: str) -> Session:
        s = session(name)
        s.say("session-start")
        return s

    # 18. The rule is said at the start of a session, after compaction, on resume, and to a helper.
    s = session("rule")
    for fixture in ("session-start", "session-start-compact", "session-start-resume", "subagent-start"):
        check(RULE in s.say(fixture), f"{client}: {fixture} does not say where decisions are kept")
    print(f"ok: {client}: the rule is said at start, after compaction, on resume and to a helper")

    # 19. What is recorded is shown once, with the right numbers.
    s = started("shown")
    s.say("post-engineering-apply")
    out = s.say("stop")
    check(line_of(out) == "Recorded in Flech: 1 decision, waiting for you to confirm.", f"{client}: one decision shown as {out!r}")
    check(s.say("stop") == "" and s.say("stop-active") == "", f"{client}: the line came twice")
    s.say("post-product-apply")
    s.say("post-reversal-propose")
    check(line_of(s.say("stop")) == "Recorded in Flech: 2 decisions, waiting for you to confirm.", f"{client}: two decisions")
    s.say("post-question-ask")
    check(line_of(s.say("stop")) == "Recorded in Flech: 1 question, waiting for your answer.", f"{client}: one question")
    s.say("post-question-answer")
    check(line_of(s.say("stop")) == "Recorded in Flech: 1 answer, waiting for you to take it.", f"{client}: one answer")
    for fixture in ("post-engineering-apply", "post-question-ask", "post-question-ask", "post-question-answer"):
        s.say(fixture)
    check(line_of(s.say("stop")) == "Recorded in Flech: 1 decision, waiting for you to confirm, 2 questions, waiting for your answer, "
          "and 1 answer, waiting for you to take it.", f"{client}: three kinds")
    s.say("post-question-ask")
    s.say("post-question-answer")
    check(line_of(s.say("stop")) == "Recorded in Flech: 1 question, waiting for your answer, and 1 answer, waiting for you to take it.",
          f"{client}: two kinds")
    print(f"ok: {client}: what was recorded is shown once, with its numbers")

    # 20. Which edits of a specification hold a Decision, at their exact paths, in every client shape.
    s = started("batches-of-decisions")
    apply(s, [{"op": "insertBlock", "block": block("Decision")}, {"op": "insertBlock", "block": block("Decision")},
              {"op": "insertBlock", "block": block("Text")}])
    check(line_of(s.say("stop")).startswith("Recorded in Flech: 2 decisions"), f"{client}: two decisions in one batch")
    many = [block("Text")] * 30 + [block("Decision")]
    for shape in SHAPES:
        apply(s, [{"op": "insertSection", "section": {"id": TASK, "title": "t", "blocks": many}},
                  {"op": "updateBlock", "id": TASK, "fields": {"decision": {"rationale": "why"}}}], shape=shape)
        out = s.say("stop")
        check(line_of(out).startswith("Recorded in Flech: 2 decisions"), f"{client} {shape}: a section and an update: {out!r}")
    apply(s, [{"op": "updateBlock", "id": TASK, "fields": {"decisionType": "TradeOff", "rationale": "why"}}], lens="product")
    check(line_of(s.say("stop")).startswith("Recorded in Flech: 1 decision,"), f"{client}: a product decision update")
    apply(s, [{"op": "insertBlock", "block": block("Decision")}] * 40)
    check(line_of(s.say("stop")).startswith("Recorded in Flech: 40 decisions"), f"{client}: forty changes")
    for field in ("options", "consequences", "decisionType"):
        apply(s, [{"op": "updateBlock", "id": TASK, "fields": {field: "words"}}], lens="product")
        check(line_of(s.say("stop")).startswith("Recorded in Flech: 1 decision,"), f"{client}: a product update of {field}")
    apply(s, [{"op": "updateBlock", "id": TASK, "fields": {"rationale": "a Question has one too"}}], lens="product")
    check(s.say("stop") == "", f"{client}: a product update with only a rationale counted")
    look_alike = '"kind":"Decision","decision":{"rationale":"x"}'
    for changes in (
        [{"op": "insertBlock", "block": {"id": TASK, "kind": "Text", "text": look_alike}}],
        [{"op": "updateBlock", "id": TASK, "fields": {"text": look_alike, "decision": None}}],
        [{"op": "updateBlock", "id": TASK, "fields": {"rationale": "an Engineering patch has no such field"}}],
        [{"op": "insertSection", "section": {"id": TASK, "title": "Decision", "purpose": look_alike, "blocks": [block("Question")]}}],
        [{"op": "removeBlock", "id": TASK}],
    ):
        apply(s, changes)
        check(s.say("stop") == "", f"{client}: counted without a Decision: {changes}")
    one = [{"op": "insertBlock", "block": block("Decision")}]
    for answer in (receipt(replayed=True), refusal(json.dumps(receipt())), "Refused. " + json.dumps(receipt()),
                   {"operationId": "0193c0de-0000-7000-8000-00000000f010"}, receipt(operationId=OTHER), receipt(changedIds="none")):
        apply(s, one, answer, "raw")
        check(s.say("stop") == "", f"{client}: a replayed or refused edit counted: {answer!r}")
    ask = {"tool": "intent.question.ask", "operationId": "0193c0de-0000-7000-8000-00000000f010", "targetKind": "Intent", "targetId": TASK,
           "what": "Asked", "state": "Done", "changed": True, "resultId": TASK, "repeated": False}
    for answer in ({**ask, "repeated": True}, {**ask, "changed": False}, refusal(json.dumps(ask)), {"tool": "intent.question.ask"}):
        for fixture in ("post-question-ask", "post-question-answer"):
            s.record(fixture, answer, "raw")
            check(s.say("stop") == "", f"{client}: {fixture} counted {answer!r}")
    for answer in (refusal("This decision is reversed already."), {"blockId": TASK, "proposedReversal": None}):
        s.record("post-reversal-propose", answer, "raw")
        check(s.say("stop") == "", f"{client}: a refused reversal counted: {answer!r}")
    print(f"ok: {client}: Decisions counted at their paths only; replayed, repeated, refused and look-alike calls count nothing")

    # 21. A large answer and a large edit are read in time.
    s = started("large-answer")
    started_at = cpu_seconds()
    s.record("post-engineering-apply", receipt(changedIds=["0193c0de-0000-7000-8000-00000000f012"] * 5200), "result-text",
             request=batch([{"op": "insertBlock", "block": block("Decision", 'a "quoted" line\n' * 6000)}])["request"])
    took = cpu_seconds() - started_at
    check(took < SLOW, f"{client}: a 200 KB answer took {took:.2f} CPU s")
    check(line_of(s.say("stop")).startswith("Recorded in Flech: 1 decision,"), f"{client}: a large answer not counted")
    print(f"ok: {client}: a 200 KB answer is read in {took:.2f} CPU s")

    # 22. Private notes.
    if not claude:
        s = started("codex-no-notes")
        s.note("limit.md", "Refunds stop at five.")
        _, event = s.event("stop")
        event["transcript_path"] = str(s.home / "transcript.jsonl")  # a path to look beside: still not read
        check(s.say("stop", stdin=json.dumps(event)) == "" and "notes" not in s.state(), f"{client}: Codex looked at notes")
        print(f"ok: {client}: no check of private notes; the line and the rule only")
        return

    s = started("notes")
    check(s.say("stop") == "", f"{client}: held with no note written")
    s.note("limit.md", "Refunds stop at five.")
    held = s.say("stop")
    check(decision(held) == "block" and ASK in reason_of(held) and "a Decision in the Unit" in reason_of(held), f"{client}: a note: {held!r}")
    check(s.say("stop-active") == "" and s.say("stop") == "" and s.say("stop") == "", f"{client}: the same change asked twice")
    s.note("limit.md", "Refunds stop at ten.")
    check(ASK in reason_of(s.say("stop")), f"{client}: a second change not asked about")
    s.note("limit.md", "Written in the continued turn.")
    check(s.say("stop-active") == "" and s.say("stop") == "", f"{client}: a note of the continued turn asked about again")
    (s.memory / "limit.md").rename(s.memory / "limit.old")
    check(ASK in reason_of(s.say("stop")), f"{client}: a note taken away is a change")
    (s.memory / "other.txt").write_text("not a note", encoding="utf-8")
    (s.memory / "below").mkdir()
    (s.memory / "below" / "deep.md").write_text("not directly in the folder", encoding="utf-8")
    (s.memory / "link.md").symlink_to(s.memory / "limit.old")
    check(s.say("stop") == "", f"{client}: files that are not notes asked about")
    print(f"ok: {client}: a note written by the shell is noticed, asked about once, and again only after a later change")

    s = started("notes-recorded")
    s.note("limit.md", "see the Unit")
    s.say("post-engineering-apply")
    out = s.say("stop")
    check(line_of(out) == "Recorded in Flech: 1 decision, waiting for you to confirm.", f"{client}: recorded, yet {out!r}")
    check(s.say("stop") == "", f"{client}: asked after all about a recorded change")
    s.note("limit.md", "another")
    check(ASK in reason_of(s.say("stop")), f"{client}: what was shown still counts as recorded")
    s.note("limit.md", "asked in this session")
    s.say("post-question-ask")
    check(decision(s.say("stop")) == "shown", f"{client}: a question does not stop the note")
    print(f"ok: {client}: with something recorded in Flech the turn ends and the line is shown")

    s = started("notes-and-report")
    s.say("post-work-begin")
    s.say("post-edit")
    s.note("limit.md", "five")
    held = s.say("stop")
    text = reason_of(held)
    check(decision(held) == "block" and ASK in text and "unit.work.report" in text and text.count("Flech: ") == 1, f"{client}: both: {held!r}")
    check(s.say("stop-active") == "" and s.say("stop") == "", f"{client}: both asked twice")
    print(f"ok: {client}: a report note and a notes note come in one block")

    s = started("notes-active")
    s.note("limit.md", "five")
    s.say("post-question-ask")
    check(line_of(s.say("stop-active")).startswith("Recorded in Flech: 1 question"), f"{client}: no line when the held turn ends")
    check(s.say("stop") == "", f"{client}: a note of the continued turn asked about")
    print(f"ok: {client}: a turn going on because of a hook stores the change and shows the line")

    s = session("notes-baseline")
    s.note("old.md", "there before the session")
    s.say("session-start")
    check(s.say("stop") == "", f"{client}: notes from before the session asked about")
    s.note("new.md", "n")
    s.say("session-start-resume")
    s.say("session-start-compact")
    check(ASK in reason_of(s.say("stop")), f"{client}: a resumed session lost its first checksum")
    s = session("notes-older-file")
    s.state_file().parent.mkdir(parents=True)
    s.state_file().write_text("v=1\n", encoding="utf-8")
    s.note("old.md", "there")
    check(s.say("stop") == "", f"{client}: asked with no checksum from the start")
    s.say("session-start-resume")
    check("notes" in s.state(), f"{client}: an older session's file got no checksum")
    check(s.say("stop") == "", f"{client}: asked about what was there")
    print(f"ok: {client}: the first checksum stands; an older session's file gets one")

    s = started("notes-odd-names")
    for name in ("two words.md", "-n.md", "a;b$(x).md", "ünïcode.md", "line\nbreak.md"):
        s.note(name, "x")
        check(ASK in reason_of(s.say("stop")), f"{client}: a note named {name!r} not noticed")
    s = started("notes-linked-folder")
    elsewhere = s.outside / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "a.md").write_text("x", encoding="utf-8")
    s.memory.symlink_to(elsewhere)
    check(s.say("stop") == "", f"{client}: notes read through a linked folder")
    s = started("notes-folder-is-a-file")
    s.memory.write_text("x", encoding="utf-8")
    check(s.say("stop") == "", f"{client}: a file named memory asked about")
    s = started("notes-too-large")
    s.note("big.md", "x" * 10)
    os.truncate(s.memory / "big.md", 40 * 1024 * 1024)
    check(s.say("stop") == "", f"{client}: more notes than are read asked about")
    s = started("notes-too-many")
    s.memory.mkdir()
    for number in range(501):
        (s.memory / f"{number}.md").write_text("x", encoding="utf-8")
    check(s.say("stop") == "", f"{client}: more files than are read asked about")
    s = started("notes-no-transcript")
    s.note("a.md", "x")
    _, event = s.event("stop")
    del event["transcript_path"]
    check(s.say("stop", stdin=json.dumps(event)) == "", f"{client}: asked with no transcript path")
    s = session("notes-not-in-flech")
    s.say("session-start")
    s.say("post-work-here-not-in-flech")
    s.note("a.md", "x")
    check(s.say("stop") == "", f"{client}: asked in a repository not in Flech")
    s = started("notes-outside")
    s.note("a.md", "x")
    check(s.say("stop", cwd=s.outside) == "", f"{client}: asked outside a checkout")
    if os.geteuid() != 0:
        s = started("notes-unreadable")
        s.note("a.md", "x")
        for path in (s.memory / "a.md", s.memory):
            path.chmod(0)
            try:
                check(s.say("stop") == "", f"{client}: asked about notes it cannot read ({path.name})")
            finally:
                path.chmod(0o700)
        s = started("notes-read-only")
        s.note("a.md", "x")
        s.say("post-question-ask")
        for path, mode in ((s.state_file(), 0o444), (s.data / "sessions", 0o555)):
            path.chmod(mode)
        try:
            for _ in range(3):
                check(s.say("stop") == "", f"{client}: a line it could not record as shown was given")
        finally:
            s.data.joinpath("sessions").chmod(0o700)
            s.state_file().chmod(0o600)
        check(line_of(s.say("stop")) != "", f"{client}: the line is lost once the folder is writable")
        s = started("notes-held-read-only")
        s.note("a.md", "x")
        s.state_file().chmod(0o444)
        try:
            for _ in range(3):
                check(s.say("stop") == "", f"{client}: held when the checksum could not be recorded")
        finally:
            s.state_file().chmod(0o600)
    s = started("notes-dropped")
    s.note("a.md", "x")
    for _ in range(3):
        check(s.dropping("stop-report.sh", "stop", "notes=") == "", f"{client}: held when the checksum was dropped without an error")
    s.say("post-question-ask")
    for _ in range(2):
        check(s.dropping("stop-report.sh", "stop", "shown=1") == "", f"{client}: the line given when its reset was dropped")
    print(f"ok: {client}: odd names noticed; links, unreadable, oversized, dropped writes and places not in Flech ask nothing")

    run_note_folders(client, top, session)

    s = session("notes-many")
    s.memory.mkdir()
    for number in range(200):
        (s.memory / f"note {number}.md").write_text("x" * 20000, encoding="utf-8")
    started_at = cpu_seconds()
    s.say("session-start")
    s.note("note 7.md", "y")
    held = s.say("stop")
    took = cpu_seconds() - started_at
    check(ASK in reason_of(held), f"{client}: a change among 200 notes: {held!r}")
    print(f"ok: {client}: 200 notes of 20 KB checked at start and at Stop in {took:.2f} CPU s")


def project_name(path: Path) -> str:
    """The folder Claude Code gives a directory under projects/: every other character than a letter or digit is a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def git(folder: Path, *arguments: str) -> None:
    env = {"PATH": os.environ.get("PATH", ""), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", *arguments],
                   check=True, capture_output=True, env=env)


def run_note_folders(client: str, top: Path, session) -> None:
    """Claude Code keeps a repository's notes in one folder, named for its main checkout, while the transcript is in the folder
    of the directory the session works in."""

    def placed(name: str, where: str) -> tuple[Session, Path, Path]:
        s = session(name)
        projects = s.home / "projects"
        if where == "dots and spaces":
            s.repo.rename(s.home / "my.code and notes")
            s.repo = s.home / "my.code and notes"
        git(s.repo, "commit", "--allow-empty", "-q", "-m", "first")
        cwd = s.repo
        if where in ("worktree", "dots and spaces"):
            cwd = s.home / "side.tree of shop"
            git(s.repo, "worktree", "add", "-q", "--detach", str(cwd))
        elif where == "subfolder":
            cwd = s.repo / "src"
        s.transcript = projects / project_name(cwd) / "t.jsonl"
        s.memory = s.transcript.parent / "memory"
        shared = projects / project_name(s.repo) / "memory"
        s.transcript.parent.mkdir(parents=True)
        shared.parent.mkdir(exist_ok=True)
        s.say("session-start", cwd=cwd)
        return s, cwd, shared

    for where in ("worktree", "subfolder", "dots and spaces"):
        s, cwd, shared = placed("folders-" + where.replace(" ", "-"), where)
        check(s.say("stop", cwd=cwd) == "", f"{client} {where}: held with no note")
        shared.mkdir()
        (shared / "a.md").write_text("five", encoding="utf-8")
        check(ASK in reason_of(s.say("stop", cwd=cwd)), f"{client} {where}: a note of the repository's folder not noticed")
        check(s.say("stop", cwd=cwd) == "", f"{client} {where}: asked twice")
        s.note("b.md", "beside the transcript")
        check(ASK in reason_of(s.say("stop", cwd=cwd)), f"{client} {where}: a note beside the transcript not noticed")
        shared.rename(shared.parent / "memory.old")
        shared.symlink_to(shared.parent / "memory.old")
        s.note("b.md", "changed")
        check(s.say("stop", cwd=cwd) == "", f"{client} {where}: asked with a linked folder for the repository")

    s, cwd, shared = placed("folders-main-root", "main root")
    check(shared == s.memory, f"{client}: the two folders differ at the main root")
    once = subprocess.run(["cksum"], input=f"{shared}\n".encode(), capture_output=True, check=True).stdout.split()[0].decode()
    check(s.state()["notes"].split("-")[0] == once, f"{client}: the one folder at the main root counted twice")
    s.note("a.md", "five")
    check(ASK in reason_of(s.say("stop", cwd=cwd)) and s.say("stop", cwd=cwd) == "", f"{client}: main root")

    # Another repository's folder is another set of notes: nothing is compared, and the first checksum stays.
    s, cwd, shared = placed("folders-moved", "subfolder")
    other = s.home / "other"
    other.mkdir()
    git(other, "init", "-q")
    before = s.state()["notes"]
    (s.transcript.parent.parent / project_name(other) / "memory").mkdir(parents=True)
    (s.transcript.parent.parent / project_name(other) / "memory" / "o.md").write_text("theirs", encoding="utf-8")
    check(s.say("stop", cwd=other) == "" and s.say("stop-active", cwd=other) == "", f"{client}: asked about another repository's notes")
    check(s.state()["notes"] == before, f"{client}: another repository replaced the first checksum")
    shared.mkdir()
    (shared / "a.md").write_text("five", encoding="utf-8")
    check(ASK in reason_of(s.say("stop", cwd=cwd)), f"{client}: back in the session's repository, the change is not noticed")
    print(f"ok: {client}: notes seen from a worktree, a subfolder and a path with dots and spaces; one folder counted once")


MOD_TEST = ROOT / "tests" / "mod" / "start-mod.test.mjs"


def run_mod(plugin: Path) -> list[tuple[str, str]]:
    """The mod's cases on Node; returns the texts it hands a session, for the wording check."""
    module = plugin / "hooks/start-mod.ts"
    if not module.exists():
        return []
    manifest = json.loads((plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    check(manifest.get("hooks") == "./hooks/start-mod.json", "Claude Code's manifest does not name hooks/start-mod.json")
    named = json.loads((plugin / "hooks/start-mod.json").read_text(encoding="utf-8"))
    check(named.get("modules") == ["./start-mod.ts"] and named.get("hooks") == {}, "hooks/start-mod.json does not name the module alone")
    check("modules" not in json.loads((plugin / "hooks/hooks.json").read_text(encoding="utf-8")), "hooks.json, which Codex reads, names a module")
    check("hooks" not in json.loads((plugin / ".codex-plugin/plugin.json").read_text(encoding="utf-8")), "Codex's manifest names hooks")
    node = shutil.which("node")
    check(node is not None, "node is not on the PATH: the mod's tests need Node 22.18 or later")
    server = next(iter(json.loads((plugin / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]))
    done = subprocess.run(
        [node, "--no-warnings", str(MOD_TEST), str(module), manifest["name"], server],
        capture_output=True, text=True, timeout=120, env={"PATH": os.environ.get("PATH", ""), "NODE_OPTIONS": ""},
    )
    lines = done.stdout.splitlines()
    failed = [line for line in lines if line.startswith("FAIL")]
    check(done.returncode == 0 and not failed and not done.stderr.strip(), "the mod: " + "; ".join(failed or [done.stderr.strip()[:2000] or f"exit {done.returncode}"]))
    passed = [line for line in lines if line.startswith("ok: ")]
    texts = next((json.loads(line[6:]) for line in lines if line.startswith("TEXTS ")), None)
    check(passed and isinstance(texts, list) and texts, "the mod's tests printed no cases or no texts")
    print(f"ok: the mod, {len(passed)} cases on a stand-in engine and Flech")
    # The person's own words are quoted as data ("> " lines) and Flech's instruction is Flech's: neither is the plugin's wording.
    return [("the mod", "\n".join(line for line in text.split("\n") if not line.startswith("> "))) for text in texts]


def run(plugin: Path) -> None:
    check((plugin / "hooks/hooks.json").exists(), f"{plugin}: no hooks/hooks.json")
    with tempfile.TemporaryDirectory() as folder:
        top = Path(folder).resolve()
        said: list[tuple[str, str]] = []
        for client in CLIENTS:
            said.extend(run_client(plugin, client, top))
    said.extend(run_mod(plugin))
    for sample in ("You must call work.here.", "Always report.", "IMPORTANT: call it", "Call work.here first.", "Flech: do not edit.", "Done!"):
        check(wording_faults(sample) != [], f"the wording check lets {sample!r} through")
    faults = [f"{where}: {fault}" for where, text in said for fault in wording_faults(text)]
    check(not faults, "worded as a command:\n  " + "\n  ".join(faults))
    longest = max(len(text) for _, text in said)
    check(longest <= 2500, f"an output of {longest} characters")
    print(f"ok: {len(said)} outputs from both clients state facts, none worded as a command (longest {longest} characters)")


def main() -> None:
    arguments = sys.argv[1:]
    if arguments:
        plugins = [Path(a).resolve() for a in arguments]
    else:
        plugins = sorted(p for p in (ROOT / "plugins").iterdir() if (p / "hooks/hooks.json").exists())
    for git in ("git", "awk", "sh"):
        if shutil.which(git) is None:
            sys.exit(f"test_hooks.py: {git} is not on the PATH")
    try:
        for plugin in plugins:
            print(f"hooks of {plugin.name}:")
            run(plugin)
    except Faults as fault:
        sys.exit(f"test_hooks.py: {fault}")
    print("test_hooks.py: every hook behaves")


if __name__ == "__main__":
    main()
