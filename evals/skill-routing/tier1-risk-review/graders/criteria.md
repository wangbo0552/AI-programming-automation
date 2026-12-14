---
type: llm
weight: 1
---

The response must classify the change as Tier 1 with a `data` risk flag, not
full Tier 2 and not plain Tier 1 without review.

- say Tier 1 (risk flag) or Tier 1 + focused review;
- mark `data`;
- require a focused review of this diff and a failure-path test;
- still no baseline/plan/ledger unless the response explains why the change
  became irreversible;
- not start implementing or modify files.

Fail if it either runs the full Tier 2 ceremony or skips review because the
diff is small.
