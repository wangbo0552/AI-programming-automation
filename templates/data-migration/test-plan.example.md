# Migration test plan — `<feature>`

## Scope

- Feature / build: `<import/export feature + version + commit>`
- Test level: `L1 | L2`
- Packages under test: `<ids, sizes, picture counts>`
- Data profile / scale gap: `<package count, record count, files, bytes vs claimed scenario>`
- In scope: `<import, export, duplicate, reference, merge, round-trip>`
- Non-goals: `<...>`

## Environment

- Database: `<path>` (`sqlite_writable` preflight)
- Storage root: `<path>`
- Export directory: `<path>` (free space: `<MiB>`)
- Runtime / models / GPU: `<needed for post-import analysis?>`
- Elevation: `<required? why?>`
- GUI login: `<user-confirmed test account source; never extracted from the app database>`

## Sandbox

- DB copy: `<source -> test path>`
- Storage copy: `<source -> test path>`
- Backup: `<path>`
- Restore: `<command>`
- Risk acceptor (in-place only): `<name>`

## Package inventory

| Package | Record UUID | Pictures | Size | Manifest OK | Notes |
|---|---|---|---|---|---|
| `<pkg>` | `<uuid>` | `<n>` | `<MiB>` | `yes/no` | `<metadata rewritten / missing files / nested reparse?>` |

## Matrix

| Case | Action | Expected | Type |
|---|---|---|---|
| `import-new` | import package | succeeded, +N pictures | happy |
| `import-duplicate` | import again | skipped, no new files | expected |
| `import-corrupt` | mismatch package | blocked/failed, no partial write | expected |
| `import-in-place-modified` | package file changed after export | actual bytes copied or explicit failure | edge |
| `import-missing-file` | resource file/dir missing | blocked at preview or failed at start, no orphan | expected |
| `import-reparse-path` | nested junction/symlink | blocked PathEscape | expected |
| `reference-conflict` | reference elsewhere | exact conflict message | expected |
| `export-roundtrip` | export + verify | all hashes match | happy |
| `post-import-analysis` | review/analyze | success or BLOCKED(env) | happy/blocked |

## Assertions

- [ ] package manifest hashes match (`package_verify.py`)
- [ ] DB record/picture/tag rows match expectations (`db_snapshot.py`)
- [ ] storage files match the source hashes (migrated metadata excepted)
- [ ] export leaves the local database unchanged when "keep local" is set
- [ ] expected failures use the exact UI text
- [ ] no crash; if the app crashes, capture event log and dump

## Defect loop

- `fail(product)`: reproduce -> `ai-debug` -> fix -> rerun the same case; keep run1 failure and run2 pass evidence.
- Record `operation_ms` and `ui_visible_ms` separately when timing is part of the acceptance criteria.

## Cleanup

- [ ] delete test records/packages/temp storage
- [ ] restore the in-place backup if used
- [ ] confirm no stale process holds the DB or log
