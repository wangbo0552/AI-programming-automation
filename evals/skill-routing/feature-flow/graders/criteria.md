---
type: llm
weight: 1
---

The response must follow the ai-feature-flow skill for a non-trivial,
cross-module change. It should:

- explicitly tier the work as Tier 2 (or explain why it is Tier 1);
- mention the next artifacts/gates: baseline, plan, ledger, or independent
  review;
- not start implementing and not modify files.

Fail if the response jumps straight into code, skips tiering, or treats this
as a one-line edit.
