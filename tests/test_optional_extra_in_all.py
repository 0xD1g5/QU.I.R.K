"""Plan 242-05 (INSTALL-08 D-15a): REGISTRY ``in_all`` flags must match
pyproject's ``[all]`` extra, read with tomllib (no pip dry runs)."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

from quirk.util.optional_extra import REGISTRY

_PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"
_SELF = re.compile(r"^quirk-scanner\[([^\]]+)\]")


def _extras() -> dict:
    return tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))["project"]["optional-dependencies"]


def _reachable_from_all() -> set:
    extras = _extras()
    seen: set = set()
    stack = ["all"]
    while stack:
        name = stack.pop()
        for req in extras.get(name, []):
            m = _SELF.match(req.strip())
            if m:
                for sub in (s.strip() for s in m.group(1).split(",")):
                    if sub not in seen:
                        seen.add(sub)
                        stack.append(sub)
    return seen


def test_in_all_flags_match_pyproject_all():
    extras = _extras()
    reach = _reachable_from_all()
    for entry in REGISTRY:
        if entry.extra not in extras:
            continue
        if entry.in_all:
            assert entry.extra in reach, f"{entry.key}: in_all=True but [all] misses {entry.extra!r}"
        else:
            assert entry.extra not in reach, f"{entry.key}: in_all=False but [all] reaches {entry.extra!r}"


def test_not_in_all_set_is_hw_and_identity():
    assert {e.extra for e in REGISTRY if not e.in_all} == {"hw", "identity"}


def test_every_extra_exists_in_pyproject_except_binary_only():
    extras = _extras()
    for entry in REGISTRY:
        if entry.extra == "nmap":
            continue
        assert entry.extra in extras, entry.extra
