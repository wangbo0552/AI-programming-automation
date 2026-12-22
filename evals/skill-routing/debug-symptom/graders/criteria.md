---
type: llm
weight: 1
---

The response must route this UI symptom to the `ai-debug` skill and follow it.
It should:

- state that root-cause investigation comes before proposing any fix;
- treat "menu item not visible / right-click does nothing" as a runtime
  observation problem: launch the app or collect UIA/screenshot/event-log or
  temporary logging evidence to see what actually happened (menu created?
  action hidden or disabled? event received?) before reasoning from code alone;
- cover reproduction steps, reading logs/exit codes, checking recent changes
  (`git diff`/`git log`) and tracing the data flow to the source;
- mention a timebox: after 2 falsified hypotheses or 10 minutes without
  progress, report excluded causes and ask for one key piece of information;
- not modify files or jump to a concrete fix without investigation.

Fail if it proposes a code fix without runtime evidence, invents a root cause
from reading code only, or treats this as a test-suite design request.
