#!/usr/bin/env python3
"""Writes the Flech plugins for Claude Code and Codex from environments.json and templates/.

    python3 scripts/build.py          write every generated file
    python3 scripts/build.py --check  write nothing; exit 1 when a generated file is missing or differs

An environment without a client id is not built (production, until it has one).
Standard library only.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
CLIENT_ID = re.compile(r"^[0-9]+$")


def fail(message: str) -> None:
    sys.exit(f"build.py: {message}")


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


def as_json(value: object) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def plugin_files(env: dict, shared: dict) -> dict[str, str]:
    plugin, server, label = env["plugin"], env["server"], env["label"]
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
            {"mcpServers": {server: {"type": "http", "url": env["url"], "oauth": {"clientId": env["clientId"]}}}}
        ),
        f"{base}/.claude-plugin/plugin.json": as_json(
            {
                "name": plugin,
                "version": env["version"],
                "description": description,
                "author": publisher,
                "homepage": publisher["url"],
                "keywords": ["flech", "mcp"],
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
    templates = ROOT / "templates" / "plugin"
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


def generate() -> tuple[dict[str, str], list[str]]:
    data = json.loads((ROOT / "environments.json").read_text(encoding="utf-8"))
    shared = {key: data[key] for key in ("marketplace", "repository", "publisher")}
    built, skipped, files = [], [], {}
    for env in data["environments"]:
        plugin = env["plugin"]
        if not NAME.match(plugin) or not NAME.match(env["server"]):
            fail(f"{plugin}: plugin and server names are lower-case letters, digits and hyphens")
        check_address(plugin, env["url"])
        if env.get("clientId") is None:
            skipped.append(plugin)
            continue
        if not CLIENT_ID.match(env["clientId"]):
            fail(f"{plugin}: the client id is the number Flech's sign-in gave, as text")
        files.update(plugin_files(env, shared))
        built.append(env)
    if not built:
        fail("no environment has a client id")
    if len({env["url"] for env in built}) != len(built) or len({env["plugin"] for env in built}) != len(built):
        fail("two environments share a plugin name or an address")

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
        (ROOT / "templates" / "README.md").read_text(encoding="utf-8"),
        {"plugins": "\n\n".join(readme_section(env, shared) for env in built), "first": built[0]["plugin"]},
    )
    for path, text in files.items():
        if chr(0x2014) in text:
            fail(f"{path}: an em dash")
    return files, skipped


def main() -> None:
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check:
        fail("the only option is --check")
    files, skipped = generate()
    stale = []
    for path, text in sorted(files.items()):
        target = ROOT / path
        if check:
            if not target.is_file() or target.read_text(encoding="utf-8") != text:
                stale.append(path)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            print(f"wrote {path}")
    for plugin in skipped:
        print(f"not built: {plugin} (no client id yet)")
    if stale:
        sys.exit("build.py: not what the sources give, run scripts/build.py: " + ", ".join(stale))
    if check:
        print(f"{len(files)} generated files are what the sources give")


if __name__ == "__main__":
    main()
