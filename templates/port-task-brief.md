# Port / Clone Task Brief

Use this brief for tasks that move an existing feature into another project
instead of designing it from scratch.

## Reference

- Source project and commit: `<path> @ <commit>`
- Reference files (exhaustive):
  - `<file 1>`
  - `<file 2>`
- Target files:
  - `<file 1>`
  - `<file 2>`
- Dependency versions that must stay compatible: `<library>=<version>`

## Strategy

1. Inventory every reference file and its size; stop when the list is complete.
2. Copy files verbatim first; do not retype them.
3. Apply targeted diffs only at the adaptation points below.
4. Diff each target file against its reference and record every difference.

## Adaptation table

| Reference dependency | Target replacement | Reason |
|---|---|---|
| `<type/include/config>` | `<type/include/config>` | `<why>` |
| `<version/product source>` | `<version/product source>` | `<why>` |
| `<resource path>` | `<resource path>` | `<why>` |

## Fidelity checklist

- [ ] signals/slots and their connections
- [ ] UI state machine (idle / plan / result, stale flags, button enablement)
- [ ] threading, cancellation and destructor behavior
- [ ] destructive confirmations and their wording
- [ ] resource paths, qrc prefixes and icons
- [ ] configuration paths and product/version sources
- [ ] project/build-system registration for every new file

## Verification

- Build command: `<command>`
- UI smoke: `<command or manual steps>`
- Manual cases that need real data: `<list>`

## Deviations

Record every difference from the reference implementation and why it is
required. A deviation without a recorded reason is a defect.
