"""Phase 272 plan 02 (XSURF-15, D-11): service evaluators pair each finding dict
with the endpoint row that produced it.

The public ``evaluate_*_endpoints`` functions stay dict-only wrappers over the
private ``_*_pairs`` functions, so report output cannot move. Pairing happens at
creation, never by a (host, port) lookup afterwards.
"""
from __future__ import annotations

import inspect
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from quirk.engine import findings_evaluator as fe
from quirk.engine.findings_evaluator import (
    BROKER_TLS_PROTOCOLS,
    EMAIL_PROTOCOLS,
    evaluate_bearer_token_endpoints,
    evaluate_broker_endpoints,
    evaluate_codesign_endpoints,
    evaluate_email_endpoints,
    evaluate_protocol_service_endpoints,
    evaluate_protocol_service_endpoints_with_rows,
)
from tests.fixtures.divergence_rows import FAMILY_ROWS

WEAK = "TLS_RSA_WITH_AES_128_CBC_SHA"


def _all_family_rows():
    rows = []
    for fam in FAMILY_ROWS:
        rows.extend(FAMILY_ROWS[fam]())
    return rows


@pytest.mark.parametrize("family", list(FAMILY_ROWS))
def test_public_equals_pairs(family):
    eps = FAMILY_ROWS[family]()
    pairs = evaluate_protocol_service_endpoints_with_rows(eps)
    assert evaluate_protocol_service_endpoints(eps) == [d for d, _ in pairs]
    assert evaluate_email_endpoints(
        [e for e in eps if e.protocol in EMAIL_PROTOCOLS]
    ) == [d for d, _ in fe._email_pairs([e for e in eps if e.protocol in EMAIL_PROTOCOLS])]
    assert evaluate_broker_endpoints(eps) == [d for d, _ in fe._broker_pairs(eps)]
    cs = [e for e in eps if e.protocol == "CODE_SIGNING"]
    assert evaluate_codesign_endpoints(cs) == [d for d, _ in fe._codesign_pairs(cs)]
    bt = [e for e in eps if e.protocol == "BEARER_TOKEN"]
    assert evaluate_bearer_token_endpoints(bt) == [
        d for d, _ in fe._bearer_token_pairs(bt)
    ]


def test_all_families_together_equal_and_nonempty():
    eps = _all_family_rows()
    pairs = evaluate_protocol_service_endpoints_with_rows(eps)
    assert pairs, "the union of every family must raise service findings"
    assert evaluate_protocol_service_endpoints(eps) == [d for d, _ in pairs]


def _stated_address(row):
    """The (host, port) a finding of this row must show.

    Every protocol but OPENAPI: the stored columns, untouched. An OPENAPI row of an
    older version holds ``host:port`` in its host column (Phase 278 D-03), so there
    the port in the text wins over the port column. Parsed with the standard library,
    not with the product's reader, so a fault in the reader still fails the test.
    """
    if row.protocol != "OPENAPI":
        return row.host, int(row.port or 0)
    stated = urlsplit("//" + row.host)
    return stated.hostname, int(stated.port or row.port or 0)


def test_pair_row_is_source():
    eps = _all_family_rows()
    pairs = evaluate_protocol_service_endpoints_with_rows(eps)
    assert pairs
    for d, row in pairs:
        assert any(r is row for r in eps)
        assert _stated_address(row) == (d["host"], d["port"])
        assert row.protocol != "OPENAPI" or d["protocol"] == "OPENAPI"
    old = [d for d, row in pairs if row.protocol == "OPENAPI" and row.host != d["host"]]
    assert len(old) == 2, "the old host:port rows must raise both OpenAPI findings"


def _broker_row(host, port, segment, rid):
    return SimpleNamespace(
        id=rid, host=host, port=port, segment=segment, sensor_id="s-" + segment,
        protocol="KAFKA-TLS", tls_version="TLSv1.2", cipher_suite=WEAK,
    )


def test_broker_first_row_wins():
    assert "KAFKA-TLS" in BROKER_TLS_PROTOCOLS
    a = _broker_row("10.272.0.1", 9093, "seg-a", 1)
    b = _broker_row("10.272.0.1", 9093, "seg-b", 2)
    pairs = fe._broker_pairs([a, b])
    assert len(pairs) == 1
    assert pairs[0][1] is a
    pairs = fe._broker_pairs([b, a])
    assert len(pairs) == 1
    assert pairs[0][1] is b


def test_email_wiring_source_still_names_email_evaluator():
    assert "evaluate_email_endpoints(" in inspect.getsource(
        evaluate_protocol_service_endpoints
    )


def test_broker_pairing_does_not_depend_on_row_order():
    """WR-01 (272 review): the dashboard pairing path pins "first row" to the
    lowest row id, so the SQL return order cannot pick the broker finding's
    provenance. Two broker rows at one host:port, in both input orders."""
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items

    def _rows():
        a = _broker_row("10.272.0.9", 9093, "a", 10)
        b = _broker_row("10.272.0.9", 9093, "b", 11)
        b.protocol = "AMQPS"
        return a, b

    seen = set()
    items_seen = set()
    for order in (0, 1):
        a, b = _rows()
        eps = [a, b] if order == 0 else [b, a]
        pairs = [
            (d["protocol"], row.id, row.segment)
            for d, row in evaluate_protocol_service_endpoints_with_rows(eps)
            if d["host"] == "10.272.0.9"
        ]
        assert len(pairs) == 1
        seen.add(pairs[0])
        items = [
            (f.id, f.segment, f.protocol, f.finding_key)
            for f in derive_dashboard_finding_items(eps)
            if f.host == "10.272.0.9" and f.port == 9093 and f.id is not None
        ]
        assert len(items) == 1
        items_seen.add(items[0])
    assert seen == {("KAFKA-TLS", 10, "a")}
    assert len(items_seen) == 1
    assert next(iter(items_seen))[:3] == (10, "a", "KAFKA-TLS")
