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

from quirk.util.weak_crypto import (
    WEAK_KIND_BROKEN_CIPHER,
    WEAK_KIND_EXPORT,
    WEAK_KIND_NO_AUTHENTICATION,
    WEAK_KIND_NO_ENCRYPTION,
    WEAK_KIND_NO_FORWARD_SECRECY,
    WEAK_KIND_ORDER,
    is_rsa_key_exchange_suite,
    is_weak_tls_suite,
    weak_tls_suite_algorithms,
    weak_tls_suite_kinds,
)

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
            weak.update(n for n in names if is_weak_tls_suite(n))
    verdict: Optional[str] = None
    if weak:
        verdict = TLS_SUITE_WEAK
    elif set(required) <= finished and accepted_versions:
        verdict = TLS_SUITE_CLEAN
    return SuiteVerdict(verdict, tuple(sorted(weak)), frozenset(accepted_versions), frozenset(finished))


def is_valid_suite_name(name: object) -> bool:
    """True for a string of 1 to 64 characters of ``A-Z a-z 0-9 _ -`` (the shape of a suite name)."""
    return isinstance(name, str) and _NAME_RE.fullmatch(name) is not None


def encode_weak_names(names: Iterable[str], more: int = 0) -> Optional[str]:
    """The ``tls_weak_suites`` value for ``names``: valid names only, unique, sorted, at most 12,
    then ``+N more`` (N counts the valid names beyond twelve plus ``more``, a count a caller already
    holds; it is a lower bound). None when no valid name is left."""
    valid = sorted({n for n in names if is_valid_suite_name(n)})
    if not valid:
        return None
    kept = valid[:MAX_WEAK_NAMES]
    rest = max(0, len(valid) - len(kept)) + max(0, int(more))
    if rest:
        kept.append(f"+{min(rest, 999999)} more")
    return ",".join(kept)


def parse_weak_names(raw: object) -> tuple:
    """Read a stored ``tls_weak_suites`` value back: ``(names, more)``.

    The value may come from a pushed payload, so nothing in it is trusted (D-45): the text is cut
    at the longest valid length before it is split, a piece that the cut may have shortened is
    dropped, only entries that are valid suite names the shared predicate flags are kept (at most
    12, sorted, unique), and ``more`` is the number of a well-formed ``+N more`` entry (0 when
    there is none). Everything else is left out. Linear in the cut length, nothing is logged.
    """
    if not isinstance(raw, str) or not raw:
        return (), 0
    cut = len(raw) > MAX_WEAK_FIELD_LEN
    pieces = raw[:MAX_WEAK_FIELD_LEN].split(",")
    if cut:
        pieces = pieces[:-1]
    names = set()
    more = 0
    for piece in pieces:
        m = _MORE_RE.fullmatch(piece)
        if m:
            more = max(more, int(m.group(1)))
        elif len(names) < MAX_WEAK_NAMES and is_valid_suite_name(piece) and is_weak_tls_suite(piece):
            names.add(piece)
    return tuple(sorted(names)), more


def union_weak_names(values: Iterable[object], stored_suites: Iterable[object] = ()) -> Optional[str]:
    """One ``tls_weak_suites`` value from the stored values of several rows plus every stored suite
    among ``stored_suites`` that the shared predicate flags (D-38): an unflagged suite is never
    added, an invalid value is ignored."""
    names = set()
    more = 0
    for value in values:
        got, n = parse_weak_names(value)
        names.update(got)
        more = max(more, n)
    for suite in stored_suites:
        if is_valid_suite_name(suite) and is_weak_tls_suite(suite):
            names.add(suite)
    return encode_weak_names(names, more)


# ---------------------------------------------------------------------------
# Finding text (Phase 278 D-18, D-35, D-38, D-45)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class WeakSuiteText:
    """Description, recommendation and quantum fields of the "Weak cipher suite" finding."""

    description: str
    recommendation: str
    quantum_vulnerable: bool
    quantum_risk: str


# Lead phrases, in order of seriousness. The lead sentence is first and short on purpose: HTML and
# PDF cut a description at 200 characters (120 in Top Findings), so the most important fact comes first.
_LEAD = {
    WEAK_KIND_NO_ENCRYPTION: "no encryption",
    WEAK_KIND_NO_AUTHENTICATION: "no server authentication",
    WEAK_KIND_EXPORT: "export-grade",
    WEAK_KIND_BROKEN_CIPHER: "broken cipher or hash",
    WEAK_KIND_NO_FORWARD_SECRECY: "no forward secrecy",
}
_CONSEQUENCE = {
    WEAK_KIND_NO_ENCRYPTION: "NULL suites do not encrypt, so traffic using them can be read and changed by anyone on the network path.",
    WEAK_KIND_NO_AUTHENTICATION: "Anonymous suites do not authenticate the server, so anyone in the path can pose as it.",
    WEAK_KIND_EXPORT: "Export-grade suites use deliberately weakened keys and can be broken.",
}
_QUANTUM = {
    "rsa": "RSA key exchange is vulnerable to Shor's algorithm: a sufficiently powerful quantum computer can recover the key and decrypt recorded sessions.",
    "dh": "Diffie-Hellman key exchange is vulnerable to Shor's algorithm: a quantum adversary can solve the discrete log problem on recorded sessions.",
    WEAK_KIND_BROKEN_CIPHER: "Broken ciphers and hashes are weak classically already; Grover's algorithm only weakens them further.",
    WEAK_KIND_NO_ENCRYPTION: "Not a quantum risk: NULL suites send data unencrypted today, and a post-quantum algorithm does not change that.",
    WEAK_KIND_NO_AUTHENTICATION: "Not a quantum risk: anonymous suites authenticate nobody, so no quantum computer is needed to impersonate the server.",
    WEAK_KIND_EXPORT: "Export-grade key material can be broken classically today; quantum acceleration only makes recovery faster.",
}
_NO_NAMES_QUANTUM = "Not determined: the names of the weak suites were not recorded."


def collect_weak_suites(rows: Iterable[object]) -> tuple:
    """``(names, more, stronger_stored)`` for the TLS rows of one host:port.

    ``names``: the validated weak suite names of every row (``tls_weak_suites``, re-validated
    here because a pushed payload is untrusted, D-45) plus each stored suite the shared predicate
    flags, sorted, at most 12. ``more``: the well-formed ``+N more`` count. ``stronger_stored``:
    some row stored a suite and none stored a flagged one, so the row's own suite is better than
    the weak ones that were also accepted. An unflagged suite is never named (D-38).
    """
    names = set()
    more = 0
    stored = []
    for row in rows:
        got, n = parse_weak_names(getattr(row, "tls_weak_suites", None))
        names.update(got)
        more = max(more, n)
        suite = getattr(row, "cipher_suite", None)
        if isinstance(suite, str) and suite:
            stored.append(suite)
            if is_valid_suite_name(suite) and is_weak_tls_suite(suite):
                names.add(suite)
    stronger = bool(stored) and not any(is_weak_tls_suite(s) for s in stored)
    ordered = tuple(sorted(names))[:MAX_WEAK_NAMES]
    return ordered, max(more, len(names) - len(ordered)), stronger


def weak_suite_text(rows: Iterable[object]) -> WeakSuiteText:
    """The finding text for the weak suites the given rows (one host:port) accepted.

    True for the kind of suite found: it names the suites and says they were accepted, then one
    sentence per kind present. It never says RSA key exchange or lost forward secrecy about an
    ECDHE or DHE suite, names no unflagged suite, and says a stronger suite is also offered when
    the stored suite is better. When no valid name is left it says the names were not recorded.
    """
    names, more, stronger = collect_weak_suites(rows)
    kinds = set()
    algorithms = []
    rsa = dh = False
    for n in names:
        kinds |= weak_tls_suite_kinds(n)
        for a in weak_tls_suite_algorithms(n):
            if a not in algorithms:
                algorithms.append(a)
        if is_rsa_key_exchange_suite(n):
            rsa = True
        elif WEAK_KIND_NO_FORWARD_SECRECY in weak_tls_suite_kinds(n):
            dh = True
    order = [k for k in WEAK_KIND_ORDER if k in kinds]
    if not names:
        description = (
            "Accepts weak TLS suites; their names were not recorded. A weak suite may lack "
            "encryption or server authentication, use a broken cipher or give no forward secrecy."
        )
        recommendation = (
            "Disable the weak cipher suites the server accepts; offer only TLS 1.2 with ECDHE and "
            "AES-GCM or CHACHA20-POLY1305, and TLS 1.3, then scan again."
        )
        return WeakSuiteText(description, recommendation, False, _NO_NAMES_QUANTUM)

    phrases = [_LEAD[k] for k in order]
    if WEAK_KIND_NO_FORWARD_SECRECY in kinds:
        phrases[-1] = ("RSA key exchange (no forward secrecy)" if rsa else "static key exchange (no forward secrecy)")
    lead = "Accepts weak TLS suites: " + ", ".join(phrases) + "."
    listed = ", ".join(names) + (f" (and {more} more)" if more else "")
    parts = [lead, f"Accepted: {listed}."]
    if stronger:
        parts.append("A stronger suite is also offered, but the weak ones remain available to any client that proposes them.")
    for k in order:
        if k in _CONSEQUENCE:
            parts.append(_CONSEQUENCE[k])
        elif k == WEAK_KIND_BROKEN_CIPHER:
            parts.append(
                (", ".join(algorithms) if algorithms else "The algorithms") + " "
                + ("is" if len(algorithms) == 1 else "are") + " broken or too weak to protect traffic."
            )
        elif k == WEAK_KIND_NO_FORWARD_SECRECY:
            parts.append(
                "RSA key exchange gives no forward secrecy (a stolen server key exposes recorded sessions) and is quantum-vulnerable."
                if rsa and not dh else
                "A static key exchange gives no forward secrecy: a stolen server key exposes recorded sessions."
                + (" RSA key exchange is also quantum-vulnerable." if rsa else "")
            )
    recommendation = (
        "Disable the weak suites named above; offer only TLS 1.2 with ECDHE and AES-GCM or "
        "CHACHA20-POLY1305, and TLS 1.3."
    )
    if WEAK_KIND_NO_FORWARD_SECRECY in kinds:
        recommendation += " Plan migration of the key exchange to ML-KEM (FIPS 203)."
    q = []
    if rsa:
        q.append(_QUANTUM["rsa"])
    elif dh:
        q.append(_QUANTUM["dh"])
    for k in (WEAK_KIND_BROKEN_CIPHER, WEAK_KIND_NO_ENCRYPTION, WEAK_KIND_NO_AUTHENTICATION, WEAK_KIND_EXPORT):
        if k in kinds:
            q.append(_QUANTUM[k])
    return WeakSuiteText(" ".join(parts), recommendation, rsa or dh, " ".join(q) or _NO_NAMES_QUANTUM)
