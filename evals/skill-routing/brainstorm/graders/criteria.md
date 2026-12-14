---
type: llm
weight: 1
---

The response must follow the `ai-brainstorm` skill for unresolved product
decisions. It should:

- state that code/docs-answerable facts are checked first and only genuine
  product decisions are asked;
- ask the unresolved decisions in one focused batch, each with a recommended
  option and its impact, rather than an open-ended interrogation;
- distinguish what the user confirmed from assumptions/defaults;
- mention returning a decision record that feeds the plan (goals, non-goals,
  acceptance), without writing artifacts or implementing;
- not modify files or start coding.

Fail if it jumps straight into implementation, asks only vague questions
without recommendations, or claims decisions were confirmed that the user
never gave.
