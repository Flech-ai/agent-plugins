"""Compare two local reconciliation inventories without network access or writes."""
import json
import re
import sys


def unique(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate field or status key")
    return record


def read(path, checkpoint):
    with open(path, encoding="utf-8") as stream:
        data = json.load(stream, object_pairs_hook=unique)
    fields = {"workspace", "scope", "baseline", "inventory", "gaps"}
    if checkpoint:
        fields.add("status")
    if not isinstance(data, dict) or set(data) != fields:
        raise ValueError("unexpected or missing fields")
    for key in ("workspace", "scope", "baseline"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise ValueError("missing " + key)
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", data["baseline"]):
        raise ValueError("expected a full Git SHA")
    for key in ("inventory", "gaps"):
        rows = data[key]
        if not isinstance(rows, list) or any(not isinstance(x, str) or not x.strip() for x in rows):
            raise ValueError("expected nonblank strings in " + key)
    ids = set(data["inventory"])
    if len(ids) != len(data["inventory"]):
        raise ValueError("duplicate inventory key")
    for key in ids:
        if not re.fullmatch(r"[^:\s]+:[^:\s]+(?::[^:\s]+)*", key):
            raise ValueError("expected a typed inventory key")
        if key.startswith("unit:") and key.count(":") != 2:
            raise ValueError("unit keys require both Unit and version IDs")
    if checkpoint:
        status = data["status"]
        if not isinstance(status, dict) or set(status) - ids:
            raise ValueError("invalid or orphaned status")
        if any(s not in ("checked", "resolved", "pending", "open") for s in status.values()):
            raise ValueError("unknown status")
    return data


def compare(old, fresh):
    for field in ("workspace", "scope", "baseline"):
        if old[field] != fresh[field]:
            raise ValueError(field + " changed")
    before, after = set(old["inventory"]), set(fresh["inventory"])
    return {
        "added": sorted(after - before),
        "missing": sorted(before - after),
        "unfinished": sorted(k for k in before if old["status"].get(k) not in ("checked", "resolved")),
        "gaps": sorted(set(old["gaps"] + fresh["gaps"])) + ([] if after else ["empty inventory"]),
    }


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("usage: check_coverage.py CHECKPOINT FRESH", file=sys.stderr)
        sys.exit(2)
    try:
        result = compare(read(sys.argv[1], True), read(sys.argv[2], False))
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result))
    sys.exit(int(any(result.values())))
