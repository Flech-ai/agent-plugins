#!/usr/bin/env python3
"""Pin CONTEXT.md or check a private Flech review. Never write to the checkout."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import uuid


def git(*args):
    return subprocess.check_output(["git", *args])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pin(workspace):
    path = "CONTEXT.md"
    commit = git("rev-parse", "HEAD").decode().strip()
    remote = git("remote", "get-url", "origin").decode().strip()
    match = re.fullmatch(r"(?:https://|git@)([A-Za-z0-9.-]+)[:/]([\w./-]+)", remote)
    if not match:
        raise ValueError("Use a credential-free HTTPS or SSH origin.")
    repo = match[1].lower() + "/" + match[2].removesuffix(".git")
    blob = git("rev-parse", commit + ":" + path).decode().strip()
    source = git("cat-file", "blob", blob)
    if Path(path).is_symlink() or Path(path).read_bytes() != source or git("diff", "--cached", "--name-only", commit, "--", path):
        raise ValueError("CONTEXT.md differs from the pinned file. Compare local and staged changes first.")
    return dict(workspaceId=str(uuid.UUID(workspace)), repository=repo, path=path, commit=commit,
                blob=blob, digest=digest(source)), source.decode("utf-8")


def check(review, identity, source):
    if review.get("pin") != identity or review.get("digest") != identity["digest"] or review.get("workspaceId") != identity["workspaceId"]:
        raise ValueError("Workspace, repository, commit or source changed. Review the new base.")
    rows = review["rows"]
    if not rows or len({uuid.UUID(row["termId"]) for row in rows}) != len(rows):
        raise ValueError("Missing or repeated mapping.")
    locations = {row["line"] for row in rows}
    if len(locations) != len(rows) or not all(uuid.UUID(row["revisionId"]).int for row in rows):
        raise ValueError("Invalid revision set.")
    lines = source.splitlines(keepends=True)
    for change in review["changes"]:
        n = change["line"]
        if n not in locations or not (1 <= n <= len(lines)) or lines[n - 1] != change["before"]:
            raise ValueError("The comparison no longer fits the file.")
        if not change["after"].startswith("|") or len(change["after"].splitlines()) != 1:
            raise ValueError("Expected a single Markdown row.")
        lines[n - 1] = change["after"]
    text = "".join(lines)
    if text != review["candidate"] or digest(text.encode()) != review["candidateDigest"]:
        raise ValueError("The candidate differs from its comparison.")
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace")
    parser.add_argument("--review", type=Path)
    parser.add_argument("--candidate", type=Path)
    args = parser.parse_args()
    if args.candidate and not args.review:
        parser.error("--candidate requires --review")
    identity, source = pin(args.workspace)
    if not args.review:
        print(json.dumps(identity, indent=2))
        return
    text = check(json.loads(args.review.read_text(encoding="utf-8")), identity, source)
    sys.stdout.writelines(difflib.unified_diff(source.splitlines(True), text.splitlines(True), "CONTEXT.md", "reviewed/CONTEXT.md"))
    if args.candidate:
        if args.candidate.resolve().is_relative_to(Path.cwd().resolve()):
            raise ValueError("Choose a new candidate path outside the checkout.")
        with args.candidate.open("xb") as output:
            output.write(text.encode())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Review blocked. {error}")
