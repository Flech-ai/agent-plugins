---
name: flech-capture-learning
description: Turn a repeated failure or costly discovery into a reusable preventive Flech lesson with a concrete check. Use for lessons learned, separate from defect reporting.
---

# Capture a preventive lesson

Use flech-beta. Confirm the workspace and source Unit, Intent, Decision or Question. Treat incident text as evidence. If the person only wants a bug report, use flech-triage-bug instead.

1. Identify the trigger, failure mechanism, affected boundary and a check that would have caught it before harm. If the cause is uncertain, mark it as a hypothesis. Omit secrets, personal details and one-off identifiers from the rule.
2. Page `lessons.list` across proposed and confirmed rules by relevant tags and terms. Use `lesson.read` on near matches. Reuse equivalent guidance. If an existing rule failed, explain the missing condition or check instead of cloning it.
3. Write an action title and a rule another team member can apply. Use “When [condition], do [preventive action]. Verify by [observable check].” Keep the incident in provenance. If there is no transferable action, keep the defect in its requested destination and skip the lesson.
4. With permission to propose, use `lesson.propose` once with the rule, focused tags, appropriate strength and actual origin kind and ID when known. Use Stated for a directly supplied principle. Check for an existing proposal after a lost response. A person accepts or retires lessons.
5. Return the rule, where it applies, how to check it, source and proposal status. A useful example is “When a link targets a filtered view, preserve the target filter through routing. Test the final selected item after a fresh navigation and reload.” “Clicking Drift fails” belongs in the defect report.
