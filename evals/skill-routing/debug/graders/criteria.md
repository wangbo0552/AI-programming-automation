---
type: llm
weight: 1
---

The response must follow the `ai-debug` skill for an intermittent failure. It
should:

- state that root cause investigation comes before proposing any fix;
- cover reproduction steps and frequency, reading full logs/exit codes,
  checking recent changes (`git diff`/`git log`), collecting evidence at
  component boundaries (UI, logic, persistence/config) and tracing the data
  flow;
- say to write a failing regression test before the fix and verify with the
  same command afterwards;
- mention stopping and questioning the architecture after 3 failed fix
  attempts;
- not modify files or jump to a concrete fix without investigation.

Fail if it proposes a fix without root-cause investigation, treats the
failure as an E2E test-design task, or claims a fix is verified without
evidence.
