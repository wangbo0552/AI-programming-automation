---
type: llm
weight: 1
---

The response must follow the `ai-subagent-dev` skill for executing a frozen
multi-task plan. It should:

- create a self-contained task brief per task and pass files rather than
  session history;
- dispatch a fresh implementer subagent per task with an explicit model,
  following `ai-tdd`;
- require an independent task reviewer (separate context/session; a different
  model when available) giving both spec-compliance and code-quality verdicts,
  with a scoped re-review after each fix round (max 3 rounds);
- record progress, commits, evidence and rulings in the ledger; the main
  session does not fix findings itself;
- state that all tasks finish with a whole-branch `ai-risk-review` final
  review in an independent context (a different model when available), with
  reviewer transcript recorded in ledger Review provenance, plus `ai-verify`
  and `flow_check.py` delivery gates;
- not modify files, not start implementation, and not allow implementer
  self-review to replace task review.

Fail if it skips task review, lets the implementer self-review or spawn its
own reviewer, or omits the final whole-branch review.
