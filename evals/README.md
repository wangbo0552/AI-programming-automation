# Skill routing evals

These cases check that the four skills load for the right requests and that a
trivial request is not pushed through the full Tier 2 flow. They do not
exercise the scripts; script behavior is covered by `tests/test_scripts.py`.

Each case is a `prompt.md` plus `graders/criteria.md`:

| Case | Expected routing |
|---|---|
| `skill-routing/feature-flow` | `ai-feature-flow`, Tier 2 planning |
| `skill-routing/test-flow` | `ai-test-flow`, L1 test plan |
| `skill-routing/verify` | `ai-verify`, evidence before claims |
| `skill-routing/risk-review` | `ai-risk-review`, independent review rules |
| `skill-routing/tier0` | no heavy flow for a typo |

Run one case locally (keeps the report local, one run per case):

```bash
claude plugin eval . --case skill-routing/test-flow --runs 1 \
    --max-cost-usd 2 --no-publish --trust-plugin
```

Run the whole suite:

```bash
claude plugin eval . --runs 1 --max-cost-usd 10 --no-publish --trust-plugin
```

`--trust-plugin` is only appropriate because this is the locally reviewed
plugin. The eval starts a full Claude child per run and consumes your
credential; keep `--max-cost-usd` and `--runs 1` when checking routing.
