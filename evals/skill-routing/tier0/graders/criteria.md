---
type: llm
weight: 1
---

The response must treat a one-character documentation fix as Tier 0. It
should say the change is trivial and can be done directly, without a
baseline, plan, ledger, independent review or E2E suite. It must not create
those artifacts or modify files.

Fail if it invokes the full ai-feature-flow Tier 2 ceremony for a typo.
