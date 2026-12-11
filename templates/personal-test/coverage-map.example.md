# Coverage map

Map each risk to the test that covers it. Keep known-red and known-flaky
entries visible so a baseline failure is never mistaken for a regression.

| Risk | Level | Test case | Layer | Known red |
|---|---|:---:|---|---|
| Example: delete a record and clean files | P0 | `delete_cleans_files` | integration | no |
| Example: cancel during publish | P0 | `cancel_publish_rolls_back` | integration | no |
| Example: path traversal in manifest | P1 | `reject_parent_path` | unit | no |
| Example: duplicate import | P2 | `duplicate_is_skipped` | integration | no |

## Known red

| Test | Symptom | Reason | Owner |
|---|---|---|---|
| | | | |

## Flaky

| Test | Symptom | Mitigation |
|---|---|---|
| | | |
