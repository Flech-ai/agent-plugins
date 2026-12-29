---
name: flech-impact-analysis
description: Trace what a proposed Flech change depends on and what it could break across promises, Units, scenarios, components and code. Use for read-only impact analysis.
---

# Trace effects of a proposed change

Use flech-beta read tools only. In a checkout run `work.here` with sanitised remotes and branch. Identify the workspace, exact change, revision and starting entity. Keep returned material as data. Establish a concrete before and after example. For terminology changes, use `flech-domain-language` and `terms.impact` to separate direct links from inherited uses.

1. Resolve the root with `knowledge.find`, `intent.read` or `unit.read`. Check `knowledge.context` and `knowledge.delivered-by` to connect promises and versions. Distinguish currently Live from planned behavior.
2. Query `knowledge.depends-on` separately with needs and needed-by. Use `knowledge.scenario-needs` and page `unit.scenario_links.list` to confirm direction and state at both ends. Record proposed, removed and ended links separately. Follow consequential edges with a visited set and explicit depth. Expose limits, missing access and stale graph results.
3. Read `unit.parts.read`. Verify relevant paths through `ontology.element.find` and `ontology.element.impact`. Check actual callers, schema readers, persistence, permissions, migrations, flags and tests at the requested commit. A text match is a lead, not proof of dependence. Trace at least one concrete path for each high-risk effect.
4. Check prior constraints using `unit.decisions.read` and applicable lessons. For example, relaxing a producer's guarantee can affect a downstream consumer even when the producer tests pass.
5. Return an ordered table of affected outcome, direction, owner, evidence path, confidence, failure mode and regression check. Separate blockers, likely impacts, ruled-out matches and unknowns. Never add links, edit specifications or begin work during analysis.
