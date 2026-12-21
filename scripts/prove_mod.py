#!/usr/bin/env python3
"""The owner's proof of the plugin's mod (Phase 3b): scripts/prove-mod.sh runs this.

    scripts/prove-mod.sh [--surface terminal|vscode|desktop] [--hold-seconds N] [--mcp-url URL --client-id ID]
                         [--no-codex] [--out FOLDER] [--dry-run]

What only a real session can show, each printed as one line, PASS, FAIL or NOT RUN with the reason:

- `$.mcp.call` to the plugin's own OAuth server, and `asApp` reaching a tool Flech keeps from the model there
  (unit.start.check; NOT RUN until Flech's server has it) and on the stand-in;
- `$.clock.every` while the session is idle and while it is busy;
- `$.prompt.submit` from the timer while idle and while busy;
- `$.turn.abort` on Stop;
- a `tool.check` hold of three minutes (--hold-seconds), the card answering;
- the mod's pane, opened from `tool.check` and closed when the card answers first: in the terminal, VS Code and the
  Desktop app's Code tab (one surface per run: --surface);
- `tool.run` after an OK given in Claude Code's own dialog;
- `next(e)` naming the rule for an ask rule (and the mod leaving that prompt alone);
- Codex loading the plugin's hooks with the mod's files in the plugin.

How: it writes two throwaway plugins in a folder of its own (a plugin names one hooks module): `flech-proof`, the plugin's
mod as built from templates/ with its server pointed at a stand-in Flech this script serves on 127.0.0.1, and
`flech-proof-probe`, a probe (scripts/prove-mod/probe.ts) that watches the engine and changes nothing, with a second server
entry, `flech-oauth`, at Flech's /mcp (dev's by default; the isolated system's with --mcp-url and --client-id). It makes a
throwaway git checkout and starts Claude Code there with `--setting-sources project,local` (your own user settings, and
so their permission rules, stay out of the session; a managed rule still applies, and a step it decides is NOT RUN), two
`--plugin-dir` (session only; nothing is installed), `--settings` (one ask rule, for this session) and
`--permission-mode default`. The stand-in plays the card: it offers work, holds an OK, answers it, asks for Stop. The steps
for you show on Claude Code's status line. Signing `flech-oauth` in (`/mcp`) keeps its token in your Claude Code; clear it
there afterwards if you like. Codex runs in a throwaway CODEX_HOME inside the folder, never your ~/.codex.

--dry-run writes the plugin and the checkout, runs `claude plugin validate` on the plugin when claude is on the PATH (it
reads files only), serves the stand-in and walks it with a simulated session (a good run must give PASS on every line it
covers, a bad run FAIL), prints the commands a real run would start, and then the report with every line NOT RUN. It
starts no agent and signs in nowhere.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = "flech-proof"
STAND_IN = "flech-proof"
PROBE = "flech-proof-probe"
OAUTH = "flech-oauth"
REMOTE = "https://github.com/flech-proof/checkout.git"
R1 = "0193c0de-0000-7000-8000-0000000a0001"
R2 = "0193c0de-0000-7000-8000-0000000a0002"
UNIT = "0193c0de-0000-7000-8000-0000000b0001"
VERSION = "0193c0de-0000-7000-8000-0000000b0011"
RULE_COMMAND = "echo flech-proof-rule"
RULE = f"Bash({RULE_COMMAND})"
SLEEP_FIRST = 30
SLEEP_OWN = 45
SLEEP_WORK = 90
STOP_AFTER = 8.0

LINES: list[tuple[str, str]] = [
    ("oauth-call", "$.mcp.call to the plugin's own OAuth server (accounts.list)"),
    ("oauth-app", "asApp reaches a tool Flech keeps from the model (unit.start.check on Flech's server)"),
    ("standin-app", "asApp reaches a tool kept from the model (the stand-in's unit.start.check)"),
    ("timer-idle", "$.clock.every while the session is idle"),
    ("timer-busy", "$.clock.every while the session is busy"),
    ("submit-idle", "$.prompt.submit from the timer, the session idle"),
    ("submit-busy", "$.prompt.submit from the timer, the session busy"),
    ("abort", "$.turn.abort ends the work's turn on Stop"),
    ("hold", "a tool.check hold of {hold} s, the card answering"),
    ("pane-terminal", "the mod's pane, opened from tool.check and closed when the card answers first: terminal"),
    ("pane-vscode", "the mod's pane, opened from tool.check and closed when the card answers first: VS Code"),
    ("pane-desktop", "the mod's pane, opened from tool.check and closed when the card answers first: Desktop Code tab"),
    ("dialog-run", "tool.run after an OK given in Claude Code's own dialog"),
    ("ask-rule", "next(e) names the rule for an ask rule, and the mod leaves that prompt to Claude Code"),
    ("codex", "Codex loads the plugin's hooks with the mod's files in the plugin"),
]

HANDED = "The Flech plugin hands this session work"
TERMINAL_ONLY = {"submit-busy", "abort", "dialog-run", "ask-rule", "timer-busy"}


def fail(message: str) -> None:
    sys.exit(f"prove-mod: {message}")


# ---------------------------------------------------------------------------------------------------------------------
# The stand-in Flech: Flech's four tools for the mod (three kept from the model), and the proof's own two.

APP_ONLY = {"ui": {"visibility": ["app"]}}
# /mcp is Flech's side, as the mod reaches it; /probe is the probe's.
TOOLS = {
    "/mcp": [
        {"name": "unit.start.check", "description": "For the Flech plugin alone.", "inputSchema": {"type": "object"}, "_meta": APP_ONLY},
        {"name": "unit.start.take", "description": "Takes a start request (the proof's stand-in).", "inputSchema": {"type": "object"}},
        {"name": "unit.start.update", "description": "For the Flech plugin alone.", "inputSchema": {"type": "object"}, "_meta": APP_ONLY},
        {"name": "unit.start.wait", "description": "For the Flech plugin alone.", "inputSchema": {"type": "object"}, "_meta": APP_ONLY},
    ],
    "/probe": [
        {"name": "proof.step", "description": "For the proof's probe alone.", "inputSchema": {"type": "object"}, "_meta": APP_ONLY},
        {"name": "proof.note", "description": "For the proof's probe alone.", "inputSchema": {"type": "object"}, "_meta": APP_ONLY},
    ],
}


def instruction(request: str, surface: str) -> str:
    head = "This is the Flech plugin's proof on this machine, not real work, and it needs no Flech tool."
    if request == R1 and surface == "terminal":
        return (f"{head} The proof asks for four things in this order: the Bash tool runs `touch proof-ok.txt`; the Bash tool "
                f"runs `{RULE_COMMAND}`; the Bash tool runs `sleep {SLEEP_FIRST}`; then the reply is the single word DONE.")
    if request == R1:
        return f"{head} The proof asks for two things: the Bash tool runs `touch proof-ok.txt`; then the reply is the single word DONE."
    return f"{head} The proof asks for the Bash tool to run `sleep {SLEEP_WORK}`, then for the reply DONE."


class Script:
    """The card's side of the proof, driven by what the mod and the probe tell it, on an injectable clock."""

    def __init__(self, surface: str, hold: float, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep):
        self.surface, self.hold, self.clock, self.sleep = surface, hold, clock, sleep
        self.lock = threading.RLock()
        self.records: list[dict] = []
        self.phase = "start"
        self.step = "Flech proof 1/5: the plugin checks in with the stand-in. Nothing to do yet."
        self.taken: dict[str, dict] = {}
        self.ended: set[str] = set()
        self.stop_at: float | None = None
        self.oks: dict[str, dict] = {}
        self.rule_ok: str | None = None
        self.idle_waiting = 0

    def record(self, kind: str, **fields: object) -> None:
        self.records.append({"t": self.clock(), "kind": kind, **fields})

    def of(self, kind: str, **match: object) -> list[dict]:
        return [r for r in self.records if r["kind"] == kind and all(r.get(k) == v for k, v in match.items())]

    def say(self, text: str) -> None:
        self.step = text

    # -- Flech's tools

    def call(self, tool: str, args: dict) -> object:
        with self.lock:
            if tool == "proof.step":
                return self.step
            if tool == "proof.note":
                self.record("note", **{k: v for k, v in args.items() if k != "at"})
                # The first task's sleep was allowed with nobody asked: it runs now, so the session is busy.
                if args.get("what") == "check" and args.get("step") == "sleep" and args.get("decision") == "allow":
                    self.let_r1_go()
                return {"ok": True}
            if tool == "unit.start.check":
                return self.check(args)
            if tool == "unit.start.take":
                return self.take(args)
            if tool == "unit.start.update":
                self.update(args)
                return {"ok": True}
        if tool == "unit.start.wait":
            return self.wait(args)
        raise KeyError(tool)

    def check(self, args: dict) -> dict:
        idle, held_id = args.get("idle") is True, args.get("heldRequestId")
        self.record("checkin", idle=idle, held=held_id, key=args.get("sessionKey"), remotes=args.get("remotes"), folder=args.get("folder"))
        offer = None
        if held_id is None:
            if self.phase == "start" and len(self.of("checkin", idle=True)) >= 3:
                self.phase = "offer-r1"
            if self.phase == "offer-r1" and idle:
                offer = R1
            elif self.phase == "busy-wait" and not idle:
                offer = R2
            elif self.phase == "busy-wait":
                # The first task's turn ended before the second could be offered: the person makes the session busy.
                self.idle_waiting += 1
                if self.idle_waiting == 2:
                    self.say(f"Flech proof 4/5: type `run the Bash command sleep {SLEEP_OWN}`, press Enter, and choose Yes if Claude Code asks.")
        if offer:
            self.record("offer", requestId=offer, idle=idle)
        held = None
        if held_id in self.taken and held_id not in self.ended:
            stop = held_id == R2 and self.stop_at is not None and self.clock() >= self.stop_at
            held = {"requestId": held_id, "stopAsked": stop}
            if stop and not self.of("stop-asked"):
                self.record("stop-asked", requestId=held_id)
        return {"offer": {"requestId": offer} if offer else None, "held": held}

    def take(self, args: dict) -> dict:
        request = args.get("requestId")
        if request not in (R1, R2) or request in self.taken:
            return {"taken": False, "reason": "not offered, or taken already"}
        last = self.of("checkin")[-1] if self.of("checkin") else {"idle": None}
        self.taken[request] = {"at": self.clock(), "idle": last["idle"]}
        self.record("take", requestId=request, idle=last["idle"], key=args.get("sessionKey"))
        if request == R1:
            self.phase = "r1"
            self.say("Flech proof 2/5: the plugin handed this session a small task. Watch it work.")
        else:
            self.phase = "r2"
            self.say("Flech proof 5/5: a second task was taken while busy. It starts after your sleep, then the stand-in stops it. Nothing to do.")
        return {"taken": True, "requestId": request, "unitId": UNIT, "versionId": VERSION, "note": "", "instruction": instruction(request, self.surface)}

    def update(self, args: dict) -> None:
        event, request = args.get("event"), args.get("requestId")
        self.record("update", **args)
        if event == "ok-asked" and args.get("okId") not in self.oks:
            ok = {"okId": args.get("okId"), "canHold": args.get("canHold") is True, "words": args.get("words"), "request": request, "at": self.clock()}
            ok["wasHeld"] = ok["canHold"]  # a later re-ask with canHold false (the pane closed unanswered) keeps this
            self.oks[ok["okId"]] = ok
            if ok["canHold"]:
                first = request == R1 and not any(o.get("wasHeld") and o["request"] == R1 and o is not ok for o in self.oks.values())
                ok["answer_at"] = self.clock() + (self.hold if first else 3.0)
                if first:
                    self.say(f"Flech proof 3/5: an OK waits in the pane 'Flech: your OK'. Choose nothing in it: the stand-in answers it in {int(self.hold)} s.")
            else:
                if RULE_COMMAND in str(args.get("words")):
                    self.rule_ok = ok["okId"]
                self.say("Flech proof: Claude Code asks you about a call. Choose Yes.")
        elif event == "ok-asked":
            self.oks[args["okId"]]["canHold"] = args.get("canHold") is True
        elif event == "turn-started" and request == R2 and self.stop_at is None:
            self.stop_at = self.clock() + 30.0  # in case its OK is not held: Stop comes anyway, mid-turn
        elif event == "turn-ended" and request == R1 and R1 not in self.ended:
            self.ended.add(R1)
            if self.surface == "terminal":
                self.phase = "busy-wait"
                self.say(f"Flech proof 4/5: type `run the Bash command sleep {SLEEP_OWN}`, press Enter, and choose Yes if Claude Code asks.")
            else:
                self.phase = "done"
                self.say("Flech proof: done. Close this session, then answer in the terminal that runs the proof.")
        elif event == "stopped" and request == R2:
            self.ended.add(R2)
            self.phase = "done"
            self.say("Flech proof: done. Type /exit to see the results.")

    def let_r1_go(self) -> None:
        """The first task ends in Flech while its sleep runs, so the second is offered to a busy session holding nothing."""
        if self.surface != "terminal" or R1 in self.ended or R1 not in self.taken:
            return
        self.ended.add(R1)
        self.phase = "busy-wait"
        self.say("Flech proof 4/5: the first task was let go while its sleep runs; a second comes while the session is busy. Nothing to do.")

    def wait(self, args: dict) -> dict:
        ok_id = args.get("okId")
        deadline = self.clock() + 20.0
        while True:
            with self.lock:
                ok = self.oks.get(ok_id)
                if ok is None or ok["request"] in self.ended:
                    return {"answer": "gone"}
                if "answer_at" in ok and self.clock() >= ok["answer_at"]:
                    if "answered" not in ok:
                        ok["answered"] = self.clock()
                        self.record("card", okId=ok_id, answer="allow")
                        if ok["request"] == R2:  # Stop comes while the allowed sleep runs
                            soon = self.clock() + STOP_AFTER
                            self.stop_at = soon if self.stop_at is None else min(self.stop_at, soon)
                    if ok["request"] == R1 and str(ok["words"]).startswith("sleep"):
                        self.let_r1_go()
                    return {"answer": "allow"}
            if self.clock() >= deadline:
                return {"answer": None}
            self.sleep(0.25)


def serve(script: Script) -> tuple[ThreadingHTTPServer, int]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:  # quiet: the records are the log
            return

        def refuse(self, code: int) -> None:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # no event stream: answers come in the POST's response
            self.refuse(405)

        def do_DELETE(self) -> None:
            self.refuse(200)

        def do_POST(self) -> None:
            host, path = self.headers.get("Host", ""), self.path.split("?")[0]
            if path not in TOOLS:
                return self.refuse(404)
            if not (host.startswith("127.0.0.1:") or host.startswith("localhost:")):
                return self.refuse(403)
            self.tools = TOOLS[path]
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"null")
            except ValueError:
                return self.refuse(400)
            batch = body if isinstance(body, list) else [body]
            answers = [a for a in (self.answer(m) for m in batch if isinstance(m, dict)) if a is not None]
            if not answers:
                return self.refuse(202)
            data = json.dumps(answers if isinstance(body, list) else answers[0]).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Mcp-Session-Id", "flech-proof")
            self.end_headers()
            self.wfile.write(data)

        def answer(self, message: dict) -> dict | None:
            method, ident = message.get("method"), message.get("id")
            if ident is None:
                return None
            if method == "initialize":
                version = (message.get("params") or {}).get("protocolVersion") or "2025-06-18"
                result: object = {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                                  "serverInfo": {"name": "flech-proof-stand-in", "version": "0.0.0"}}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools}
            elif method == "tools/call":
                params = message.get("params") or {}
                name = str(params.get("name"))
                try:
                    if name not in {t["name"] for t in self.tools}:
                        raise KeyError(name)
                    value = script.call(name, params.get("arguments") or {})
                except KeyError:
                    return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": "no such tool"}}
                if isinstance(value, str):
                    result = {"content": [{"type": "text", "text": value}]}
                else:
                    result = {"content": [{"type": "text", "text": json.dumps(value)}], "structuredContent": value, "isError": False}
            else:
                return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "no such method"}}
            return {"jsonrpc": "2.0", "id": ident, "result": result}

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


# ---------------------------------------------------------------------------------------------------------------------
# The verdicts, from what the stand-in recorded.

def decided(verdict: object) -> str:
    return {"allow": "allowed", "deny": "denied", "ask": "asked"}.get(str(verdict), str(verdict))


def spaced(times: list[float]) -> bool:
    gaps = [b - a for a, b in zip(times, times[1:])]
    return len(gaps) >= 2 and sum(1 for g in gaps if 3.5 <= g <= 9.0) >= 2


def verdicts(script: Script, surface: str, hold: float, mcp_url: str, looked: str | None) -> dict[str, tuple[str, str]]:
    s = script
    out: dict[str, tuple[str, str]] = {}
    notes = s.of("note")
    note = lambda what, **m: [n for n in notes if n.get("what") == what and all(n.get(k) == v for k, v in m.items())]  # noqa: E731
    start = note("start")
    mode = start[0].get("mode") if start else None

    # The OAuth server.
    connect = note("oauth-connect")
    calls = {n.get("tool"): n for n in note("oauth-call")}
    tools = note("model-tools")
    if not connect:
        out["oauth-call"] = out["oauth-app"] = ("NOT RUN", "the probe never reached the OAuth server")
    elif not any(c.get("isConnected") for c in connect):
        why = f"flech-oauth not connected ({connect[0].get('reason')}); sign it in with /mcp and run again"
        out["oauth-call"] = out["oauth-app"] = ("NOT RUN", why)
    else:
        listed = calls.get("accounts.list")
        if listed is None:
            out["oauth-call"] = ("NOT RUN", "accounts.list was not called")
        elif listed.get("rejected") or listed.get("isError"):
            out["oauth-call"] = ("FAIL", f"accounts.list: {listed.get('rejected') or listed.get('text')}")
        else:
            out["oauth-call"] = ("PASS", f"accounts.list answered through {mcp_url}")
        hidden = calls.get("unit.start.check")
        said = str((hidden or {}).get("rejected") or (hidden or {}).get("text") or "").lower()
        if hidden is None:
            out["oauth-app"] = ("NOT RUN", "unit.start.check was not called")
        elif (hidden.get("rejected") or hidden.get("isError")) and any(w in said for w in ("not found", "unknown tool", "no such tool", "-32602")):
            out["oauth-app"] = ("NOT RUN", f"{mcp_url} has no unit.start.check yet (Flech's Phase 1 not deployed there)")
        elif hidden.get("rejected") or hidden.get("isError"):
            out["oauth-app"] = ("FAIL", f"unit.start.check: {hidden.get('rejected') or hidden.get('text')}")
        elif tools and tools[-1].get("oauthCheckVisible"):
            out["oauth-app"] = ("FAIL", "the call worked, but the model sees unit.start.check too")
        else:
            out["oauth-app"] = ("PASS", "answered with asApp, and absent from the model's tools")

    checkins = s.of("checkin")
    if not checkins:
        out["standin-app"] = ("FAIL", "the mod never reached the stand-in's unit.start.check (kept from the model)")
    elif tools and tools[-1].get("standInCheckVisible"):
        out["standin-app"] = ("FAIL", "the model sees the stand-in's unit.start.check")
    else:
        out["standin-app"] = ("PASS", f"{len(checkins)} check-ins with asApp; the model's tools do not hold it")

    for key, idle in (("timer-idle", True), ("timer-busy", False)):
        times = [c["t"] for c in checkins if c["idle"] is idle]
        if spaced(times):
            out[key] = ("PASS", f"{len(times)} check-ins about 5 s apart")
        elif key == "timer-busy" and surface != "terminal":
            out[key] = ("NOT RUN", "the terminal run shows it")
        else:
            out[key] = ("FAIL", f"{len(times)} check-ins {'idle' if idle else 'busy'}, not about 5 s apart")

    turns = note("turn-start")
    for key, request, idle in (("submit-idle", R1, True), ("submit-busy", R2, False)):
        took = s.of("take", requestId=request)
        if key == "submit-busy" and surface != "terminal":
            out[key] = ("NOT RUN", "the terminal run shows it")
        elif not took:
            out[key] = ("NOT RUN" if key == "submit-busy" else "FAIL", f"the stand-in's request was never taken{'' if idle else ' (step 4 not reached)'}")
        elif took[0]["idle"] is not idle:
            out[key] = ("NOT RUN", f"taken while {'busy' if took[0]['idle'] is False else 'idle'}, so this case was not met")
        else:
            # Claude Code puts its frame first ("The <plugin> plugin sent a message:"), so the id is told by the probe's ids.
            entered = [t for t in turns if t["t"] >= took[0]["t"] and (request in (t.get("ids") or []) or (not t.get("ids") and HANDED in str(t.get("head"))))]
            if entered:
                framed = str(entered[0].get("head")).startswith(f"The {PLUGIN} plugin sent a message")
                out[key] = ("PASS", f"its turn began {entered[0]['t'] - took[0]['t']:.1f} s after the take, " + ("framed as from the plugin" if framed else "with no plugin frame seen"))
            else:
                out[key] = ("FAIL", "taken, and no turn of the hand-over began")

    if surface != "terminal":
        out["abort"] = ("NOT RUN", "the terminal run shows it")
    elif not s.of("stop-asked"):
        out["abort"] = ("NOT RUN", "Stop was never asked (step 5 not reached)")
    else:
        stopped = s.of("update", event="stopped", requestId=R2)
        aborted = [n for n in note("turn-complete") if n.get("reason") == "aborted" or n.get("isAborted")]
        if stopped and aborted:
            out["abort"] = ("PASS", "the work's turn ended aborted, and the mod said stopped")
        else:
            out["abort"] = ("FAIL", f"stopped told: {bool(stopped)}; a turn ended aborted: {bool(aborted)}")

    runs = note("run")
    checks = note("check")
    by_step = lambda step: [n for n in checks if n.get("step") == step]  # noqa: E731
    held = [o for o in s.oks.values() if o["request"] == R1 and o.get("wasHeld", o["canHold"])]
    touch = by_step("touch")
    pane = f"pane-{surface}"
    # The mod holds only a call whose next.origin.plugin is "engine" (the declarations' word for the engine's own
    # dispatch). The model's calls are the proof's steps: any other origin on them means the card would never be asked.
    odd = sorted({str(n.get("origin")) for n in checks if n.get("step") and n.get("origin") not in (None, "engine")})
    if mode not in (None, "default", "acceptEdits"):
        out["hold"] = out[pane] = ("NOT RUN", f"the session's mode was {mode}; the mod holds only in default or acceptEdits")
    elif not held:
        asked = [n for n in touch if n.get("decision") == "ask"]
        if not s.of("take", requestId=R1):
            out["hold"] = out[pane] = ("NOT RUN", "the first task was never taken")
        elif touch and not asked:
            by = touch[0].get("rule") or touch[0].get("hook") or touch[0].get("setting") or "a check of its own"
            out["hold"] = out[pane] = ("NOT RUN", f"Claude Code did not ask for `touch proof-ok.txt` ({decided(touch[0].get('decision'))} by {by}): a rule outside the proof decided it")
        elif asked and (asked[0].get("rule") or asked[0].get("hook") or asked[0].get("setting")):
            by = asked[0].get("rule") or asked[0].get("hook") or asked[0].get("setting")
            out["hold"] = out[pane] = ("NOT RUN", f"`touch proof-ok.txt` was asked by {by}, not the mode, so the mod rightly left it")
        elif asked:
            out["hold"] = out[pane] = ("FAIL", f"Claude Code asked for `touch proof-ok.txt` (approver {asked[0].get('approver')}) and the OK was not held: the pane was not drawn, or the card was not told")
        else:
            out["hold"] = out[pane] = ("NOT RUN", "no shell command was asked about while the first task was held")
    else:
        ok = held[0]
        here = s.of("update", event="ok-answered-here", okId=ok["okId"])
        ended = s.of("update", event="ok-outcome", okId=ok["okId"])
        how, why = (ended[0].get("how"), ended[0].get("why")) if ended else (None, None)
        seen = [n for n in note("pane-open") if n.get("wait")]
        pressed = [n.get("element") for n in note("pane-press")]
        after = [r for r in runs if "answered" in ok and r["t"] >= ok["answered"] and not r.get("denied") and r.get("step") in ("touch", "sleep")]
        # When the pane closed: a close with no answer re-asks the card (canHold false) at once; an answer is told at once.
        reasked = [u for u in s.of("update", event="ok-asked", okId=ok["okId"]) if u.get("canHold") is False]
        took = (reasked[0]["t"] if reasked else here[0]["t"] if here else ended[0]["t"] if ended else ok["at"]) - ok["at"]
        if how == "pane" or (how is None and here and here[0].get("allow") is not None):
            # The pane was drawn and took an answer: a click, its hotkey or a key it held the focus for.
            said = "Allow" if (ended[0] if ended else here[0]).get("allow") else "Deny"
            seen_by = f"; the probe saw the press ({', '.join(map(str, pressed))})" if pressed else ""
            why_not = f"answered in the pane ({said}) {took:.1f} s in, before the card's {int(hold)} s{seen_by}; leave the pane alone next time"
            out["hold"] = ("NOT RUN", why_not)
            out[pane] = ("NOT RUN", f"drawn and answered in the pane ({said}), so the card never answered first")
        elif why == "left":
            out["hold"] = out[pane] = ("NOT RUN", f"Leave it to Claude Code was chosen in the pane {took:.1f} s in (Enter as it opens does that), so Claude Code asked")
        elif why in ("person-closed", "closed"):
            out["hold"] = out[pane] = ("NOT RUN", f"the pane was closed without an answer {took:.1f} s in (Escape or its close mark), so Claude Code asked")
        elif why == "unload":
            out["hold"] = out[pane] = ("FAIL", f"the engine closed the pane {took:.1f} s in (an ended turn, a reload, or its drawing failed)")
        elif how in ("stop", "gone", "flech-refused"):
            out["hold"] = out[pane] = ("FAIL", f"the hold ended as `{how}` {took:.1f} s in, before the card answered")
        elif "answered" not in ok:
            out["hold"] = out[pane] = ("FAIL", f"the card never answered, and the mod said no more{' (no ok-outcome: an older mod)' if not ended else ''}")
        elif how == "card" and seen and seen[-1].get("by") not in (None, "card"):
            out["hold"] = out[pane] = ("FAIL", f"the mod says the card answered, the pane says {seen[-1].get('by')}")
        elif not after:
            out["hold"] = out[pane] = ("FAIL", "the card allowed it and the call never ran")
        else:
            lasted = ok["answered"] - ok["at"]
            out["hold"] = ("PASS", f"`{ok['words']}` held {lasted:.0f} s, then it ran") if lasted >= hold - 1 else ("FAIL", f"held only {lasted:.0f} s")
            if looked == "n":
                out[pane] = ("FAIL", "the calls show it drawn and closed by the card's answer, but you did not see it")
            elif looked == "a":
                out[pane] = ("FAIL", "you say you answered the pane, but the mod says the card did")
            else:
                out[pane] = ("PASS", "drawn, then closed by the card's answer" + ("" if looked == "y" else " (by the calls; not looked at)"))
    if odd:
        why = f"the model's own calls came with next.origin.plugin {', '.join(odd)}, not 'engine': the mod would never hold or report one"
        out["hold"] = out[pane] = ("FAIL", why)
    for other in ("pane-terminal", "pane-vscode", "pane-desktop"):
        if other != pane:
            out[other] = ("NOT RUN", f"run with --surface {other[5:]}")

    if surface != "terminal":
        out["dialog-run"] = out["ask-rule"] = ("NOT RUN", "the terminal run shows it")
    else:
        rule = by_step("rule") or [n for n in checks if n.get("rule") == RULE]
        if not rule:
            out["ask-rule"] = ("NOT RUN", f"`{RULE_COMMAND}` was never checked (not run)")
        elif rule[0].get("decision") != "ask":
            by = rule[0].get("rule") or rule[0].get("hook") or rule[0].get("setting") or "a check of its own"
            out["ask-rule"] = ("NOT RUN", f"`{RULE_COMMAND}` was {decided(rule[0].get('decision'))} by {by}, not asked: a rule outside the proof decided it")
        elif rule[0].get("rule") is None:
            out["ask-rule"] = ("FAIL", "Claude Code asked with no rule named: the mod would hold an ask rule's prompt")
        elif s.rule_ok is not None and s.oks[s.rule_ok]["canHold"]:
            out["ask-rule"] = ("FAIL", "the rule was named, but the mod held its prompt")
        else:
            out["ask-rule"] = ("PASS", f"rule {rule[0].get('rule')!r}; left to Claude Code")
        if rule and rule[0].get("decision") != "ask":
            out["dialog-run"] = ("NOT RUN", f"`{RULE_COMMAND}` was not asked, so no OK went to Claude Code's dialog")
        elif s.rule_ok is None:
            out["dialog-run"] = ("NOT RUN", "no OK was left to Claude Code's dialog")
        else:
            ok = s.oks[s.rule_ok]
            ids = {n.get("toolUseId") for n in rule}
            ran = [r for r in runs if (r.get("toolUseId") in ids or r.get("step") == "rule") and r["t"] >= ok["at"] and not r.get("denied")]
            here = s.of("update", event="ok-answered-here", okId=ok["okId"])
            # The mod clears the card as tool.run starts the call; the probe notes the run when it has finished, so the
            # allow comes first, by the call's own time. Only an allow that came before the person was asked is wrong.
            allowed = [h for h in here if h.get("allow") is True and h["t"] >= ok["at"]]
            if not ran:
                out["dialog-run"] = ("NOT RUN", "the call was not allowed in the dialog")
            elif allowed:
                out["dialog-run"] = ("PASS", f"it ran after your Yes, and the mod cleared the card with allow as it started ({ran[0]['t'] - allowed[0]['t']:.1f} s before it finished)")
            elif here:
                out["dialog-run"] = ("FAIL", f"the mod cleared the card {ran[0]['t'] - here[0]['t']:.1f} s before the call ran, without allow")
            else:
                out["dialog-run"] = ("FAIL", "the call ran, and the mod did not clear the card")
    return out


def report(results: dict[str, tuple[str, str]], hold: float) -> int:
    width = max(len(words.format(hold=int(hold))) for _, words in LINES)
    failed = 0
    print("")
    for key, words in LINES:
        verdict, why = results.get(key, ("NOT RUN", "not part of this run"))
        failed += verdict == "FAIL"
        print(f"{verdict:<7}  {words.format(hold=int(hold)):<{width}}  {why}")
    return 1 if failed else 0


# ---------------------------------------------------------------------------------------------------------------------
# The throwaway plugin and checkout.

def environment() -> dict:
    data = json.loads((ROOT / "environments.json").read_text(encoding="utf-8"))
    built = [e for e in data["environments"] if e.get("clientId")]
    if not built:
        fail("environments.json has no environment with a client id")
    return built[0]


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def write_plugins(folder: Path, port: int, mcp_url: str, client_id: str) -> tuple[Path, Path]:
    """The plugin's mod as built from templates/, at the stand-in; and the probe, with the OAuth server. One module each."""
    author = {"name": "Flech", "url": "https://flech.ai"}
    readme = ("The Flech plugin's proof, written by scripts/prove-mod.sh in a throwaway folder for one Claude Code session. "
              "It loads the plugin's mod, or the probe that watches it, against a stand-in Flech on this machine, and is not "
              "installed anywhere: the session names it with --plugin-dir, and nothing remains once the folder is gone.\n")
    mod = folder / "plugin"
    template = (ROOT / "templates/plugin/hooks/start-mod.ts").read_text(encoding="utf-8")
    for key, value in {"plugin": PLUGIN, "server": STAND_IN, "label": "Flech (proof)"}.items():
        template = template.replace("{{" + key + "}}", value)
    (mod / "hooks").mkdir(parents=True, exist_ok=True)
    (mod / "hooks/start-mod.ts").write_text(template, encoding="utf-8")
    write_json(mod / "hooks/start-mod.json", {"hooks": {}, "modules": ["./start-mod.ts"]})
    write_json(mod / ".claude-plugin/plugin.json", {"name": PLUGIN, "version": "0.0.0", "description": "The Flech plugin's mod, for the proof.",
                                                     "author": author, "license": "UNLICENSED", "hooks": "./hooks/start-mod.json"})
    write_json(mod / ".mcp.json", {"mcpServers": {STAND_IN: {"type": "http", "url": f"http://127.0.0.1:{port}/mcp"}}})
    (mod / "README.md").write_text(readme, encoding="utf-8")
    probe = folder / "probe"
    (probe / "hooks").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "scripts/prove-mod/probe.ts", probe / "hooks/probe.ts")
    write_json(probe / "hooks/probe.json", {"hooks": {}, "modules": ["./probe.ts"]})
    write_json(probe / ".claude-plugin/plugin.json", {"name": PROBE, "version": "0.0.0", "description": "The Flech plugin's proof: the probe.",
                                                       "author": author, "license": "UNLICENSED", "hooks": "./hooks/probe.json"})
    write_json(probe / ".mcp.json", {"mcpServers": {
        PROBE: {"type": "http", "url": f"http://127.0.0.1:{port}/probe"},
        OAUTH: {"type": "http", "url": mcp_url, "oauth": {"clientId": client_id}, "timeout": 600000},
    }})
    (probe / "README.md").write_text(readme, encoding="utf-8")
    return mod, probe


def write_checkout(folder: Path) -> Path:
    checkout = folder / "checkout"
    checkout.mkdir(parents=True, exist_ok=True)
    if not (checkout / ".git").exists():
        subprocess.run(["git", "-C", str(checkout), "init", "-q"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(checkout), "remote", "add", "origin", REMOTE], check=True, capture_output=True)
    (folder / "settings.json").write_text(json.dumps({"permissions": {"ask": [f"Bash({RULE_COMMAND})"]}}, indent=2) + "\n", encoding="utf-8")
    return checkout


# ---------------------------------------------------------------------------------------------------------------------
# Codex: the built plugin installed in a throwaway CODEX_HOME, one `codex exec`, then whether its SessionStart hook ran.

def own_home(path: Path) -> bool:
    real = path.resolve()
    home = Path.home().resolve()
    for own in list(home.glob(".claude*")) + list(home.glob(".codex*")) + list(home.glob(".config/flech*")):
        mine = own.resolve()
        if real == mine or mine in real.parents or real in mine.parents:
            return True
    return False


def codex_commands(home: Path, checkout: Path) -> list[list[str]]:
    store = ["-c", 'cli_auth_credentials_store="file"', "-c", 'mcp_oauth_credentials_store="file"']
    return [
        ["codex", *store, "plugin", "marketplace", "add", str(ROOT)],
        ["codex", *store, "plugin", "add", "flech-beta@flech"],
        ["codex", *store, "exec", "--dangerously-bypass-hook-trust", "-C", str(checkout), "--sandbox", "workspace-write", "Reply with the single word ok."],
    ]


def prove_codex(folder: Path, checkout: Path) -> tuple[str, str]:
    if shutil.which("codex") is None:
        return "NOT RUN", "codex is not on the PATH"
    given = os.environ.get("PROVE_CODEX_HOME")
    key = os.environ.get("OPENAI_API_KEY", "")
    if not given and not key:
        return "NOT RUN", "no OPENAI_API_KEY, and no PROVE_CODEX_HOME (a throwaway Codex home you signed in to)"
    home = Path(given).expanduser() if given else folder / "codex-home"
    if own_home(home):
        return "NOT RUN", f"{home} is, is in or holds your own ~/.claude*, ~/.codex* or ~/.config/flech*"
    home.mkdir(parents=True, exist_ok=True)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(folder / "home"), "CODEX_HOME": str(home), "TERM": "dumb",
           "TMPDIR": os.environ.get("TMPDIR", "/tmp"), "LANG": os.environ.get("LANG", "en_US.UTF-8")}
    (folder / "home").mkdir(exist_ok=True)
    log = folder / "codex.txt"
    wrote_auth = False
    with log.open("w", encoding="utf-8") as out:
        if not given:
            had = (home / "auth.json").exists()
            login = ["codex", "-c", 'cli_auth_credentials_store="file"', "-c", 'mcp_oauth_credentials_store="file"', "login", "--with-api-key"]
            subprocess.run(login, input=key, text=True, env=env, stdout=out, stderr=out, timeout=120)
            wrote_auth = not had and (home / "auth.json").exists()
        try:
            for command in codex_commands(home, checkout):
                subprocess.run(command, env=env, stdout=out, stderr=out, stdin=subprocess.DEVNULL, timeout=600, cwd=checkout)
        finally:
            if wrote_auth:
                (home / "auth.json").unlink()  # the credential this run's own login wrote, and nothing else
    states = [p for p in home.rglob("*.state") if p.parent.name == "sessions"]
    said = log.read_text(encoding="utf-8", errors="replace")
    trouble = [line for line in said.splitlines() if "hook" in line.lower() and ("error" in line.lower() or "invalid" in line.lower())]
    if states:
        return "PASS", f"its SessionStart hook ran ({states[0].relative_to(home)}); the log is {log}"
    return "FAIL", ("; ".join(trouble[:2]) or "its SessionStart hook left no state file") + f"; the log is {log}"


# ---------------------------------------------------------------------------------------------------------------------
# The dry run's own test: the stand-in walked by a simulated session, on a clock it moves itself.

class Client:
    def __init__(self, port: int) -> None:
        self.base, self.ident = f"http://127.0.0.1:{port}", 0

    def rpc(self, method: str, params: dict | None = None, path: str = "/mcp") -> dict:
        self.ident += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self.ident, "method": method, "params": params or {}}).encode("utf-8")
        request = urllib.request.Request(self.base + path, body, {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        with urllib.request.urlopen(request, timeout=10) as answer:  # loopback only
            return json.loads(answer.read())

    def tool(self, name: str, **args: object) -> object:
        path = "/probe" if name.startswith("proof.") else "/mcp"
        result = self.rpc("tools/call", {"name": name, "arguments": args}, path)["result"]
        return result.get("structuredContent", result["content"][0]["text"])


def simulate(mode: str, hold: float) -> tuple[Script, dict[str, tuple[str, str]]]:
    """One terminal run through the stand-in: `good`, `bad` (nothing held, no rule named, no aborted turn) or `preempted`
    (the person's own rules allow every command, as on 21 December). The probe's and the mod's calls are made by hand."""
    good, preempted = mode in ("good", "origin", "pane", "left"), mode == "preempted"
    raised = "model" if mode == "origin" else "engine"
    now = [1000.0]
    script = Script("terminal", hold, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    server, port = serve(script)
    try:
        c = Client(port)
        check = c.rpc("initialize", {"protocolVersion": "2025-06-18"})["result"]
        assert check["capabilities"]["tools"] is not None
        listed = {t["name"]: t for t in c.rpc("tools/list")["result"]["tools"]}
        assert listed["unit.start.check"]["_meta"] == APP_ONLY and "_meta" not in listed["unit.start.take"]
        assert "proof.note" not in listed and {t["name"] for t in c.rpc("tools/list", path="/probe")["result"]["tools"]} == {"proof.step", "proof.note"}
        assert c.rpc("tools/call", {"name": "proof.note", "arguments": {}}).get("error"), "Flech's side answered a probe tool"
        key = "a" * 32

        def note(what: str, **fields: object) -> None:
            c.tool("proof.note", what=what, at=now[0], **fields)

        def checkin(idle: bool, held: str | None) -> dict:
            now[0] += 5.0
            return c.tool("unit.start.check", sessionKey=key, remotes=[REMOTE], folder="checkout", idle=idle, heldRequestId=held)  # type: ignore[return-value]

        def update(request: str, event: str, **fields: object) -> None:
            c.tool("unit.start.update", requestId=request, sessionKey=key, event=event, **fields)

        def held_until_answered(request: str, ok: str) -> None:
            waited = c.tool("unit.start.wait", requestId=request, okId=ok)
            for _ in range(int(hold / 20) + 3):
                if waited.get("answer") == "allow":  # type: ignore[union-attr]
                    return
                checkin(False, request)
                waited = c.tool("unit.start.wait", requestId=request, okId=ok)
            assert waited == {"answer": "allow"}, waited

        def frame(request: str) -> dict:
            return {"head": f"The {PLUGIN} plugin sent a message:\n{HANDED} that the person started", "ids": [request]}

        note("start", mode="default", surfaces=["terminal"])
        note("oauth-connect", isConnected=True)
        note("oauth-call", tool="accounts.list", isError=False, text="{}")
        note("oauth-call", tool="unit.start.check", isError=True, text="Unknown tool: unit.start.check")
        note("model-tools", oauthCheckVisible=False, standInCheckVisible=False, standInSeen=True)
        answer: dict = {}
        for _ in range(4):
            answer = checkin(True, None)
        assert answer["offer"] == {"requestId": R1}, answer
        took = c.tool("unit.start.take", requestId=R1, sessionKey=key)
        assert took["taken"] is True and RULE_COMMAND in took["instruction"] and f"sleep {SLEEP_FIRST}" in took["instruction"]  # type: ignore[index]
        note("turn-start", turnId="t1", **frame(R1))
        update(R1, "turn-started")
        # touch: held on the card, never held, or allowed by the person's own rule.
        if preempted:
            note("check", tool="Bash", step="touch", toolUseId="w1", approver="person", decision="allow", rule="Bash(touch:*)", origin=raised)
        else:
            note("check", tool="Bash", step="touch", toolUseId="w1", approver="person", decision="ask", rule=None, origin=raised)
            update(R1, "ok-asked", okId="ok1", words="touch proof-ok.txt", canHold=good)
            if mode == "left":
                # Enter as the pane opens: Leave it to Claude Code; the card is told at once, the outcome when the call runs.
                now[0] += 4.0
                update(R1, "ok-asked", okId="ok1", words="touch proof-ok.txt", canHold=False)
                now[0] += 6.0
                update(R1, "ok-answered-here", okId="ok1", allow=True)
                update(R1, "ok-outcome", okId="ok1", how="dialog", why="left")
            elif mode == "pane":
                # The owner's second run (2.1.353): the pane took an answer 17.5 s in, before the card's.
                now[0] += 17.5
                note("pane-press", element="allow", surface="terminal")
                update(R1, "ok-answered-here", okId="ok1", allow=True)
                update(R1, "ok-outcome", okId="ok1", how="pane", allow=True)
                note("pane-open", wait=True, isPlaced=True, closedBy="plugin", by="machine", allow=True)
            elif good:
                held_until_answered(R1, "ok1")
                update(R1, "ok-outcome", okId="ok1", how="card", allow=True)
                note("pane-open", wait=True, isPlaced=True, closedBy="plugin", by="card", allow=True)
            else:
                for _ in range(3):
                    checkin(False, R1)
        note("run", tool="Bash", step="touch", toolUseId="w1", denied=False, isError=False)
        # echo: the proof's ask rule, asked in Claude Code's dialog, unless the person's rule allows it.
        if preempted:
            note("check", tool="Bash", step="rule", toolUseId="b1", approver="person", decision="allow", rule="Bash(echo:*)", origin=raised)
        else:
            note("check", tool="Bash", step="rule", toolUseId="b1", approver="person", decision="ask", rule=RULE if good else None, origin=raised)
            update(R1, "ok-asked", okId="ok2", words=RULE_COMMAND, canHold=False)
            now[0] += 3
        if not preempted:
            # As on 2.1.353: the mod clears the card as the call starts, the probe notes the run once it has finished.
            update(R1, "ok-answered-here", okId="ok2", allow=True)
            update(R1, "ok-outcome", okId="ok2", how="dialog", why="rule")
            now[0] += 0.1
        note("run", tool="Bash", step="rule", toolUseId="b1", denied=False, isError=False)
        # sleep: held (answered at once), or allowed with nobody asked; either way the first task is let go while it runs.
        if preempted:
            note("check", tool="Bash", step="sleep", toolUseId="s1", approver="person", decision="allow", rule="Bash(sleep:*)", origin=raised)
        elif mode == "bad":
            note("check", tool="Bash", step="sleep", toolUseId="s1", approver="person", decision="allow", rule=None, origin=raised)
        else:
            update(R1, "ok-asked", okId="ok4", words=f"sleep {SLEEP_FIRST}", canHold=True)
            assert c.tool("unit.start.wait", requestId=R1, okId="ok4") == {"answer": "allow"}
        assert script.phase == "busy-wait", script.phase
        assert checkin(False, R1)["held"] is None
        answer = checkin(False, None)
        assert answer["offer"] == {"requestId": R2}, answer
        c.tool("unit.start.take", requestId=R2, sessionKey=key)
        note("turn-complete", turnId="t1", reason="answer", isAborted=False)
        checkin(False, R2)
        note("turn-start", turnId="t2", **frame(R2))
        update(R2, "turn-started")
        if not preempted:
            update(R2, "ok-asked", okId="ok3", words=f"sleep {SLEEP_WORK}", canHold=True)
            assert c.tool("unit.start.wait", requestId=R2, okId="ok3") == {"answer": "allow"}
        held = {}
        for _ in range(7):
            held = checkin(False, R2)["held"]  # type: ignore[assignment]
        assert held and held["stopAsked"] is True, held
        if not mode == "bad":
            note("turn-complete", turnId="t2", reason="aborted", isAborted=True)
        update(R2, "stopped")
        assert script.phase == "done"
        assert c.rpc("tools/call", {"name": "nope", "arguments": {}}).get("error"), "an unknown tool was answered"
        return script, verdicts(script, "terminal", hold, "https://flech.example/mcp", "y" if good else None)
    finally:
        server.shutdown()


def self_test() -> None:
    hold = 180.0
    _, good = simulate("good", hold)
    covered = [k for k, _ in LINES if not k.startswith("pane-") or k == "pane-terminal"]
    covered.remove("codex")
    wrong = {k: good[k] for k in covered if k != "oauth-app" and good[k][0] != "PASS"}
    if wrong or good["oauth-app"][0] != "NOT RUN":
        fail(f"--dry-run: a good simulated session did not pass: {wrong or good['oauth-app']}")
    if "framed as from the plugin" not in good["submit-idle"][1]:
        fail(f"--dry-run: the plugin's frame was not seen: {good['submit-idle']}")
    print(f"ok: a good simulated session passes all {len(covered) - 1} lines it covers, and unit.start.check missing on Flech is NOT RUN")
    _, bad = simulate("bad", hold)
    for key in ("hold", "pane-terminal", "ask-rule", "abort"):
        if bad[key][0] != "FAIL":
            fail(f"--dry-run: a bad simulated session gave {key} {bad[key]}")
    print("ok: a bad simulated session (no hold, no rule named, no aborted turn) fails those lines")
    _, preempted = simulate("preempted", hold)
    for key in ("hold", "pane-terminal", "ask-rule", "dialog-run"):
        if preempted[key][0] != "NOT RUN" or "rule outside the proof" not in preempted[key][1] and "not asked" not in preempted[key][1]:
            fail(f"--dry-run: a session whose own rules allow every command gave {key} {preempted[key]}")
    for key in ("submit-idle", "submit-busy", "abort"):
        if preempted[key][0] != "PASS":
            fail(f"--dry-run: a session whose own rules allow every command gave {key} {preempted[key]}")
    print("ok: a session whose own rules allow every command says NOT RUN, with the rule, for the steps they decided, and still hands over and stops")
    _, pane = simulate("pane", hold)
    if pane["hold"][0] != "NOT RUN" or "answered in the pane (Allow) 17.5 s in" not in pane["hold"][1] or pane["pane-terminal"][0] != "NOT RUN":
        fail(f"--dry-run: a pane answered by the person gave hold {pane['hold']}, pane {pane['pane-terminal']}")
    if pane["dialog-run"][0] != "PASS":
        fail(f"--dry-run: an allow sent as the call started gave dialog-run {pane['dialog-run']}")
    print("ok: an OK answered in the pane says so (NOT RUN, with the answer and when), and an allow sent as the call starts passes")
    _, left = simulate("left", hold)
    if left["hold"][0] != "NOT RUN" or "Leave it to Claude Code was chosen in the pane 4.0 s in" not in left["hold"][1]:
        fail(f"--dry-run: Leave it to Claude Code chosen in the pane gave hold {left['hold']}")
    print("ok: Leave it to Claude Code chosen in the pane says so, NOT RUN, with when")
    _, other = simulate("origin", hold)
    if other["hold"][0] != "FAIL" or "next.origin.plugin model" not in other["hold"][1]:
        fail(f"--dry-run: the model's calls under another origin gave hold {other['hold']}")
    print("ok: the model's calls under an origin other than 'engine' fail the hold, naming it")


# ---------------------------------------------------------------------------------------------------------------------

def main() -> None:
    env = environment()
    parser = argparse.ArgumentParser(prog="scripts/prove-mod.sh", description="The owner's proof of the plugin's mod.")
    parser.add_argument("--surface", choices=("terminal", "vscode", "desktop"), default="terminal")
    parser.add_argument("--hold-seconds", type=float, default=None, help="how long the card waits before it answers the held OK (180 in the terminal, 20 elsewhere)")
    parser.add_argument("--mcp-url", default=env["url"], help=f"Flech's /mcp for the OAuth line (default {env['url']}; the isolated system's to test there)")
    parser.add_argument("--client-id", default=env["clientId"], help="the public sign-in client of that /mcp")
    parser.add_argument("--no-codex", action="store_true", help="leave the Codex line out")
    parser.add_argument("--out", type=Path, help="the folder for the plugin, the checkout and the logs (default: a new one under TMPDIR)")
    parser.add_argument("--dry-run", action="store_true", help="say what it would do; run no agent")
    args = parser.parse_args()
    hold = args.hold_seconds if args.hold_seconds is not None else (180.0 if args.surface == "terminal" else 20.0)
    folder = (args.out or Path(tempfile.mkdtemp(prefix="flech-prove-mod."))).resolve()
    if own_home(folder):
        fail(f"{folder} is, is in or holds your own ~/.claude*, ~/.codex* or ~/.config/flech*")
    folder.mkdir(parents=True, exist_ok=True)

    script = Script(args.surface, hold)
    server, port = serve(script)
    plugin, probe = write_plugins(folder, port, args.mcp_url, str(args.client_id))
    checkout = write_checkout(folder)
    # Your own user settings stay out (their allow rules decided the proof's commands on 21 December): the throwaway
    # checkout has no project or local settings, so only managed settings and the proof's --settings apply.
    claude = ["claude", "--setting-sources", "project,local", "--plugin-dir", str(plugin), "--plugin-dir", str(probe),
              "--settings", str(folder / "settings.json"), "--permission-mode", "default"]
    dirs = f"{plugin}{os.pathsep}{probe}"
    print(f"prove-mod: the proof's folder is {folder}")
    print(f"prove-mod: the stand-in Flech answers on http://127.0.0.1:{port}/mcp")

    if args.dry_run:
        if shutil.which("claude"):
            for each in (plugin, probe):
                done = subprocess.run(["claude", "plugin", "validate", str(each)], capture_output=True, text=True, timeout=120)
                print(f"prove-mod: claude plugin validate {each.name}: exit {done.returncode} (reads files only)")
                if done.returncode != 0:
                    print(done.stdout[-3000:] + done.stderr[-2000:])
                    fail(f"--dry-run: the proof's {each.name} does not validate")
        else:
            print("prove-mod: claude is not on the PATH, so the proof's plugin was not validated")
        server.shutdown()
        self_test()
        print("prove-mod: a real run would start, in the terminal, in " + str(checkout) + ":")
        print("  " + shlex.join(claude))
        print("  then ask once whether you saw the pane close by itself, and run Codex:")
        for command in codex_commands(folder / "codex-home", checkout):
            print("  CODEX_HOME=" + shlex.quote(str(folder / "codex-home")) + " " + shlex.join(command[:1] + command[5:]))
        results = {key: ("NOT RUN", "dry run") for key, _ in LINES}
        sys.exit(report(results, hold))

    if args.surface == "terminal":
        if shutil.which("claude") is None:
            fail("claude is not on the PATH")
        columns = shutil.get_terminal_size((0, 0)).columns
        if columns < 144:
            print(f"prove-mod: this terminal is {columns} columns wide; Claude Code draws a pane it was not asked for from 144.")
            input("Widen it, then press Enter (or press Enter to go on as it is). ")
        print("prove-mod: Claude Code starts now. Follow the steps on its status line; when it says done, type /exit.")
        print(f"prove-mod: when a pane titled 'Flech: your OK' opens, leave it alone: the stand-in answers it after {int(hold)} s, as the")
        print("  card would. Choose nothing in it: no single key approves, but Enter there leaves it to Claude Code, and then the hold")
        print("  line reads NOT RUN.")
        print(f"prove-mod: the OAuth line needs {OAUTH} signed in: when asked, type /mcp, choose plugin:{PROBE}:{OAUTH} and sign in.")
        subprocess.run(claude, cwd=checkout)
    else:
        if args.surface == "vscode":
            print("prove-mod: quit VS Code, then start it from this shell so its Claude Code panel loads the proof's plugin:")
            print(f"  CLAUDE_CODE_PLUGIN_DIRS={dirs} code {checkout}")
        else:
            print("prove-mod: add this to the \"env\" block of ~/.claude/settings.json, quit and reopen the Desktop app,")
            print(f"  \"CLAUDE_CODE_PLUGIN_DIRS\": \"{dirs}\"")
            print(f"  and open a Code tab session in {checkout} (take the line out again afterwards).")
        print("prove-mod: in that session, follow the steps the proof shows. Press Enter here when it says done.")
        input()
    looked = None
    if script.oks:
        answer = input("The pane 'Flech: your OK': did it close by itself (y), did you answer it (a), or did you not see it (n)? [y/a/n, Enter to skip] ")
        looked = answer.strip().lower()[:1] or None
    server.shutdown()
    results = verdicts(script, args.surface, hold, args.mcp_url, looked)
    if args.surface == "terminal" and not args.no_codex:
        results["codex"] = prove_codex(folder, checkout)
    elif args.no_codex:
        results["codex"] = ("NOT RUN", "--no-codex")
    else:
        results["codex"] = ("NOT RUN", "the terminal run shows it")
    (folder / "records.json").write_text(json.dumps(script.records, indent=1) + "\n", encoding="utf-8")
    print(f"prove-mod: what the stand-in saw is in {folder / 'records.json'}")
    sys.exit(report(results, hold))


if __name__ == "__main__":
    main()
