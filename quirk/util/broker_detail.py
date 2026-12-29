"""Phase 277 DETECT-16: the reply kind stored on a plaintext Redis row.

Both writers of a ``REDIS-PLAIN`` row (the broker driver and the fingerprint
stage in run_scan.py) store what the server answered to an inline ``PING`` in
``service_detail`` as ``REDIS-PLAIN:{port}:{KIND}``. The finding text reads it
back through :func:`redis_reply_kind`. This module is pure: it imports nothing
from the scanner or engine packages, so both can import it.

Only three fixed kinds are ever written, and the reader accepts only those. A
server's answer is untrusted text; none of it is stored. A row stored before
this change (``REDIS-PLAIN:6379``), a row with any other third part (including
one a sensor pushed), and a value that is not text all read as "not recorded",
never as a kind and never as an error.
"""
from __future__ import annotations

from typing import Optional

REDIS_PLAIN_LABEL = "REDIS-PLAIN"

#: +PONG (answered with no password), -NOAUTH (a password is required),
#: -DENIED (protected mode refuses a remote client). -NOPERM is not a kind
#: (Phase 265 D-13, Phase 277 D-07).
REDIS_REPLY_KINDS = ("PONG", "NOAUTH", "DENIED")

_REPLY_PREFIXES = (
    (b"+PONG", "PONG"),
    (b"-NOAUTH", "NOAUTH"),
    (b"-DENIED", "DENIED"),
)


def redis_kind_from_reply(data: object) -> Optional[str]:
    """The kind a raw PING reply proves, or None for any other bytes."""
    if not isinstance(data, (bytes, bytearray)):
        return None
    head = bytes(data[:16])
    for prefix, kind in _REPLY_PREFIXES:
        if head.startswith(prefix):
            return kind
    return None


def redis_plain_detail(port: int, reply_kind: object = None) -> str:
    """The ``service_detail`` text of a REDIS-PLAIN row.

    A value outside :data:`REDIS_REPLY_KINDS` (a patched ``True``, a stray
    string) writes the old kind-less form.
    """
    base = f"{REDIS_PLAIN_LABEL}:{port}"
    if isinstance(reply_kind, str) and reply_kind in REDIS_REPLY_KINDS:
        return f"{base}:{reply_kind}"
    return base


def redis_reply_kind(service_detail: object) -> Optional[str]:
    """The stored kind, or None when the row does not record a valid one."""
    if not isinstance(service_detail, str):
        return None
    parts = service_detail.split(":")
    if len(parts) == 3 and parts[0] == REDIS_PLAIN_LABEL and parts[2] in REDIS_REPLY_KINDS:
        return parts[2]
    return None


# ---------------------------------------------------------------------------
# Phase 277 DETECT-17: "the broker type was not confirmed"
# ---------------------------------------------------------------------------

#: The labels of the three broker families' own TLS rows, by family.
BROKER_TLS_LABEL_BY_FAMILY = {
    "kafka": "KAFKA-TLS",
    "amqp": "AMQPS",
    "redis": "REDIS-TLS",
}

#: The ports each family owns by default (the driver's own defaults). A TLS
#: row on one of them keeps the owner's label when no family answered.
DEFAULT_PORT_FAMILY = {
    9092: "kafka", 9093: "kafka", 9094: "kafka",
    5671: "amqp", 5672: "amqp",
    6379: "redis", 6380: "redis",
}

UNCONFIRMED_MARKER = "UNCONFIRMED"

#: The one sentence the findings add for a marked row (report, dashboard, API).
UNCONFIRMED_SENTENCE = (
    "The type of broker on this port could not be confirmed: it answered none "
    "of the Kafka, AMQP or Redis greetings, so the protocol label is a best guess."
)

_TLS_LABELS = frozenset(BROKER_TLS_LABEL_BY_FAMILY.values())


def broker_tls_detail(label: str, port: int, unconfirmed: bool = False) -> str:
    """The ``service_detail`` of a broker TLS row, ``LABEL:port[:UNCONFIRMED]``."""
    base = f"{label}:{port}"
    return f"{base}:{UNCONFIRMED_MARKER}" if unconfirmed else base


def broker_type_unconfirmed(service_detail: object) -> bool:
    """True only for the exact written form ``LABEL:port:UNCONFIRMED``.

    ``LABEL`` must be one of the three broker TLS labels and ``port`` digits.
    Anything else (an old row, a sensor-pushed value, a non-text value) reads
    as "no marker", never as an error.
    """
    if not isinstance(service_detail, str):
        return False
    parts = service_detail.split(":")
    return (
        len(parts) == 3
        and parts[0] in _TLS_LABELS
        and parts[1].isdigit()
        and parts[2] == UNCONFIRMED_MARKER
    )
