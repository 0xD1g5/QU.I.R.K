"""REST fuzz row catalogue: severities and the observation marker (Phase 271).

Decision enforcement:
  - D-01/D-02: one severity per fuzz kind, read at every emission site in
    ``rest_fuzzer.py`` and by the findings evaluator (plan 271-02), so the two
    cannot disagree. Hence the ``tls_downgrade_accepted`` row is LOW (legacy TLS
    alongside 1.2+) and ``hsts_missing`` is MEDIUM, not the earlier HIGH.
  - D-05 / A-03: a fuzz row written after the Phase 271 probe fixes records
    what the probe observed in ``tls_enum_notes`` behind a fixed prefix, so a
    stored pre-271 row (whose probe could not tell the truth) is never promoted
    to a finding. A-11 adds ``alg_confusion`` to the marker-gated kinds.
  - A-04: this leaf holds NO titles, descriptions or recommendations. Titles
    stay literal ``title="..."`` strings in the evaluator so the source-scan
    gates see them. D-01's "one catalogue" is split this way by A-04.

Stdlib only, so scanner, engine and dashboard can import it without extras.

Public surface:
  REST_FUZZ_SEVERITY: Mapping[str, str]     # kind -> severity, read-only
  REST_FUZZ_OBSERVED_KINDS: frozenset       # kinds that need an observation marker
  REST_FUZZ_OBSERVED_PREFIX: str            # marker prefix in tls_enum_notes
  has_observation(notes) -> bool            # prefix only
  has_observation_for(kind, notes) -> bool  # prefix + the kind's payload shape
"""
from __future__ import annotations

import re
import types
from typing import Mapping, Optional

# 271 review IN-06: read-only, because the scanner and both derivers share it.
# INFO kinds (probe_skipped, "schemathesis not installed") are simply absent, so
# they raise no finding; the old test-only REST_FUZZ_INFO_KINDS set is removed.
REST_FUZZ_SEVERITY: Mapping[str, str] = types.MappingProxyType({
    "alg_confusion": "CRITICAL",
    "cipher_weak": "HIGH",
    "tls_downgrade_accepted": "LOW",
    "hsts_missing": "MEDIUM",
    "http_creds": "MEDIUM",
})

# A-11 (271 review CR-01): alg_confusion is marker-gated too. Its probe used to
# count any 2xx to the forged token, so a public endpoint that ignores the
# Authorization header was reported. The fixed probe writes the marker only when
# a tampered-signature control token was refused (401/403) and the forged token
# was accepted (2xx). http_creds is read from the spec and stays stored-sound.
REST_FUZZ_OBSERVED_KINDS: frozenset = frozenset(
    {"cipher_weak", "tls_downgrade_accepted", "hsts_missing", "alg_confusion"}
)

REST_FUZZ_OBSERVED_PREFIX = "rest_fuzz_observed:"


def has_observation(notes: Optional[str]) -> bool:
    """True only when *notes* is a string carrying the observation prefix.

    Prefix only. The evaluator uses ``has_observation_for``, which also checks
    the payload the probe writes for the row's kind (271 review IN-01).
    """
    return isinstance(notes, str) and notes.startswith(REST_FUZZ_OBSERVED_PREFIX)


# 271 review IN-01: the payload each fixed probe writes after the prefix. Rows
# reach the DB as free text (sensor push, merge), so the bare prefix or another
# kind's payload is not an observation.
_OBSERVATION_PAYLOAD = {
    "cipher_weak": re.compile(r"negotiated=[^\s;=]+"),
    "tls_downgrade_accepted": re.compile(r"accepted=TLSv1(?:\.1)?"),
    "hsts_missing": re.compile(r"https"),
    "alg_confusion": re.compile(r"control=(?:401|403);forged=2\d\d"),
}


def has_observation_for(kind: str, notes: Optional[str]) -> bool:
    """True only when *notes* is the observation marker with *kind*'s payload.

    ``cipher_weak``: ``negotiated=<suite>``; ``tls_downgrade_accepted``:
    ``accepted=TLSv1`` or ``accepted=TLSv1.1``; ``hsts_missing``: ``https``;
    ``alg_confusion``: ``control=401|403;forged=2xx``. Any other kind is False.
    """
    pattern = _OBSERVATION_PAYLOAD.get(kind)
    if pattern is None or not has_observation(notes):
        return False
    return pattern.fullmatch(notes[len(REST_FUZZ_OBSERVED_PREFIX):]) is not None
