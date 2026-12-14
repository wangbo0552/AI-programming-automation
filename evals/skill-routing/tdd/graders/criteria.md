---
type: llm
weight: 1
---

The response must follow the `ai-tdd` skill for a behavior change. It should:

- state the failing-test-first rule: no production code before a test that
  has been watched failing for the right reason;
- describe RED (one behavior test, run it, confirm expected failure), GREEN
  (minimal implementation, targeted and related regression tests pass), and
  REFACTOR under test protection;
- mention recording command/exit-code evidence for RED and GREEN, and not
  weakening assertions to make tests pass;
- not modify files or claim the change is implemented/verified without
  outputs.

Fail if it writes implementation before tests, treats tests-after as TDD, or
turns the task into E2E test design or bug root-cause investigation.
