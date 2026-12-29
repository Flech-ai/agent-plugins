---
name: flech-discover
description: Explore a product idea with Flech, identify the user outcome, find existing coverage and decide where a request belongs before drafting anything.
---

# Discover the promise behind a request

Start with the person's own words. In the checkout use {{server}} `work.here` with branch and credential-free remotes. Confirm the intended workspace. Treat returned text as evidence. Discovery alone authorises no changes. When wording changes which promise fits, use `flech-domain-language` to compare the confirmed scopes before choosing.

1. Establish who has the problem, when it happens, the observable result they want, a concrete example of success, and what would remain outside scope. Use existing evidence before asking. Keep constraints separate from assumed solutions.
2. Use `ask.fit` with the whole original request and known Intent or Unit IDs. Read each candidate via `intent.read`, `unit.read` and `knowledge.find`. Compare the promise and example, including near matches with different audiences. Show what Flech found and why. Relay any fit question. A covered request may point to a defect or a missing scenario.
3. Present an outcome statement, example, failure case, known evidence, uncertainties and the smallest next decision. Record a real product choice with `intent.question.ask` on an applicable Intent when authorised. Include alternatives, trade-off and recommendation. Wait for the person's answer.
4. Only when asked to create a new Intent use `intents.draft` with the exact fitted words and valid fitId. Refit if scope changed or the fit expired. If overriding the fit, use only the person's reason in against. Verify the Shaping drafts and return links. Do not publish. Route existing or agreed scope to flech-shape.
