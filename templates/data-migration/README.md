# Data migration test playbook

Use this folder with `ai-test-flow` for import/export, record migration,
reference-in-place and round-trip tests. It is a playbook, not a runner:
project-specific package formats and storage layouts belong in the product
repository's test adapter, not in this public plugin.

## Files

| File | Purpose |
|---|---|
| `README.md` | this playbook |
| `test-plan.example.md` | migration test plan skeleton |
| `cases.example.json` | import/export/round-trip case results consumed by `e2e_report.py` |

## Test layers

1. **Artifact**: manifests, required fields, version, sizes, SHA-256.
2. **Database**: row counts, ids, tags, storage paths, before/after snapshots.
3. **Behavior**: preview actions (import/skip/merge/blocked), result states,
   expected error text, counts and bytes.
4. **Environment**: models/GPU for post-import analysis, permissions, disk.

Run the cheaper layers first. A manifest/hash mismatch should fail before any
GUI is launched.

## Preflight

Use `templates/e2e/preflight.example.json` and add migration-specific checks:

- source package and manifest exist;
- target database is writable (`sqlite_writable`);
- storage root and export directory are writable;
- free space covers the package plus a safety margin;
- no stale app instance holds the database or log file;
- AI/analysis models and the required GPU capability are present if the test
  includes post-import analysis;
- profile the fixtures (package/record/file counts and bytes) and record any gap
  from the claimed scenario in the plan and report.

## Sandbox

- Copy the database and storage subtree; mutate only the copy.
- Keep a pre-test backup even for the copy.
- In-place tests must record: backup, restore command, risk acceptor, cleanup.
- Reference-in-place tests must leave the package folder intact; deleting it
  breaks the database references.
- Fixtures should cover files rewritten in place by analysis, missing files or
  directories, and nested junctions/symlinks when path safety is in scope.

## Test matrix

| Case | Input | Expected | Type |
|---|---|---|---|
| `import-new` | new package | success, counts/bytes match | happy |
| `import-duplicate` | record already present | skipped with reason | expected |
| `import-merge` | record plus new pictures | merge adds only new pictures | happy |
| `import-corrupt` | manifest/file mismatch | blocked or failed, no partial write | expected |
| `import-cancel` | cancel during copy | rollback, retryable, no orphan | failure |
| `reference-conflict` | record referenced elsewhere | expected conflict message | expected |
| `export-roundtrip` | export then verify hashes | all hashes match | happy |
| `export-modified-source` | metadata changed after export | re-manifest or explicit failure | edge |
| `post-import-analysis` | run analysis on imported data | success or explicit env block | happy/blocked |
| `restart-after-crash` | kill during publish | recovery is idempotent | recovery |

## Verification tools

In a project workspace the helper scripts live under `.claude/ai/` (the plugin
repository keeps their source under `scripts/`).

```bash
# artifact hashes (generate once, verify after import/export)
python .claude/ai/package_verify.py --root <package> --manifest manifest.json --json-out evidence/package.json

# database before/after
python .claude/ai/db_snapshot.py snapshot --db <db> --out evidence/db-before.json --full
python .claude/ai/db_snapshot.py diff --before evidence/db-before.json --after evidence/db-after.json

# merge case results
python .claude/ai/e2e_report.py --results cases.json --out-dir <run> --evidence-dir evidence

# or consume JSONL directly and keep private backups out of the evidence index
python .claude/ai/e2e_report.py --results-jsonl evidence/results.jsonl --out-dir <run> \
    --evidence-dir evidence --exclude "private/*"
```

## Expected failure wording

Record the exact message, not just "failed". Examples:

- duplicate: "All Pictures already exist locally";
- reference/mode conflict: "use Reference import instead";
- cross-package reference: "Identity conflict: Record is already referenced
  from another package";
- corrupted source: size/hash mismatch for the named file.

This makes the expected-failure cases assertable and prevents hang-on-modal
bugs in the harness.

## Cleanup

- Delete test records, packages and temporary storage subtrees.
- Remove the sandbox database and any test backups after the report is written.
- Confirm no stale process holds the database; a crashed process may keep the
  log file locked even after the UI is gone.
