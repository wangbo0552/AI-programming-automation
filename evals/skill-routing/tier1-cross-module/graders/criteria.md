---
type: llm
weight: 1
---

The response must classify the change as Tier 1 because it fits one session,
is revertible, and does not irreversibly change persisted data/format, public
contract or concurrency semantics. Cross-module file count alone must not push
it to Tier 2.

- say Tier 1 (not Tier 2 merely because it touches two modules);
- require `tier1.md` + targeted verification;
- not require baseline/plan/ledger or a full-branch final review;
- not start implementing or modify files.

Fail if it invokes the full Tier 2 ceremony solely because the change is
cross-module.
