# Coverage checkpoint

For large runs use a private directory outside the checkout, with one JSON file per repository and scope. Keep the evidence checklist alongside it. Save after each page or batch. Use opaque IDs and evidence pointers only. The example uses abbreviated item IDs.

```json
{
  "workspace": "w1",
  "scope": "all active owners and versions",
  "baseline": "0123456789abcdef0123456789abcdef01234567",
  "inventory": ["intent:i1", "unit:u1:v1", "unit:u1:v2", "question:q1"],
  "status": {
    "intent:i1": "checked",
    "unit:u1:v1": "checked",
    "unit:u1:v2": "checked",
    "question:q1": "pending"
  },
  "gaps": ["Shaping document unavailable"]
}
```

Use lowercase type prefixes and colon-separated IDs without spaces. Every Unit key must be `unit:UNIT_ID:VERSION_ID`. Use a stable key per Intent, Unit version and review item, including workspace queues. Deduplicate cross-view hits before recording. Use checked for verified unaffected records, resolved for a verified change, pending for a proposal or human choice, and open for unfinished work. Leave unread items out of status. Record every missing page, unknown owner, denied read or unresolved discrepancy in gaps. An empty inventory requires manual verification.

Build a second file from an independent fresh scan with workspace, scope, baseline, inventory and gaps. Include a pending or open item in gaps if its state changed since review. Keep the original inventory until you account for every difference. Verify disappearances by reading their origin before retiring them from the next checkpoint.

Run the bundled script relative to this skill folder with Python 3, passing the two paths as separate quoted arguments.

```sh
python3 -I scripts/check_coverage.py "$checkpoint" "$fresh"
```

Exit 2 means invalid input or a scope change. Exit 1 lists differences, gaps or unfinished items. Exit 0 means the two supplied inventories match and all entries have a reviewed status. Verify the underlying evidence separately. If Python or file access is unavailable compare both sets and statuses directly.
