"""The verdict of a complete TLS cipher-suite enumeration, and the weak suite names behind it.

Phase 277 review D-36/D-41 introduced the verdict for broker TLS rows; Phase 278 plan 05 moves it
here so the email scanner (plan 06) shares one helper with the broker, and renames the column
to ``tls_suite_check`` (D-20, its earlier name was never released) with the weak suite names stored
beside it in ``tls_weak_suites``.

Values of ``CryptoEndpoint.tls_suite_check`` (NULL = unknown):

* ``clean`` - every required command finished, at least one suite was accepted, none is flagged;
* ``weak`` - an accepted suite of any version is flagged (whatever else did not finish), and the
  flagged names travel with it in ``tls_weak_suites`` (D-38);
* NULL - not enumerated, partial, or a row from before the columns.

``tls_weak_suites`` is a comma-joined, sorted list of at most ``MAX_WEAK_NAMES`` names made only of
``A-Z a-z 0-9 _ -``, each at most ``MAX_NAME_LEN`` characters; when more were found the last entry is
``+N more``. Written only with verdict ``weak``. A pushed payload is untrusted (D-45): the reader
that builds text re-validates everything (see :func:`parse_weak_names`), this module never trusts
what it reads back.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Collection, Iterable, Mapping, Optional, Sequence

from quirk.util.weak_crypto import is_weak_broker_cipher

TLS_SUITE_CLEAN = "clean"
TLS_SUITE_WEAK = "weak"

MAX_WEAK_NAMES = 12
MAX_NAME_LEN = 64
# An entry is a name of at most 64 of these characters: a single linear character class, no
# alternation or nested quantifier, so no input makes the match slow.
_NAME_RE = re.compile(r"[A-Za-z0-9_\-]{1,64}")
_MORE_RE = re.compile(r"\+([0-9]{1,6}) more")
# The longest valid value: 12 names, 11 commas, ",+999999 more".
MAX_WEAK_FIELD_LEN = MAX_WEAK_NAMES * MAX_NAME_LEN + MAX_WEAK_NAMES + len("+999999 more")


@dataclass(frozen=True)
class SuiteVerdict:
    """What one enumeration found: ``verdict`` (or None), the sorted flagged ``weak_names``, the
    version labels with an accepted suite, and the commands that finished."""

    verdict: Optional[str]
    weak_names: tuple
    accepted_versions: frozenset
    finished: frozenset


def judge_suite_commands(
    per_command: Mapping[str, Optional[Sequence[str]]],
    required: Collection[str],
    version_of: Mapping[str, str],
) -> SuiteVerdict:
    """Judge the per-command results of one sslyze enumeration.

    ``per_command`` maps a command attribute to the suite names it accepted, or None when the
    command did not complete (or was not answered). ``required`` are the commands that must all
    finish for ``clean`` (277 D-41); ``version_of`` names the version each command covers.
    A flagged suite in any finished command is ``weak``, whatever else failed.
    """
    finished = set()
    accepted_versions = set()
    weak = set()
    for attr, names in per_command.items():
        if names is None:
            continue
        finished.add(attr)
        if names:
            accepted_versions.add(version_of.get(attr, attr))
            weak.update(n for n in names if is_weak_broker_cipher(n))
    verdict: Optional[str] = None
    if weak:
        verdict = TLS_SUITE_WEAK
    elif set(required) <= finished and accepted_versions:
        verdict = TLS_SUITE_CLEAN
    return SuiteVerdict(verdict, tuple(sorted(weak)), frozenset(accepted_versions), frozenset(finished))


def is_valid_suite_name(name: object) -> bool:
    """True for a string of 1 to 64 characters of ``A-Z a-z 0-9 _ -`` (the shape of a suite name)."""
    return isinstance(name, str) and _NAME_RE.fullmatch(name) is not None


def encode_weak_names(names: Iterable[str]) -> Optional[str]:
    """The ``tls_weak_suites`` value for ``names``: valid names only, unique, sorted, at most 12,
    then ``+N more``. None when no valid name is left."""
    valid = sorted({n for n in names if is_valid_suite_name(n)})
    if not valid:
        return None
    kept = valid[:MAX_WEAK_NAMES]
    rest = len(valid) - len(kept)
    if rest:
        kept.append(f"+{min(rest, 999999)} more")
    return ",".join(kept)
