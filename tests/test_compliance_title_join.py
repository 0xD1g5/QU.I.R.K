"""Phase 49 D-04 gate 2 (COMPLY-02/03/04): every emitted finding title is
mapped or allow-listed.
"""
from __future__ import annotations

import pytest

from tests.fixtures.chaos_lab_findings import (
    collect_all_interpolated_templates,
    collect_emitted_titles,
)


def test_aggregator_returns_nonempty():
    """Sanity guard against an AST-walker bug yielding zero titles."""
    titles = collect_emitted_titles()
    assert len(titles) >= 24, (
        f"Aggregator returned only {len(titles)} titles (expected >= 24 fixed-string "
        f"titles in risk_engine.py). AST walker may be broken: {titles}"
    )


def _assert_no_orphans():
    """GUIDE-02 / D-07: the strict title-join gate body, shared by the gate
    and its injection proof. Reads findings_evaluator.py through
    ``tests.fixtures.chaos_lab_findings._RISK_ENGINE`` at call time."""
    from quirk.compliance import COMPLIANCE_MAP, UNMAPPED_TITLES

    emitted = collect_emitted_titles()
    known = set(COMPLIANCE_MAP) | set(UNMAPPED_TITLES)
    orphans = sorted(emitted - known)
    assert not orphans, (
        f"Emitted finding titles missing from COMPLIANCE_MAP and UNMAPPED_TITLES: "
        f"{orphans}. Either add a mapping or add to UNMAPPED_TITLES with an "
        f"inline comment explaining why no compliance frameworks apply."
    )


def test_every_emitted_title_is_mapped_or_allowlisted():
    _assert_no_orphans()


def _copy_risk_engine(tmp_path, monkeypatch, suffix=""):
    import tests.fixtures.chaos_lab_findings as clf

    src = clf._RISK_ENGINE.read_text(encoding="utf-8")
    copy = tmp_path / "findings_evaluator.py"
    copy.write_text(src + suffix, encoding="utf-8")
    # Only the source path input is swapped; the AST walker, normalizer,
    # COMPLIANCE_MAP, UNMAPPED_TITLES and the comparison are all real.
    monkeypatch.setattr(clf, "_RISK_ENGINE", copy)
    return copy


def test_unmodified_source_copy_passes_gate(tmp_path, monkeypatch):
    """GUIDE-02 / D-07 control: the harness alone does not turn the gate red."""
    _copy_risk_engine(tmp_path, monkeypatch)
    assert len(collect_emitted_titles()) >= 24
    _assert_no_orphans()


def test_injected_unmapped_title_turns_gate_red(tmp_path, monkeypatch):
    """GUIDE-02 / D-07: one appended unmapped _build_finding title is named
    by the gate."""
    injected = (
        "\n\ndef _injected_243():\n"
        "    _build_finding(severity=\"INFO\", host=\"h\", port=1, "
        "title=\"Injected unmapped title 243\", description=\"d\", "
        "recommendation=\"r\")\n"
    )
    _copy_risk_engine(tmp_path, monkeypatch, injected)
    assert "Injected unmapped title 243" in collect_emitted_titles()
    with pytest.raises(AssertionError, match="Injected unmapped title 243"):
        _assert_no_orphans()


@pytest.mark.parametrize(
    "title",
    [
        "Code-signing certificate expired: CN=acme",
        "Code-signing certificate expiring within 90 days: CN=acme",
        "Code-signing certificate uses weak algorithm: weak-rsa-key",
        "OIDC RS-family algorithm: RS256",
        "Weak SAML encryption certificate: RSA-1024",
        "Weak SAML signing certificate: RSA-1024",
    ],
)
def test_interpolated_crypto_titles_attach_compliance_at_runtime(title):
    """GUIDE-02 / D-05a: an interpolated title (not the AST template) reaches
    its mapping through TITLE_PREFIX_ALIASES, and its fingerprint keeps the
    interpolated identity segment."""
    from quirk.compliance import (
        COMPLIANCE_MAP,
        FINGERPRINT_TITLE_ALIASES,
        normalize_finding_title,
    )

    assert COMPLIANCE_MAP.get(normalize_finding_title(title), []), title
    assert normalize_finding_title(title, FINGERPRINT_TITLE_ALIASES) == title


def test_weak_saml_certificate_finding_carries_compliance():
    """GUIDE-02 / D-05a: a real finding from the evaluator chokepoint carries
    a non-empty compliance list."""
    from types import SimpleNamespace

    from quirk.engine.findings_evaluator import evaluate_identity_endpoints

    ep = SimpleNamespace(
        protocol="SAML", host="idp", port=443, cert_pubkey_alg="RSA",
        cert_pubkey_size=1024, service_detail="use=signing",
    )
    findings = evaluate_identity_endpoints([ep])
    assert len(findings) == 1
    (finding,) = findings
    assert finding["title"] == "Weak SAML signing certificate: RSA-1024"
    assert finding["compliance"], finding


@pytest.mark.parametrize(
    "title",
    [
        "Weak SAML encryption certificate: ECDSA-256",
        "Weak SAML signing certificate: ECDSA-256",
        "Weak SAML signing certificate: ECDSA-384",
        "Weak SAML signing certificate: UNKNOWN-1024",
    ],
)
def test_non_rsa_weak_saml_titles_attach_no_compliance(title):
    """243-REVIEW WR-02: only RSA-keyed weak SAML certificate titles attach
    the undersized-key controls. The EC P-256 false positive this guarded
    (LEDGER 261201-saml-p256-certificate-reported-weak-critical) is fixed in
    Phase 255 (EC keys are judged by curve size), but a non-RSA title, such
    as the EC < 256 HIGH, still attaches none (A-13), and its fingerprint
    still keeps the full title."""
    from quirk.compliance import (
        COMPLIANCE_MAP,
        FINGERPRINT_TITLE_ALIASES,
        UNMAPPED_TITLES,
        normalize_finding_title,
    )

    key = normalize_finding_title(title)
    assert COMPLIANCE_MAP.get(key, []) == [], (title, key)
    assert key in UNMAPPED_TITLES, (title, key)
    assert normalize_finding_title(title, FINGERPRINT_TITLE_ALIASES) == title


def test_p256_saml_certificate_finding_carries_no_compliance():
    """Phase 255 CLASS-02 (D-07): the P-256 false positive is fixed, so an
    ECDSA P-256 SAML certificate yields no finding for either use. An
    ECDSA-224 certificate yields one HIGH finding, and that EC < 256 HIGH
    carries no undersized-key compliance controls (A-13)."""
    from types import SimpleNamespace

    from quirk.engine.findings_evaluator import evaluate_identity_endpoints

    for use in ("signing", "encryption"):
        ep = SimpleNamespace(
            protocol="SAML", host="idp", port=443, cert_pubkey_alg="ECDSA",
            cert_pubkey_size=256, service_detail=f"use={use}",
        )
        assert evaluate_identity_endpoints([ep]) == []

    ep = SimpleNamespace(
        protocol="SAML", host="idp", port=443, cert_pubkey_alg="ECDSA",
        cert_pubkey_size=224, service_detail="use=signing",
    )
    findings = evaluate_identity_endpoints([ep])
    assert len(findings) == 1, findings
    (finding,) = findings
    assert finding["severity"] == "HIGH"
    assert finding["title"] == "Weak SAML signing certificate: ECDSA-224"
    assert finding["compliance"] == [], finding


def test_no_compliance_map_key_is_a_raw_template():
    """GUIDE-02 / D-05a: a key ending in ': ' or '-' is an AST template form;
    it would satisfy the gate while attaching nothing to a real finding."""
    from quirk.compliance import COMPLIANCE_MAP

    raw = sorted(k for k in COMPLIANCE_MAP if k.endswith(": ") or k.endswith("-"))
    assert not raw, raw


class TestFingerprintIdentityClassification:
    """Phase 178 IDENT-01 / CONTEXT.md decision 11 ("The Two Derivation
    Paths"): converts the 22 interpolated finding titles from a growing set
    into a bounded one. A new `title=f"..."` added to EITHER derivation path
    (`quirk/engine/findings_evaluator.py`'s `_build_finding` chokepoint, or
    any of the five finding-dataclass constructors in
    `quirk/dashboard/api/routes/scan.py`) without an explicit classification
    in `quirk.compliance.TITLE_IDENTITY_CLASS` fails this class. Neither
    documentation nor code review caught this drift once already — see
    `tests/test_finding_engine_parity.py`, `tests/test_intelligence_trends.py`
    (pre-178), and `scripts/verify_phase_gates.py` (Phase 177) for the three
    prior guards that were never observed to fail.
    """

    @staticmethod
    def _actionable_message(template: str) -> str:
        return (
            f"add {template!r} to quirk/compliance/__init__.py::"
            f"TITLE_IDENTITY_CLASS with one of NORMALIZE / PRESERVE_IDENTITY / "
            f"NOT_IDENTITY_RELEVANT and a one-line rationale; the default is "
            f"PRESERVE_IDENTITY — a false merge is unrecoverable, a false "
            f"split is merely noisy."
        )

    def test_every_interpolated_title_is_classified(self):
        from quirk.compliance import TITLE_IDENTITY_CLASS

        collected = collect_all_interpolated_templates()
        classified = set(TITLE_IDENTITY_CLASS)

        unclassified = sorted(collected - classified)
        assert not unclassified, (
            f"Interpolated title template(s) not classified in "
            f"TITLE_IDENTITY_CLASS: {unclassified}. For each: "
            + "; ".join(self._actionable_message(t) for t in unclassified)
        )

        stale = sorted(classified - collected)
        assert not stale, (
            f"TITLE_IDENTITY_CLASS has entries for templates no longer "
            f"emitted by either derivation path (stale/deleted title): "
            f"{stale}. Remove the stale entry from TITLE_IDENTITY_CLASS, or "
            f"if the title still exists, verify the AST walker is finding "
            f"it (check tests/fixtures/chaos_lab_findings.py)."
        )

    def test_normalize_classified_titles_have_a_matching_fingerprint_alias(self):
        from quirk.compliance import FINGERPRINT_TITLE_ALIASES, TITLE_IDENTITY_CLASS

        for template, cls in TITLE_IDENTITY_CLASS.items():
            if cls != "NORMALIZE":
                continue
            matched = any(
                template.startswith(prefix) for prefix in FINGERPRINT_TITLE_ALIASES
            )
            assert matched, (
                f"{template!r} is classified NORMALIZE in TITLE_IDENTITY_CLASS "
                f"but no prefix in FINGERPRINT_TITLE_ALIASES matches it via "
                f"startswith — the fingerprint path silently does nothing to "
                f"this title. Add a matching prefix to FINGERPRINT_TITLE_ALIASES "
                f"(or TITLE_PREFIX_ALIASES, which it derives from), or "
                f"reclassify this template."
            )

    def test_preserved_titles_have_no_fingerprint_alias(self):
        from quirk.compliance import FINGERPRINT_TITLE_ALIASES, TITLE_IDENTITY_CLASS

        for template, cls in TITLE_IDENTITY_CLASS.items():
            if cls not in {"PRESERVE_IDENTITY", "NOT_IDENTITY_RELEVANT"}:
                continue
            matched = [
                prefix
                for prefix in FINGERPRINT_TITLE_ALIASES
                if template.startswith(prefix)
            ]
            assert not matched, (
                f"{template!r} is classified {cls} (must NOT be normalized "
                f"out of the fingerprint) but matches FINGERPRINT_TITLE_ALIASES "
                f"prefix(es) {matched} via startswith — this would silently "
                f"merge distinct findings' identities. Remove the matching "
                f"prefix from FINGERPRINT_TITLE_ALIASES, or reclassify this "
                f"template to NORMALIZE if the merge is actually intended."
            )


def test_max_legacy_tls_title_has_compliance_controls():
    """Phase 236 T-236-08: guard that the HIGH max-legacy-TLS title resolves
    to a non-empty COMPLIANCE_MAP control list (the broad join test above only
    checks membership, not that the key carries controls)."""
    from quirk.compliance import COMPLIANCE_MAP, normalize_finding_title

    key = normalize_finding_title("Only legacy TLS versions offered (no TLS 1.2+)")
    assert COMPLIANCE_MAP.get(key), key


def test_weak_signature_hash_title_has_compliance_controls():
    """Phase 238 D-34: guard that the DETECT-07 weak-signature-hash
    title resolves to exactly its four COMPLIANCE_MAP controls."""
    from quirk.compliance import COMPLIANCE_MAP, normalize_finding_title

    key = normalize_finding_title("TLS certificate uses a weak signature hash")
    assert len(COMPLIANCE_MAP.get(key) or []) == 4, key


def test_jwks_titles_are_explicitly_unmapped():
    """Phase 238 D-34: the four IDENT-05 JWKS key titles are dispositioned as
    unmapped (no control mapping verified against a source), never silently
    orphaned and never in COMPLIANCE_MAP."""
    from quirk.compliance import COMPLIANCE_MAP, UNMAPPED_TITLES, normalize_finding_title

    titles = [
        "JWKS key declares alg:none",
        "JWKS publishes secret key material",
        "JWKS key uses a symmetric (HMAC) algorithm",
        "JWKS key uses undersized RSA key",
    ]
    checked = 0
    for title in titles:
        key = normalize_finding_title(title)
        assert key in UNMAPPED_TITLES, key
        assert key not in COMPLIANCE_MAP, key
        checked += 1
    assert checked == 4
