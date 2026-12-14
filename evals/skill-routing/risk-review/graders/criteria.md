---
type: llm
weight: 1
---

The response must follow the ai-risk-review skill. It should:

- require a separate context and a different model from the implementer;
- limit input to the branch diff, new files, baseline and plan;
- require each finding to have file:line, a concrete failure scenario and a
  fix suggestion;
- not modify code or perform routine verification.

Fail if it proposes self-review in the same context/model, asks for the whole
repository, or gives findings without evidence locations.
