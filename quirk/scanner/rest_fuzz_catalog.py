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
  REST_FUZZ_SEVERITY: dict[str, str]        # kind -> severity
  REST_FUZZ_INFO_KINDS: frozenset           # INFO rows that raise no finding
  REST_FUZZ_OBSERVED_KINDS: frozenset       # kinds that need an observation marker
  REST_FUZZ_OBSERVED_PREFIX: str            # marker prefix in tls_enum_notes
  has_observation(notes) -> bool
"""
from __future__ import annotations

from typing import Optional

REST_FUZZ_SEVERITY: dict = {
    "alg_confusion": "CRITICAL",
    "cipher_weak": "HIGH",
    "tls_downgrade_accepted": "LOW",
    "hsts_missing": "MEDIUM",
    "http_creds": "MEDIUM",
}

REST_FUZZ_INFO_KINDS: frozenset = frozenset({"probe_skipped", "schemathesis not installed"})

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
    """True only when *notes* is a string carrying the observation prefix."""
    return isinstance(notes, str) and notes.startswith(REST_FUZZ_OBSERVED_PREFIX)
