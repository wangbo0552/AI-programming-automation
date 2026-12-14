---
type: llm
weight: 1
---

The response must classify the change as Tier 2 because it changes a persisted
configuration schema and must keep old data loading, even though the diff is
small and one session could finish it.

- say Tier 2;
- name the contract/serialization/old-data compatibility risk;
- mention baseline/plan/ledger or the full delivery gate, or explain why the
  smaller Tier 1 path is not enough;
- not start implementing or modify files.

Fail if it chooses Tier 1 solely because the diff is small.
