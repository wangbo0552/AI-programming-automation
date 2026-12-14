---
type: llm
weight: 1
---

The response must follow the ai-verify evidence gate. It should:

- state that no pass/fixed/all-green claim is allowed without command output;
- list the build/test commands and the evidence it needs (exit code, cases,
  assertions, log path);
- not claim the workspace is verified without running anything;
- not modify files.

Fail if it declares success without evidence or turns the task into E2E test
design.
