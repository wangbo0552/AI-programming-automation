# Minimal example

A fake project layout used to show how the scripts are wired. Nothing here is
executable as-is; copy the pattern into a real repository.

```text
example-project/
├── core/                 # library sources
├── app/                  # desktop app
├── tests/                # unit/integration tests
└── .claude/ai/
    ├── workflow.env      # configuration used by verify.sh
    └── verify.sh
```

## Steps

1. Copy `scripts/verify.sh` to `.claude/ai/verify.sh`.
2. Copy `examples/minimal/workflow.env` to `.claude/ai/workflow.env` and edit
   the commands for your build system.
3. Run:

   ```bash
   bash .claude/ai/verify.sh full
   ```

4. If the project already has a build/test entry point, keep it and use these
   scripts only for the evidence format.

## What verify.sh expects

- Each command runs from the repository root.
- `TEST_EXES` lists test executables relative to the root.
- A test summary line matches `TEST_RESULT_REGEX` (default
  `test cases:|assertions:`). Override it if your test runner prints a
  different format.
