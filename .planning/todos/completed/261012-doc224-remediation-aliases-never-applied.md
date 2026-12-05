---
type: todo
created: 2026-10-12
source: Phase 224 doc-claim ledger (DOC-04, D-10); ledger rows DCL-CONFIG-A-* (configuration.md Remediation Aliases)
priority: medium
area: quirk/config.py, quirk/intelligence/closure.py, quirk/intelligence/burndown.py
status: pending
resolves_phase: 249
owner: "999.133"
---

# `remediation_aliases` is parsed into `AppConfig` but no code reads it

`config_from_dict` builds `AppConfig.remediation_aliases` (`quirk/config.py`), and `tests/test_remediation_aliases_config.py`
checks the parsing rules, but `grep -rn "remediation_aliases\|\.aliases" quirk run_scan.py --include='*.py'` finds no
consumer outside `quirk/config.py`: the re-scan burndown/closure code (`quirk/intelligence/burndown.py`,
`closure.py`) never applies the mapping, so a finding that moved between identities is still reported as two
unrelated findings whatever the operator wrote. The old `docs/configuration.md` described the key as the mechanism
that lets "re-scan burndown match findings that moved"; the doc now says it is parsed and validated only.

- [ ] Decide: wire the alias map into the burndown/closure identity matching (the original Phase 179 intent), or
      mark the key reserved.
- [ ] If wired, add a burndown test where an aliased host's finding is matched across two scans.
- [ ] Then restore the behaviour description in `docs/configuration.md` (Remediation Aliases) and add it to the
      operators guide's burndown section.

## Feasibility & Effort

**CONFIRMED** by the negative grep above (re-run it before starting). Effort **M**: the identity-matching code needs
an alias-normalising step on both scan sides plus tests. Unknown: whether a consumer exists in a branch not merged
here; check `git log --all -S"remediation_aliases"` first. A short spike reading `closure.py` is worthwhile.

## Resolution

Closed 2026-12-05 by Phase 249 (Dead-Setting Truth). Aliases are validated at load (a5bb9cbf) and applied one hop in closure and burndown (1d6653af; CR-01 collision fix 37a1e062). Trends is not covered: 261204-trends-ignores-remediation-aliases. Dashboard home owed by Phase 250. Merged via PR #118 (merge cdc62ec3). Evidence: tests/test_remediation_aliases_closure.py.
