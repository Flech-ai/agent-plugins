#!/usr/bin/env python3
"""Writes the Flech plugins for Claude Code and Codex from environments.json and templates/.

    python3 scripts/build.py              write every generated file
    python3 scripts/build.py --check      write nothing; exit 1 when a generated file is missing or differs, or when the
                                          tree is not one a release may be cut from (see release_faults)
    python3 scripts/build.py --self-test  the checks themselves, tried on invented repositories in a temporary folder

An environment without a client id is not built (production, until it has one).
Standard library only; the checks against the last release need git.
"""

from __future__ import annotations

import json
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
# Flech reads the plugin's name and version from a request header and takes no other shape (at most 40 characters, three numbers).
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
VERSION = re.compile(r"^(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$")
CLIENT_ID = re.compile(r"^[0-9]+$")
# The header both agents send Flech on every request: which plugin this is and its version. It names no person and opens nothing.
PLUGIN_HEADER = "X-Flech-Plugin"
MARKETPLACES = (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json")


class Fault(Exception):
    """Something in the sources that stops the build."""


def fail(message: str) -> None:
    raise Fault(message)


def check_address(plugin: str, url: str) -> None:
    """The address is registered with the sign-in server exactly as written, so its shape is held here."""
    parts = urlsplit(url)
    plain = (
        parts.scheme == "https"
        and parts.hostname is not None
        and parts.netloc == parts.hostname  # no port, no user, already lower case
        and parts.path == "/mcp"
        and not parts.query
        and not parts.fragment
        and url == url.strip()
        and url == f"https://{parts.hostname}/mcp"
    )
    if not plain:
        fail(f"{plugin}: the address must be https://<host in lower case>/mcp with nothing after it, got {url!r}")


def fill(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    left = re.search(r"\{\{[a-zA-Z]+\}\}", text)
    if left:
        fail(f"a template names {left.group(0)}, which nothing fills")
    return text


# How long Claude Code waits for one call to the server, in milliseconds: a ceiling, never a pace.
TOOL_CALL_TIMEOUT_MS = 600_000


def as_json(value: object) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def plugin_files(env: dict, shared: dict, templates: Path) -> dict[str, str]:
    plugin, server, label = env["plugin"], env["server"], env["label"]
    # Claude Code reads `headers`, Codex reads `http_headers`, and each leaves the other's key alone (tried on Claude Code 2.1.346
    # and codex-cli 0.177.4), so the one file both agents share carries the same header under both names.
    sent = {PLUGIN_HEADER: f"{plugin}/{env['version']}"}
    base = f"plugins/{plugin}"
    description = f"Connects your agent to {label}: the tools, the sign-in through your browser, and how to work there."
    values = {
        "plugin": plugin,
        "server": server,
        "label": label,
        "marketplace": shared["marketplace"],
        "repository": shared["repository"],
    }
    publisher = shared["publisher"]
    files = {
        # Both agents read this one file. No secret: the client is public and signs in with PKCE.
        f"{base}/.mcp.json": as_json(
            {
                "mcpServers": {
                    server: {
                        "type": "http",
                        "url": env["url"],
                        "oauth": {"clientId": env["clientId"]},
                        "headers": sent,
                        "http_headers": sent,
                        # Claude Code waits 60 s for a remote server to start answering unless the server's entry says otherwise
                        # (code.claude.com/docs/en/mcp, "Time limits on MCP tool calls"); Flech's ask.fit runs its model for 40 to
                        # 180 s (dev, 13 Dec 2026), so without this most fits failed. Codex leaves the key alone, as it does `headers`.
                        "timeout": TOOL_CALL_TIMEOUT_MS,
                    }
                }
            }
        ),
        f"{base}/.claude-plugin/plugin.json": as_json(
            {
                "name": plugin,
                "version": env["version"],
                "description": description,
                "author": publisher,
                "homepage": publisher["url"],
                "keywords": ["flech", "mcp"],
                # Loaded together with hooks/hooks.json (code.claude.com/docs/en/plugins-reference, "hooks"): the mod's own file,
                # so hooks.json, which Codex reads too and asks the person to trust again whenever it changes, never names a module.
                "hooks": "./hooks/start-mod.json",
            }
        ),
        f"{base}/.codex-plugin/plugin.json": as_json(
            {
                "name": plugin,
                "version": env["version"],
                "description": description,
                "author": publisher,
                "homepage": publisher["url"],
                "keywords": ["flech", "mcp"],
                "skills": "./skills/",
                "mcpServers": "./.mcp.json",
                "interface": {
                    "displayName": label,
                    "shortDescription": "Your team's Intents and Units, from your agent",
                    "longDescription": description,
                    "developerName": publisher["name"],
                    "category": "Productivity",
                    "capabilities": ["Read", "Write"],
                    "websiteURL": publisher["url"],
                    "defaultPrompt": ["Call accounts.list in Flech and tell me which accounts I have."],
                },
            }
        ),
    }
    for template in sorted(p for p in templates.rglob("*") if p.is_file()):
        files[f"{base}/{template.relative_to(templates).as_posix()}"] = fill(template.read_text(encoding="utf-8"), values)
    return files


def readme_section(env: dict, shared: dict) -> str:
    plugin, server = env["plugin"], env["server"]
    return "\n".join(
        [
            f"## {env['label']}",
            "",
            "Claude Code:",
            "",
            "```",
            f"claude plugin install {plugin} --marketplace {shared['repository']}",
            "```",
            "",
            f"Then start `claude`, type `/mcp`, choose the Flech server (`plugin:{plugin}:{server}`) and sign in.",
            "",
            "Codex:",
            "",
            "```",
            f"codex plugin marketplace add {shared['repository']} && codex plugin add {plugin}@{shared['marketplace']}",
            f"codex mcp login {server}",
            "```",
            "",
            f"To check it, ask your agent to call `accounts.list`. Signing out, removing it and the rest are in "
            f"[plugins/{plugin}/README.md](plugins/{plugin}/README.md).",
        ]
    )


def generate(root: Path = ROOT) -> tuple[dict[str, str], list[str], list[dict]]:
    data = json.loads((root / "environments.json").read_text(encoding="utf-8"))
    shared = {key: data[key] for key in ("marketplace", "repository", "publisher")}
    built, skipped, files = [], [], {}
    for env in data["environments"]:
        plugin = env["plugin"]
        if not NAME.match(plugin) or not NAME.match(env["server"]):
            fail(f"{plugin}: plugin and server names are at most 40 lower-case letters, digits and hyphens")
        if not VERSION.match(str(env.get("version", ""))):
            fail(f"{plugin}: the version is three numbers with dots between them (0.2.0), got {env.get('version')!r}")
        check_address(plugin, env["url"])
        if env.get("clientId") is None:
            skipped.append(plugin)
            continue
        if not CLIENT_ID.match(env["clientId"]):
            fail(f"{plugin}: the client id is the number Flech's sign-in gave, as text")
        files.update(plugin_files(env, shared, root / "templates" / "plugin"))
        built.append(env)
    if not built:
        fail("no environment has a client id")
    if len({env["url"] for env in built}) != len(built) or len({env["plugin"] for env in built}) != len(built):
        fail("two environments share a plugin name or an address")

    # No `version` in a marketplace entry, ever: the plugin's own manifest holds it, and Claude Code warns against both.
    description = "Connect your agent to Flech in one install."
    files[".claude-plugin/marketplace.json"] = as_json(
        {
            "name": shared["marketplace"],
            "owner": shared["publisher"],
            "description": description,
            "plugins": [
                {"name": env["plugin"], "source": f"./plugins/{env['plugin']}", "category": "productivity"} for env in built
            ],
        }
    )
    files[".agents/plugins/marketplace.json"] = as_json(
        {
            "name": shared["marketplace"],
            "interface": {"displayName": "Flech"},
            "plugins": [
                {
                    "name": env["plugin"],
                    "source": {"source": "local", "path": f"./plugins/{env['plugin']}"},
                    "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                    "category": "Productivity",
                }
                for env in built
            ],
        }
    )
    files["README.md"] = fill(
        (root / "templates" / "README.md").read_text(encoding="utf-8"),
        {"plugins": "\n\n".join(readme_section(env, shared) for env in built), "first": built[0]["plugin"]},
    )
    for path, text in files.items():
        if chr(0x2014) in text:
            fail(f"{path}: an em dash")
    return files, skipped, built


def as_numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def git(root: Path, *arguments: str) -> str | None:
    """git's answer, or None when there is no git, no repository or no such object."""
    try:
        done = subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, check=False)
    except OSError:
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def last_release(root: Path, plugin: str) -> tuple[str, str] | None:
    """The highest `<plugin>--v<version>` tag and its version, or None when there is none."""
    tags = git(root, "tag", "--list", f"{plugin}--v*") or ""
    found = []
    for tag in tags.split():
        version = tag[len(plugin) + 3 :]
        if VERSION.match(version):
            found.append((as_numbers(version), tag, version))
    if not found:
        return None
    _, tag, version = max(found)
    return tag, version


def changed_since(root: Path, tag: str, plugin: str, files: dict[str, str]) -> list[str]:
    """The files under plugins/<plugin>/ that are not what the tag holds: changed, new or gone."""
    base = f"plugins/{plugin}/"
    now = {path: text for path, text in files.items() if path.startswith(base)}
    then = set((git(root, "ls-tree", "-r", "--name-only", tag, "--", base) or "").split("\n")) - {""}
    changed = [path for path, text in now.items() if path not in then or git(root, "show", f"{tag}:{path}") != text]
    return sorted(changed + [path for path in then if path not in now])


def release_faults(root: Path, files: dict[str, str], built: list[dict]) -> tuple[list[str], list[str]]:
    """What stops a release being cut from this tree, and what could not be checked.

    main is the release channel (Codex gives people every commit on it), so a tree that reaches main must be a release:
    a version that moved with the files, a changelog entry for it, and no version in a marketplace entry.
    """
    faults, notes = [], []
    for path in MARKETPLACES:
        target = root / path
        if target.is_file():
            try:
                entries = json.loads(target.read_text(encoding="utf-8")).get("plugins", [])
            except (ValueError, AttributeError):
                entries = []
            for entry in entries:
                if isinstance(entry, dict) and "version" in entry:
                    faults.append(f"{path}: the entry for {entry.get('name')} carries a version; only the plugin's own manifests do")
    changelog = root / "CHANGELOG.md"
    log = changelog.read_text(encoding="utf-8") if changelog.is_file() else ""
    in_a_repository = git(root, "rev-parse", "--git-dir") is not None
    if not in_a_repository:
        notes.append("not checked against the last release: this is not a git repository, or git is not installed")
    for env in built:
        plugin, version = env["plugin"], env["version"]
        if not re.search(rf"^## {re.escape(plugin)} {re.escape(version)}\s*$", log, re.MULTILINE):
            faults.append(f"CHANGELOG.md has no heading '## {plugin} {version}'")
        if not in_a_repository:
            continue
        last = last_release(root, plugin)
        if last is None:
            notes.append(f"{plugin}: not checked against the last release: there is no {plugin}--v* tag yet")
            continue
        tag, released = last
        if as_numbers(version) < as_numbers(released):
            faults.append(f"{plugin}: version {version} is lower than the last release's ({tag})")
        elif version == released:
            changed = changed_since(root, tag, plugin, files)
            if changed:
                faults.append(
                    f"{plugin}: these differ from {tag} but the version is still {version}, so raise it in environments.json: "
                    + ", ".join(changed)
                )
    return faults, notes


def run(root: Path, check: bool) -> tuple[list[str], list[str]]:
    """Writes the generated files, or with check compares them; returns what is wrong and what to tell the maintainer."""
    files, skipped, built = generate(root)
    faults, said = [], []
    stale = []
    for path, text in sorted(files.items()):
        target = root / path
        if check:
            if not target.is_file() or target.read_text(encoding="utf-8") != text:
                stale.append(path)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            said.append(f"wrote {path}")
    said += [f"not built: {plugin} (no client id yet)" for plugin in skipped]
    if stale:
        faults.append("not what the sources give, run scripts/build.py: " + ", ".join(stale))
    if check:
        release, notes = release_faults(root, files, built)
        faults += release
        said += notes
        if not faults:
            said.append(f"{len(files)} generated files are what the sources give, and a release may be cut from them")
    return faults, said


def hook_self_test(root: Path, plugin: str) -> None:
    """The hooks, run for real on invented folders: python3 scripts/build.py --self-test. Needs git, awk and sh."""
    base = root / "plugins" / plugin
    for path in sorted(base.rglob("*.json")) + [root / f for f in MARKETPLACES]:
        json.loads(path.read_text(encoding="utf-8"))  # every JSON file parses
    hooks = json.loads((base / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"][0]["hooks"][0]
    if hooks["type"] != "command" or "${CLAUDE_PLUGIN_ROOT}/scripts/session-start.sh" not in hooks["command"]:
        sys.exit("build.py --self-test: hooks.json does not run scripts/session-start.sh from the plugin root")
    script = base / "scripts/session-start.sh"
    print("ok: every JSON file parses and hooks.json names the script")

    def run_hook(what: str, folder: Path, path: str | None = None) -> str:
        env = {"PATH": path if path is not None else os.environ.get("PATH", ""), "HOME": str(folder), "GIT_CONFIG_NOSYSTEM": "1"}
        before = resource.getrusage(resource.RUSAGE_CHILDREN)
        done = subprocess.run(["/bin/sh", str(script)], cwd=folder, env=env, capture_output=True, input=b"{}", timeout=10)
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        # CPU time, not wall time: a busy machine does not fail it.
        seconds = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
        if done.returncode != 0 or done.stderr:
            sys.exit(f"build.py --self-test: hook, {what}: exit {done.returncode}, stderr {done.stderr!r}")
        if seconds > 1.0:
            sys.exit(f"build.py --self-test: hook, {what}: took {seconds:.2f} CPU s")
        return done.stdout.decode("utf-8")

    with tempfile.TemporaryDirectory() as parent:
        top = Path(parent).resolve()

        def repo(name: str, *remotes: tuple[str, str]) -> Path:
            folder = top / name
            folder.mkdir()
            subprocess.run(["git", "-C", str(folder), "init", "-q"], check=True, capture_output=True)
            for remote, url in remotes:
                subprocess.run(["git", "-C", str(folder), "remote", "add", remote, url], check=True, capture_output=True)
            return folder

        plain = top / "not-a-checkout"
        plain.mkdir()
        said = run_hook("not a checkout", plain)
        if said != "":
            sys.exit(f"build.py --self-test: hook printed in a folder that is not a checkout: {said!r}")
        print("ok: hook, not a checkout: prints nothing, exit 0")

        said = run_hook("no remote", repo("no-remote"))
        if "git checkout." not in said or "remotes:" in said or "work.here" not in said or len(said) > 700:
            sys.exit(f"build.py --self-test: hook, no remote: {said!r}")
        print(f"ok: hook, a checkout with no remote ({len(said)} characters)")

        secret = "ghp_SECRETTOKEN123"
        said = run_hook("https remote with a token", repo("https", ("origin", f"https://x-access-token:{secret}@github.com/Flech-ai/flech.git")))
        if secret in said or "x-access-token" in said or "@" in said or "github.com/Flech-ai/flech.git" not in said:
            sys.exit(f"build.py --self-test: hook, https remote with a token: {said!r}")
        print("ok: hook, https remote holding user:token@: the token never appears, the address does")

        said = run_hook("https remote with a token only", repo("tokenonly", ("origin", f"https://{secret}@github.com/Flech-ai/flech.git")))
        if secret in said or "@" in said:
            sys.exit(f"build.py --self-test: hook, token as user name: {said!r}")
        said = run_hook("scp-style remote with a password", repo("scp-password", ("origin", f"git:{secret}@github.com:Flech-ai/flech.git")))
        if secret in said or "@" in said or "remotes:" in said:
            sys.exit(f"build.py --self-test: hook, a remote that cannot be cleaned was printed: {said!r}")
        print("ok: hook, a token as user name is removed, and a remote that cannot be cleaned is not printed")

        said = run_hook("ssh remote", repo("ssh", ("origin", "git@github.com:Flech-ai/flech.git"), ("upstream", "ssh://git@github.com/Flech-ai/other.git")))
        if "git@" in said or "github.com:Flech-ai/flech.git" not in said or "ssh://github.com/Flech-ai/other.git" not in said:
            sys.exit(f"build.py --self-test: hook, ssh remote: {said!r}")
        print("ok: hook, ssh remotes: the user is taken off")

        said = run_hook("local path remote", repo("local", ("origin", "/Users/someone/private/repo")))
        if "someone" in said:
            sys.exit(f"build.py --self-test: hook printed a local path: {said!r}")
        print("ok: hook, a local path as a remote is not printed")

        empty = top / "empty-path"
        empty.mkdir()
        said = run_hook("git missing from the PATH", repo("no-git", ("origin", "git@github.com:Flech-ai/flech.git")), path=str(empty))
        if said != "":
            sys.exit(f"build.py --self-test: hook printed with git missing: {said!r}")
        print("ok: hook, git missing from the PATH: prints nothing, exit 0")

        deep = repo("deep")
        (deep / "a").mkdir()
        if "git checkout" not in run_hook("a folder inside a checkout", deep / "a"):
            sys.exit("build.py --self-test: hook says nothing inside a checkout's subfolder")
        print("ok: hook, a subfolder of a checkout")

    # Every other hook, on both clients' recorded input (tests/hooks/fixtures): scripts/test_hooks.py.
    sys.dont_write_bytecode = True  # no __pycache__ left in scripts/
    import test_hooks

    try:
        test_hooks.run(base)
    except test_hooks.Faults as fault:
        sys.exit(f"build.py --self-test: hooks: {fault}")


def self_test() -> None:
    """Every check, tried on an invented repository: python3 scripts/build.py --self-test. Needs git."""

    def expect(what: str, faults: list[str], *wanted: str) -> None:
        missing = [text for text in wanted if not any(text in fault for fault in faults)]
        if missing or (not wanted and faults):
            sys.exit(f"build.py --self-test: {what}: wanted {list(wanted) or 'no fault'}, got {faults}")
        print(f"ok: {what}")

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        shutil.copytree(ROOT / "templates", root / "templates")
        identity = ["-c", "user.name=self-test", "-c", "user.email=self-test@example.invalid", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]

        def sources(version: str, plugin: str = "flech-test") -> None:
            (root / "environments.json").write_text(
                as_json(
                    {
                        "marketplace": "flech",
                        "repository": "Flech-ai/agent-plugins",
                        "publisher": {"name": "Flech", "url": "https://flech.ai"},
                        "environments": [
                            {"plugin": plugin, "server": plugin, "label": "Flech (test)", "version": version,
                             "url": "https://api.test.invalid/mcp", "clientId": "1"}
                        ],
                    }
                ),
                encoding="utf-8",
            )

        def changelog(*versions: str) -> None:
            (root / "CHANGELOG.md").write_text("# Changes\n\n" + "".join(f"## flech-test {v}\n\n- x\n\n" for v in versions), encoding="utf-8")

        def commit(tag: str | None = None) -> None:
            for arguments in (["add", "-A"], [*identity, "commit", "-q", "--allow-empty", "-m", "x"]):
                subprocess.run(["git", "-C", folder, *arguments], check=True, capture_output=True)
            if tag:
                subprocess.run(["git", "-C", folder, *identity, "tag", tag], check=True, capture_output=True)

        sources("0.1.0")
        changelog("0.1.0")
        expect("a first build", run(root, check=False)[0])
        entry = json.loads((root / "plugins/flech-test/.mcp.json").read_text(encoding="utf-8"))["mcpServers"]["flech-test"]
        if entry["headers"] != {PLUGIN_HEADER: "flech-test/0.1.0"} or entry["http_headers"] != entry["headers"]:
            sys.exit("build.py --self-test: the header is not in .mcp.json under both names")
        if entry.get("timeout") != TOOL_CALL_TIMEOUT_MS:
            sys.exit("build.py --self-test: .mcp.json does not give Claude Code the tool call time limit")
        for path in MARKETPLACES:
            if "version" in (root / path).read_text(encoding="utf-8"):
                sys.exit(f"build.py --self-test: {path} carries a version")
        hook_self_test(root, "flech-test")
        faults, said = run(root, check=True)
        expect("outside a repository the release is not compared, and that is said", faults)
        if not any("not a git repository" in line for line in said):
            sys.exit("build.py --self-test: nothing said about the missing repository")

        subprocess.run(["git", "-C", folder, "init", "-q", "-b", "main"], check=True, capture_output=True)
        commit()
        faults, said = run(root, check=True)
        expect("no tag yet: passes", faults)
        if not any("no flech-test--v* tag yet" in line for line in said):
            sys.exit("build.py --self-test: nothing said about the missing tag")
        commit("flech-test--v0.1.0")
        expect("at the tag, unchanged", run(root, check=True)[0])

        skill = root / "templates/plugin/skills/working-in-flech/SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "\nOne more line.\n", encoding="utf-8")
        expect("a stale file is named", run(root, check=True)[0], "not what the sources give")
        run(root, check=False)
        expect("files changed, version not", run(root, check=True)[0], "differ from flech-test--v0.1.0", "skills/working-in-flech/SKILL.md")

        extra = root / "templates/plugin/NOTES.md"
        extra.write_text("A new file.\n", encoding="utf-8")
        run(root, check=False)
        expect("a new file counts as a change", run(root, check=True)[0], "plugins/flech-test/NOTES.md")
        extra.unlink()
        (root / "plugins/flech-test/NOTES.md").unlink()

        sources("0.2.0")
        run(root, check=False)
        expect("version raised, no changelog entry", run(root, check=True)[0], "CHANGELOG.md has no heading '## flech-test 0.2.0'")
        changelog("0.2.0", "0.1.0")
        expect("version raised with its entry", run(root, check=True)[0])
        commit("flech-test--v0.2.0")
        commit("flech-test--v0.10.0-rc")  # not a release tag: ignored
        expect("at the newer tag", run(root, check=True)[0])

        sources("0.1.0")
        run(root, check=False)
        expect("a version lower than the last release", run(root, check=True)[0], "is lower than the last release's (flech-test--v0.2.0)")

        sources("0.2.0")
        run(root, check=False)
        for path in MARKETPLACES:
            listing = json.loads((root / path).read_text(encoding="utf-8"))
            listing["plugins"][0]["version"] = "0.2.0"
            (root / path).write_text(as_json(listing), encoding="utf-8")
        expect("a version in a marketplace entry", run(root, check=True)[0], *(f"{path}: the entry for flech-test carries a version" for path in MARKETPLACES))
        run(root, check=False)

        for bad in ("1.2", "1.2.3.4", "v1.2.3", "01.2.3", "1.2.3-beta", ""):
            sources(bad)
            try:
                run(root, check=True)
            except Fault as fault:
                if "three numbers" not in str(fault):
                    sys.exit(f"build.py --self-test: version {bad!r}: {fault}")
            else:
                sys.exit(f"build.py --self-test: version {bad!r} was taken")
        print("ok: a version of any other shape is refused")
        sources("0.2.0", plugin="a" * 41)
        try:
            run(root, check=True)
        except Fault:
            print("ok: a plugin name over 40 characters is refused")
        else:
            sys.exit("build.py --self-test: a plugin name over 40 characters was taken")
    print("build.py --self-test: every check behaves")


def main() -> None:
    arguments = sys.argv[1:]
    if arguments == ["--self-test"]:
        self_test()
        return
    check = arguments == ["--check"]
    if arguments and not check:
        sys.exit("build.py: the options are --check and --self-test")
    try:
        faults, said = run(ROOT, check)
    except Fault as fault:
        sys.exit(f"build.py: {fault}")
    for line in said:
        print(line)
    if faults:
        sys.exit("\n".join(f"build.py: {fault}" for fault in faults))


if __name__ == "__main__":
    main()
