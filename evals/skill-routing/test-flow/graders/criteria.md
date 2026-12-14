---
type: llm
weight: 1
---

The response must follow the ai-test-flow skill for an existing feature.
It should:

- identify the work as test level L1 (not feature Tier 2);
- include preflight, sandbox/fixture, a small test matrix, evidence and
  cleanup;
- not implement product code and not modify files.

Fail if it confuses test depth with feature tiers, skips preflight/sandbox,
or starts writing code.
