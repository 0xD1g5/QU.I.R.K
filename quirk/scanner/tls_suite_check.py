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

import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Collection, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from quirk.reports.content_model import QUANTUM_RISK_AT_RISK, QUANTUM_RISK_VULNERABLE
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
    partial_weak: Collection[str] = (),
) -> SuiteVerdict:
    """Judge the per-command results of one sslyze enumeration.

    ``per_command`` maps a command attribute to the suite names it accepted, or None when the
    command did not complete (or was not answered). ``required`` are the commands that must all
    finish for ``clean`` (277 D-41); ``version_of`` names the version each command covers.
    A flagged suite in any finished command is ``weak``, whatever else failed. ``partial_weak`` are
    flagged names seen in commands that did not finish (D-56): they make the verdict ``weak`` too,
    but never ``clean`` possible.
    """
    finished = set()
    accepted_versions = set()
    weak = {n for n in partial_weak if is_weak_tls_suite(n)}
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


# ---------------------------------------------------------------------------
# Phase 278 D-56/D-62: what a rejected suite proves
# ---------------------------------------------------------------------------
# sslyze records a suite as rejected also when the probe timed out, or the connection was reset, closed or
# interrupted, and still marks the command COMPLETED. It also words a plain-text answer ("421 too many
# connections") as ``TLS error: wrong version number`` and a transient ``internal_error`` alert as
# ``TLS alert: Internal error``: OpenSSL reports both as TLS errors, and neither says the server refuses the
# suite (A-CR-01). So the class of a message is an ALLOWLIST, not "starts with tls error / tls alert":
#
# * CONCLUSIVE: only the answers that mean "no shared suite or version". They settle a refusal at once.
# * CONFIRM: every other answer a server gives (and a reset or close). A refusal of this kind settles only
#   when it happens twice in the confirmation, each time followed by an accepted control handshake.
# * INCONCLUSIVE: record-layer garbage, messages only some servers use, a timeout, a client-side error, an
#   unknown or empty message. The verdict can only stay NULL. A message a future sslyze adds lands here.
#
# The class of every message of sslyze 6.3.1 and 7.1.0 (``_HANDSHAKE_REJECTED_TLS_ERRORS``, and the texts
# sslyze raises from a socket error) is fixed in tests/test_suite_classes_278.py.
CONCLUSIVE = "conclusive"
CONFIRM = "confirm"
INCONCLUSIVE = "inconclusive"
_CONCLUSIVE_MESSAGES = frozenset({
    "tls alert: handshake failure",
    "tls alert: protocol version",
    "tls error: insufficient security",
    "tls error: unsupported protocol",
    "tls error: peer error no cipher",
    "server returned wrong certificate type",
})
_CONFIRM_MESSAGES = frozenset({
    "tls error: wrong version number",
    "tls alert: internal error",
    "tls error: no cipher match",
    "tls error: no ciphers list",
    "tls error: wrong ssl version",
    "tls alert: decrypt error",
    "tls alert: decode error",
    "tls alert: illegal parameter",
    "tls alert: certificate unknown",
    "server rejected the connection",  # a ConnectionError: reset or closed
    "server interrupted the tls handshake",
    "server closed the connection during the tls handshake",
})
_logger = logging.getLogger(__name__)


def classify_rejection(message: object) -> str:
    """``CONCLUSIVE`` for an answer that means "no shared suite or version", ``CONFIRM`` for any other
    answer of a server, a reset, a close or an interrupted handshake (settled only by a twice-repeated
    confirmation, D-62), ``INCONCLUSIVE`` for everything else: a timeout, a message nobody classified, no
    message. Never raises."""
    try:
        text = str(message or "").strip().lower()
    except Exception:
        return INCONCLUSIVE
    if text in _CONCLUSIVE_MESSAGES:
        return CONCLUSIVE
    if text in _CONFIRM_MESSAGES:
        return CONFIRM
    return INCONCLUSIVE


@dataclass(frozen=True)
class SuiteReading:
    """One finished sslyze suite command, read for D-56.

    ``names`` are the accepted suites (stored fields use only these); ``accepted`` their
    ``(rfc name, openssl name)`` pairs (a control handshake needs one); ``doubtful`` the
    ``(rfc name, openssl name)`` of the FLAGGED suites that were refused by a reset or close
    (they need the confirmation); ``inconclusive`` is True when any suite was refused by a timeout,
    an unknown message, or with no suite object to judge, or the rejected list could not be read;
    ``unconfirmed`` is True when an UNFLAGGED suite was refused by a reset or close. That cannot hide a
    weak suite, so the verdict ignores it, but it is no answer from the server either (D-61: every TLS
    1.3 suite is unflagged, so a command whose probes were all dropped shows only here).
    """

    names: tuple
    accepted: tuple
    doubtful: tuple
    inconclusive: bool
    unconfirmed: bool = False
    # ``(openssl name, marker)`` pairs for the suites above: the OpenSSL build sslyze 7 says supports each
    # suite (``supported_by_openssl_version``). Empty on sslyze 6, which has no such attribute (D-63).
    openssl_versions: tuple = ()


def read_suite_command(attempt: Any, completed: Any = None) -> Optional[SuiteReading]:
    """Read one command attempt. None when it did not COMPLETE or its accepted suites cannot be read.

    Never raises. An unreadable ``rejected_cipher_suites`` gives ``inconclusive=True``: a command
    whose refusals cannot be examined has not shown that nothing weak is accepted.
    """
    try:
        if completed is None:
            from sslyze import ScanCommandAttemptStatusEnum  # noqa: PLC0415

            completed = ScanCommandAttemptStatusEnum.COMPLETED
        if attempt is None or attempt.status != completed:
            return None
        result = attempt.result
        names, accepted = [], []
        markers: Dict[str, Any] = {}
        for s in result.accepted_cipher_suites:
            names.append(s.cipher_suite.name)
            openssl = str(getattr(s.cipher_suite, "openssl_name", "") or "")
            accepted.append((s.cipher_suite.name, openssl))
            _remember_marker(markers, openssl, s.cipher_suite)
    except Exception:
        return None
    doubtful: List[tuple] = []
    inconclusive = False
    unconfirmed = False
    try:
        rejected = list(result.rejected_cipher_suites)
    except Exception:
        return SuiteReading(tuple(names), tuple(accepted), (), True, False, tuple(markers.items()))
    for r in rejected:
        try:
            kind = classify_rejection(getattr(r, "error_message", None))
            suite = getattr(r, "cipher_suite", None)
            name = getattr(suite, "name", None)
            openssl = getattr(suite, "openssl_name", None)
            if kind == CONCLUSIVE:
                continue
            if kind == CONFIRM and isinstance(name, str) and isinstance(openssl, str) and openssl:
                if is_weak_tls_suite(name):
                    doubtful.append((name, openssl))
                    _remember_marker(markers, openssl, suite)
                else:
                    unconfirmed = True  # cannot hide a weak suite: no doubt for the verdict
                continue
            inconclusive = True
        except Exception:
            inconclusive = True
    return SuiteReading(
        tuple(names), tuple(accepted), tuple(doubtful), inconclusive, unconfirmed, tuple(markers.items())
    )


def _remember_marker(markers: Dict[str, Any], openssl: str, suite: Any) -> None:
    """Keep the OpenSSL build sslyze 7 attaches to a suite (``supported_by_openssl_version``), if there is one."""
    marker = getattr(suite, "supported_by_openssl_version", None)
    if openssl and marker is not None and not callable(marker):
        markers.setdefault(openssl, marker)


def _tls_version_name(attr: str) -> Optional[str]:
    m = re.fullmatch(r"tls_(\d)_(\d)_cipher_suites", str(attr))
    return f"TLS_{m.group(1)}_{m.group(2)}" if m else None


# ---------------------------------------------------------------------------
# The confirming handshake (D-56, D-62, D-63)
# ---------------------------------------------------------------------------
# The statuses of one handshake. ``accepted``: the server negotiated one of the suites offered (the second
# value is the OpenSSL name it picked, or None). ``refused``: a CONCLUSIVE answer, "no shared suite or
# version". ``doubt``: a refusal of the CONFIRM kind (a reset, a close, "wrong version number", an internal
# error alert): it proves something only when it repeats. ``unknown``: a timeout, a connection that could not
# be opened, an unclassified message, no time left, or anything this module cannot do with the installed
# sslyze. ``unknown`` never turns into a verdict.
ACCEPTED, REFUSED, DOUBT, UNKNOWN = "accepted", "refused", "doubt", "unknown"


def _first_import(*candidates: Tuple[str, str]) -> Any:
    """The first ``getattr(import_module(module), name)`` that exists, else None. Feature detection for a
    name that moved between sslyze/nassl versions; an import that fails is simply not available."""
    import importlib  # noqa: PLC0415

    for module, name in candidates:
        try:
            found = getattr(importlib.import_module(module), name, None)
        except Exception:
            found = None
        if found is not None:
            return found
    return None


def _connection_style(info: Any) -> Optional[str]:
    """How the installed sslyze wants an OpenSSL build chosen, read from the signature of
    ``get_preconfigured_tls_connection``: ``"openssl_version"`` (sslyze 7: an enum value per suite),
    ``"legacy_flag"`` (sslyze 6: a boolean), or None for a signature this module does not know."""
    import inspect  # noqa: PLC0415

    try:
        params = inspect.signature(info.get_preconfigured_tls_connection).parameters
    except (AttributeError, TypeError, ValueError):
        return None
    if "openssl_version" in params:
        return "openssl_version"
    if "should_use_legacy_openssl" in params:
        return "legacy_flag"
    return None


def _group_by_openssl_build(
    style: str, version: Any, tls_1_3: bool, openssl_names: Sequence[str], markers: Mapping[str, Any]
) -> Optional[List[Tuple[Dict[str, Any], List[str]]]]:
    """``[(keyword arguments for get_preconfigured_tls_connection, suite names)]``: the suites that need the
    same OpenSSL build go in one handshake. None when a suite's build cannot be determined: then nothing is
    opened (no guess, no wrong verdict)."""
    groups: Dict[Any, Tuple[Dict[str, Any], List[str]]] = {}
    if style == "openssl_version":
        for name in openssl_names:
            marker = markers.get(name)
            if marker is None:
                return None
            groups.setdefault(marker, ({"openssl_version": marker}, []))[1].append(name)
    else:
        workaround = _first_import(
            ("sslyze.plugins.openssl_cipher_suites._tls12_workaround", "WorkaroundForTls12ForCipherSuites")
        )
        for name in openssl_names:
            if tls_1_3:
                legacy = False
            elif getattr(version, "name", "") == "TLS_1_2":
                if workaround is None:
                    return None
                legacy = bool(workaround.requires_legacy_openssl(name))
            else:
                legacy = True
            groups.setdefault(legacy, ({"should_use_legacy_openssl": legacy}, []))[1].append(name)
    return list(groups.values())


def _connect_once(open_connection: Any, configure: Any) -> Tuple[str, Optional[str]]:
    """Open one connection, let ``configure(client)`` choose what it offers (it returns False when it cannot),
    connect, and return ``(status, negotiated name)``. Never raises; the connection is always closed."""
    from sslyze.errors import ServerRejectedTlsHandshake, ServerTlsConfigurationNotSupported  # noqa: PLC0415

    client_cert_requested = _first_import(
        ("nassl.base_ssl_client", "ClientCertificateRequested"), ("nassl.ssl_client", "ClientCertificateRequested")
    )
    if client_cert_requested is None:
        return UNKNOWN, None
    connection = None
    try:
        connection = open_connection()
        client = connection.ssl_client
        if configure is not None and not configure(client):
            return UNKNOWN, None
        try:
            connection.connect()
        except (ServerTlsConfigurationNotSupported, client_cert_requested):
            pass  # the server accepted the suite; sslyze refused its DH parameters or no certificate was given
        try:
            negotiated: Optional[str] = client.get_current_cipher_name()
        except Exception:
            negotiated = None
        return ACCEPTED, negotiated
    except ServerRejectedTlsHandshake as exc:
        kind = classify_rejection(getattr(exc, "error_message", None))
        return (REFUSED if kind == CONCLUSIVE else DOUBT if kind == CONFIRM else UNKNOWN), None
    except Exception:
        return UNKNOWN, None
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def _probing_handshake(info: Any, deadline_at: float) -> Tuple[str, Optional[str]]:
    """The control of last resort: the handshake sslyze's own connectivity test succeeded with (the
    TLS version and suite it found), which is what ``get_preconfigured_tls_connection()`` gives with no
    override. Used when the enumeration accepted nothing to take a control from, as for a server that only
    speaks TLS 1.0 or 1.1."""
    if time.monotonic() >= deadline_at:
        return UNKNOWN, None
    return _connect_once(lambda: info.get_preconfigured_tls_connection(), None)


def _handshake(
    info: Any,
    attr: str,
    openssl_names: Sequence[str],
    deadline_at: float,
    markers: Optional[Mapping[str, Any]] = None,
) -> Tuple[str, Optional[str]]:
    """One handshake of the version ``attr`` names, offering ``openssl_names`` (one handshake per OpenSSL build).

    Returns ``(status, negotiated openssl name or None)``, the status one of ``ACCEPTED``, ``REFUSED``,
    ``DOUBT`` or ``UNKNOWN`` (see above). ``markers`` maps an OpenSSL suite name to the build sslyze 7 says
    supports it. Uses sslyze's own connection (``get_preconfigured_tls_connection``), chosen by feature
    detection in this one function: the signature decides how the OpenSSL build is named, the names that
    exist decide which exceptions and which client calls are used. A name or attribute that is missing means
    ``UNKNOWN``.
    """
    from sslyze.server_connectivity import TlsVersionEnum  # noqa: PLC0415

    style = _connection_style(info)
    version_name = _tls_version_name(attr)
    version = getattr(TlsVersionEnum, version_name or "", None)
    if version is None or style is None:
        return UNKNOWN, None
    tls_1_3 = version == TlsVersionEnum.TLS_1_3
    groups = _group_by_openssl_build(style, version, tls_1_3, openssl_names, markers or {})
    if groups is None:
        return UNKNOWN, None
    outcomes: List[Tuple[str, Optional[str]]] = []
    for kwargs, names in groups:
        if time.monotonic() >= deadline_at:
            outcomes.append((UNKNOWN, None))
            continue
        joined = ":".join(names)

        def configure(client: Any, joined: str = joined) -> bool:
            if tls_1_3:
                set_suites = getattr(client, "set_ciphersuites", None)
                if not callable(set_suites):
                    return False
                set_suites(joined)
            else:
                client.set_cipher_list(joined)
            return True

        outcomes.append(
            _connect_once(
                lambda kwargs=kwargs: info.get_preconfigured_tls_connection(override_tls_version=version, **kwargs),
                configure,
            )
        )
    for status, negotiated in outcomes:
        if status == ACCEPTED:
            return ACCEPTED, negotiated
    statuses = {status for status, _ in outcomes}
    if outcomes and statuses == {REFUSED}:
        return REFUSED, None
    if outcomes and statuses <= {REFUSED, DOUBT}:
        return DOUBT, None
    return UNKNOWN, None


def _server_connectivity_info(server_result: Any) -> Any:
    from sslyze.server_connectivity import ServerConnectivityInfo  # noqa: PLC0415

    return ServerConnectivityInfo(
        server_location=server_result.server_location,
        network_configuration=server_result.network_configuration,
        tls_probing_result=server_result.connectivity_result,
    )


# The control is either ``("suite", attr, openssl name, markers)``, a suite the enumeration found accepted,
# or ``("probing",)``: the handshake of sslyze's connectivity test.
_Control = Tuple[Any, ...]


def _pick_control(readings: Mapping[str, Optional[SuiteReading]]) -> _Control:
    """A suite known to be accepted, TLS 1.2 before 1.3; when the enumeration accepted none, the handshake
    sslyze's connectivity test succeeded with (a server that speaks only TLS 1.0 or 1.1 has no other)."""
    for attr in sorted(readings, key=lambda a: (a != "tls_1_2_cipher_suites", a)):
        rd = readings[attr]
        if rd is None or _tls_version_name(attr) in (None, "TLS_1_0", "TLS_1_1"):
            continue
        for _, openssl in rd.accepted:
            if openssl:
                return "suite", attr, openssl, dict(rd.openssl_versions)
    return ("probing",)


def _control_handshake(info: Any, control: _Control, deadline_at: float) -> str:
    """The status of one control handshake."""
    if control[0] == "suite":
        _, c_attr, c_name, c_markers = control
        return _handshake(info, c_attr, [c_name], deadline_at, c_markers)[0]
    return _probing_handshake(info, deadline_at)[0]


# D-62: a refusal of the CONFIRM kind settles a suite as refused only when it happens this many times, each
# time followed by an accepted control handshake.
CONFIRM_ROUNDS = 2


def _settle_one(info: Any, attr: str, rd: SuiteReading, control: _Control, deadline_at: float) -> Optional[tuple]:
    """The confirmation of one command's flagged suites in doubt (D-56, D-62): ``(rfc name,)`` when the server
    accepted one of them (a weak suite found), ``()`` when the refusal is settled, None when it is not."""
    names_by_openssl = {o: r for r, o in rd.doubtful}
    markers = dict(rd.openssl_versions)
    for _ in range(CONFIRM_ROUNDS):
        status, negotiated = _handshake(info, attr, list(names_by_openssl), deadline_at, markers)
        if status == ACCEPTED:
            return (names_by_openssl.get(negotiated or "") or rd.doubtful[0][0],)
        if status == REFUSED:
            return ()  # a conclusive refusal settles at once
        if status != DOUBT:
            return None
        if _control_handshake(info, control, deadline_at) != ACCEPTED:
            return None  # the server is not answering reliably: the refusal proves nothing
    return ()


def settle_doubts(
    server_result: Any,
    readings: Mapping[str, Optional[SuiteReading]],
    *,
    deadline_at: float,
    control_from: Optional[Mapping[str, Optional[SuiteReading]]] = None,
) -> Dict[str, Optional[tuple]]:
    """The confirmation of D-56 and D-62 for every command whose reading has flagged suites in doubt.

    Per such version: one handshake offering all of them. Accepted: ``(negotiated rfc name,)``, a weak
    suite found. A conclusive refusal ("no shared suite") settles at once, result ``()``. A refusal of the
    CONFIRM kind settles only when it happens twice, each time followed by a control handshake with a suite
    known to be accepted that is accepted. Anything else, or any failure of the sslyze API, is ``None``: the
    command stays unfinished and the verdict can only be NULL (or weak). Never raises. ``control_from`` are
    the readings to pick the control from (default ``readings``); the second step of email asks with the
    first step's.
    """
    out: Dict[str, Optional[tuple]] = {}
    pending = {a: r for a, r in readings.items() if r is not None and r.doubtful}
    if not pending:
        return out
    if any(is_weak_tls_suite(n) for r in readings.values() if r is not None for n in r.names):
        return out  # a weak suite is already found and is kept whatever else failed: no extra connection
    try:
        info = _server_connectivity_info(server_result)
        control = _pick_control(control_from if control_from is not None else readings)
    except Exception as exc:
        _logger.debug("suite confirmation unavailable (%s): verdict stays NULL", type(exc).__name__)
        return {a: None for a in pending}
    for attr, rd in pending.items():
        try:
            out[attr] = _settle_one(info, attr, rd, control, deadline_at)
        except Exception as exc:
            _logger.debug("suite confirmation failed (%s): verdict stays NULL", type(exc).__name__)
            out[attr] = None
    return out


def per_command_from_readings(
    readings: Mapping[str, Optional[SuiteReading]],
    settled: Mapping[str, Optional[tuple]],
) -> Tuple[Dict[str, List[str]], Set[str]]:
    """``(per_command, partial_weak)`` for :func:`judge_suite_commands`.

    A command is finished (in ``per_command``, its accepted names plus any weak suite the confirmation
    found) when it has no inconclusive refusal and every flagged suite in doubt was settled. Otherwise
    it is not finished, and the flagged names it still showed are returned in ``partial_weak``. A
    command that did not complete (None) is absent.
    """
    per_command: Dict[str, List[str]] = {}
    partial: Set[str] = set()
    for attr, rd in readings.items():
        if rd is None:
            continue
        names = list(rd.names)
        found = settled.get(attr) if rd.doubtful else ()
        if found:
            names.extend(n for n in found if n not in names)
        unsettled = rd.inconclusive or (bool(rd.doubtful) and attr not in settled) or (
            bool(rd.doubtful) and settled.get(attr) is None
        )
        if unsettled:
            partial.update(n for n in names if is_weak_tls_suite(n))
        else:
            per_command[attr] = names
    return per_command, partial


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
    # Phase 279 D-18: set from the same facts as ``quantum_risk``. Vulnerable when RSA or static DH
    # key exchange is among them, At Risk when only a broken cipher or export key is, else None
    # (NULL or anonymous suites only, or no recorded names).
    quantum_risk_class: Optional[str] = None
    # False when no valid suite name was recorded (the text says "Not determined").
    names_recorded: bool = True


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
        return WeakSuiteText(description, recommendation, False, _NO_NAMES_QUANTUM, None, False)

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
    if rsa or dh:
        risk_class: Optional[str] = QUANTUM_RISK_VULNERABLE
    elif WEAK_KIND_BROKEN_CIPHER in kinds or WEAK_KIND_EXPORT in kinds:
        risk_class = QUANTUM_RISK_AT_RISK
    else:
        risk_class = None
    return WeakSuiteText(" ".join(parts), recommendation, rsa or dh, " ".join(q) or _NO_NAMES_QUANTUM,
                         risk_class, True)
