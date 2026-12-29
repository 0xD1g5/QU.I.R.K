"""Loopback mail-server stand-ins for the email suite check tests (Phase 278-06).

``EmailPeer`` listens on 127.0.0.1 (ephemeral port) and speaks implicit TLS (SMTPS, IMAPS,
POP3S) or STARTTLS (a minimal SMTP, IMAP or POP3 dialogue, then TLS). It reuses the server
certificate maker of ``tests.broker_tls_helpers``; no key is written into the repository.

What the peer saw is recorded, because the order of the scanner's steps is proven by what the
server received and not by a mock call count:

- ``connections``: one dict per accepted connection with ``hello_max`` (the highest TLS version the
  ClientHello offered: ``"1.0"``, ``"1.1"``, ``"1.2"``, ``"1.3"``, or None when no hello arrived),
  ``stalled`` (the peer held it without answering) and ``accepted_at`` (monotonic seconds).
- ``accepted``, ``peak_live`` (most connections open at one moment) and ``hellos(version)``.

``react`` is a callable ``react(hello, index) -> None | 'reset' | 'close' | 'alert' | 'internal_error' | 'text'``, asked for every
ClientHello (``hello`` has ``max``, ``ciphers`` and ``ids``, the suite ids offered).

``stall`` is a callable ``stall(phase, hello, index) -> bool`` (``hello`` is None before the ClientHello,
then a dict ``{"max": "1.2", "ciphers": 2}``: sslyze's per-suite probes offer one suite and the
signalling value, so ``ciphers <= 2``; its certificate handshakes offer many) asked at three places:
``"connect"`` (right after accept, nothing sent yet), ``"greeting"`` (STARTTLS modes: after the
greeting, when the client sends its next command) and ``"hello"`` (the ClientHello has arrived and
is about to be answered). When it returns True the peer holds the connection and says nothing until
the client closes, the peer closes, or ``stall_cap`` seconds pass.

Every socket has a timeout, every thread is a daemon, and ``close`` joins them and leaves no
listener behind.
"""
from __future__ import annotations

import socket
import ssl
import struct
import tempfile
import threading
import time
import warnings
from pathlib import Path

from tests.broker_tls_helpers import _make_server_cert

MODES = ("implicit", "smtp", "imap", "pop3")
_VERSION_NAMES = {0x0300: "SSL3", 0x0301: "1.0", 0x0302: "1.1", 0x0303: "1.2", 0x0304: "1.3"}


def parse_client_hello(data: bytes) -> tuple:
    """``(highest version, number of cipher suites offered)`` of a peeked ClientHello, ``(None, 0)`` if
    the bytes are not one. See :func:`parse_client_hello_max`."""
    top = parse_client_hello_max(data)
    count = 0
    try:
        pos = 11 + 32
        pos += 1 + data[pos]
        (count,) = struct.unpack(">H", data[pos:pos + 2])
        count //= 2
    except (IndexError, struct.error):
        pass
    return top, count


def parse_cipher_ids(data: bytes) -> tuple:
    """The cipher suite ids (16 bit) of a peeked ClientHello, ``()`` if the bytes are not one."""
    try:
        pos = 11 + 32
        pos += 1 + data[pos]
        (n,) = struct.unpack(">H", data[pos:pos + 2])
        raw = data[pos + 2:pos + 2 + n]
        return tuple(struct.unpack(">H", raw[i:i + 2])[0] for i in range(0, len(raw) - 1, 2))
    except (IndexError, struct.error):
        return ()


def parse_client_hello_max(data: bytes) -> str | None:
    """Highest TLS version a ClientHello (as peeked from the socket) offers, or None if it is not one.

    ``"1.3-only"`` is a hello whose supported_versions extension lists TLS 1.3 and nothing lower: what
    sslyze sends to enumerate TLS 1.3 suites. ``"1.3"`` offers TLS 1.3 and lower versions too."""
    if len(data) < 11 or data[0] != 0x16 or data[5] != 0x01:
        return None
    legacy = struct.unpack(">H", data[9:11])[0]
    best = legacy
    try:
        pos = 11 + 32
        sid = data[pos]
        pos += 1 + sid
        (cs_len,) = struct.unpack(">H", data[pos:pos + 2])
        pos += 2 + cs_len
        comp = data[pos]
        pos += 1 + comp
        (ext_total,) = struct.unpack(">H", data[pos:pos + 2])
        pos += 2
        end = pos + ext_total
        while pos + 4 <= end:
            etype, elen = struct.unpack(">HH", data[pos:pos + 4])
            body = data[pos + 4:pos + 4 + elen]
            if etype == 43 and body:  # supported_versions
                versions = [struct.unpack(">H", body[i:i + 2])[0] for i in range(1, len(body) - 1, 2)]
                versions = [v for v in versions if 0x0300 <= v <= 0x0304]
                if versions:
                    best = max(best, max(versions))
                    if set(versions) == {0x0304}:
                        return "1.3-only"
            pos += 4 + elen
    except (IndexError, struct.error):
        pass
    return _VERSION_NAMES.get(best, hex(best))


class EmailPeer:
    """TLS mail server on 127.0.0.1. Use as a context manager."""

    def __init__(
        self,
        mode: str = "implicit",
        *,
        min_version: ssl.TLSVersion | None = None,
        max_version: ssl.TLSVersion | None = None,
        ciphers: str | None = None,
        offer_starttls: bool = True,
        stall=None,
        react=None,
        stall_cap: float = 120.0,
        certfile: str | None = None,
        keyfile: str | None = None,
        workdir: Path | None = None,
    ):
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}; expected one of {MODES}")
        self.mode = mode
        self.offer_starttls = offer_starttls
        self.stall = stall
        self.react = react
        self.stall_cap = stall_cap
        self._tmp = None
        if certfile is None or keyfile is None:
            if workdir is None:
                self._tmp = tempfile.TemporaryDirectory(prefix="emailpeer-")
                workdir = Path(self._tmp.name)
            certfile, keyfile = _make_server_cert(Path(workdir))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile, keyfile)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)  # TLSv1 and TLSv1_1 are deprecated names
            if min_version is not None:
                ctx.minimum_version = min_version
            if max_version is not None:
                ctx.maximum_version = max_version
        if ciphers is not None:
            ctx.set_ciphers(ciphers)
        self._ctx = ctx

        self._lock = threading.Lock()
        self.accepted = 0
        self.live = 0
        self.peak_live = 0
        self.handshakes = 0
        self.connections: list[dict] = []
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(128)
        self._sock.settimeout(0.2)
        self.host = "127.0.0.1"
        self.port = self._sock.getsockname()[1]
        self._acceptor = threading.Thread(target=self._accept_loop, daemon=True)
        self._acceptor.start()

    # -- context manager -------------------------------------------------
    def __enter__(self) -> "EmailPeer":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._acceptor.join(timeout=5)
        for t in list(self._threads):
            t.join(timeout=5)
        leaked = [t for t in [self._acceptor, *self._threads] if t.is_alive()]
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None
        assert not leaked, "EmailPeer thread leaked"

    # -- what the peer saw ----------------------------------------------
    def hellos(self, version: str) -> int:
        """Connections whose ClientHello offered at most ``version`` as its highest version."""
        with self._lock:
            return sum(1 for c in self.connections if c["hello_max"] == version)

    def summary(self) -> dict:
        with self._lock:
            by: dict = {}
            for c in self.connections:
                key = c["hello_max"] or "no-hello"
                by[key] = by.get(key, 0) + 1
            return {"accepted": self.accepted, "peak_live": self.peak_live,
                    "handshakes": self.handshakes, "by_hello": by,
                    "stalled": sum(1 for c in self.connections if c["stalled"])}

    # -- server ----------------------------------------------------------
    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with self._lock:
                self.accepted += 1
                index = self.accepted
                self.live += 1
                self.peak_live = max(self.peak_live, self.live)
                rec = {"index": index, "hello_max": None, "n_ciphers": 0, "stalled": False,
                       "accepted_at": time.monotonic(), "tls": False}
                self.connections.append(rec)
            t = threading.Thread(target=self._serve_one, args=(conn, rec), daemon=True)
            with self._lock:
                self._threads.append(t)
            t.start()

    def _serve_one(self, conn: socket.socket, rec: dict) -> None:
        try:
            conn.settimeout(5.0)
            if self._maybe_stall(conn, rec, "connect", None):
                return
            if self.mode != "implicit":
                if not self._starttls_dialogue(conn, rec):
                    return
            self._tls(conn, rec)
        except (OSError, ssl.SSLError):
            pass
        finally:
            with self._lock:
                self.live -= 1
            try:
                conn.close()
            except OSError:
                pass

    def _maybe_stall(self, conn, rec, phase, hello) -> bool:
        if self.stall is None or not self.stall(phase, hello, rec["index"]):
            return False
        rec["stalled"] = True
        end = time.monotonic() + self.stall_cap
        while not self._stop.is_set() and time.monotonic() < end:
            try:
                conn.settimeout(0.2)
                if conn.recv(4096) == b"":
                    return True
            except socket.timeout:
                continue
            except OSError:
                return True
        return True

    def _react(self, conn, action: str) -> None:
        """What a server that does not like a ClientHello does: ``reset`` (TCP RST), ``close`` (a plain FIN
        with no alert) or ``alert`` (a fatal handshake_failure alert, as a proper TLS server sends), ``internal_error`` (a fatal
        internal_error alert) or ``text`` (a plain-text 421 line, then a close: no TLS record at all)."""
        if action == "alert":
            conn.sendall(b"\x15\x03\x03\x00\x02\x02\x28")
        elif action in ("internal_error", "text"):
            conn.recv(16384)  # consume the hello first, so the answer is read before any reset
            if action == "internal_error":  # a fatal internal_error alert (80): what a server under load can send
                conn.sendall(b"\x15\x03\x03\x00\x02\x02\x50")
            else:  # a plain-text line, as a mail server over its connection limit writes it
                conn.sendall(b"421 Too many concurrent SMTP connections from this IP address; try again later\r\n")
        elif action == "reset":
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        try:
            if action == "close":
                conn.recv(16384)  # consume the hello, so the close is a FIN and not a reset
            conn.close()
        except OSError:
            pass

    def _readline(self, conn) -> bytes:
        buf = b""
        end = time.monotonic() + 5.0
        while not buf.endswith(b"\n") and time.monotonic() < end and not self._stop.is_set():
            try:
                conn.settimeout(0.5)
                chunk = conn.recv(1)
            except socket.timeout:
                continue
            if not chunk:
                break
            buf += chunk
        return buf

    def _starttls_dialogue(self, conn, rec) -> bool:
        """The plaintext part. True when the client asked for STARTTLS and the upgrade is next."""
        greeting = {
            "smtp": b"220 mail.test ESMTP ready\r\n",
            "imap": b"* OK [CAPABILITY IMAP4rev1" + (b" STARTTLS" if self.offer_starttls else b"") + b"] ready\r\n",
            "pop3": b"+OK ready\r\n",
        }[self.mode]
        conn.sendall(greeting)
        first = True
        for _ in range(12):
            line = self._readline(conn)
            if not line:
                return False
            if first:
                first = False
                if self._maybe_stall(conn, rec, "greeting", None):
                    return False
            text = line.strip().decode("latin-1")
            upper = text.upper()
            if self.mode == "smtp":
                if upper.startswith("EHLO"):
                    lines = [b"250-mail.test\r\n"] + ([b"250-STARTTLS\r\n"] if self.offer_starttls else []) + [b"250 8BITMIME\r\n"]
                    conn.sendall(b"".join(lines))
                elif upper.startswith("HELO"):
                    conn.sendall(b"250 mail.test\r\n")
                elif upper.startswith("STARTTLS") and self.offer_starttls:
                    conn.sendall(b"220 Ready to start TLS\r\n")
                    return True
                elif upper.startswith("QUIT"):
                    conn.sendall(b"221 bye\r\n")
                    return False
                else:
                    conn.sendall(b"502 not implemented\r\n")
            elif self.mode == "imap":
                parts = text.split(" ", 2)
                tag = parts[0] if parts else "*"
                cmd = parts[1].upper() if len(parts) > 1 else ""
                if cmd == "CAPABILITY":
                    conn.sendall(b"* CAPABILITY IMAP4rev1" + (b" STARTTLS" if self.offer_starttls else b"") + b"\r\n"
                                 + tag.encode() + b" OK done\r\n")
                elif cmd == "STARTTLS" and self.offer_starttls:
                    conn.sendall(tag.encode() + b" OK Begin TLS negotiation now\r\n")
                    return True
                elif cmd == "LOGOUT":
                    conn.sendall(b"* BYE\r\n" + tag.encode() + b" OK done\r\n")
                    return False
                else:
                    conn.sendall(tag.encode() + b" BAD unknown\r\n")
            else:  # pop3
                if upper.startswith("CAPA"):
                    conn.sendall(b"+OK\r\n" + (b"STLS\r\n" if self.offer_starttls else b"") + b"USER\r\n.\r\n")
                elif upper.startswith("STLS") and self.offer_starttls:
                    conn.sendall(b"+OK Begin TLS negotiation\r\n")
                    return True
                elif upper.startswith("QUIT"):
                    conn.sendall(b"+OK bye\r\n")
                    return False
                else:
                    conn.sendall(b"-ERR unknown\r\n")
        return False

    def _after_starttls(self, tls) -> None:
        """The dialogue over the upgraded connection: answer EHLO, CAPABILITY or CAPA, end on QUIT."""
        for _ in range(6):
            line = self._readline(tls)
            if not line:
                return
            text = line.strip().decode("latin-1")
            upper = text.upper()
            if self.mode == "smtp":
                if upper.startswith("EHLO"):
                    tls.sendall(b"250-mail.test\r\n250 8BITMIME\r\n")
                elif upper.startswith("QUIT"):
                    tls.sendall(b"221 bye\r\n")
                    return
                else:
                    tls.sendall(b"250 ok\r\n")
            elif self.mode == "imap":
                tag = text.split(" ", 1)[0] if text else "*"
                if "LOGOUT" in upper:
                    tls.sendall(b"* BYE\r\n" + tag.encode() + b" OK done\r\n")
                    return
                tls.sendall(b"* CAPABILITY IMAP4rev1\r\n" + tag.encode() + b" OK done\r\n")
            else:
                if upper.startswith("QUIT"):
                    tls.sendall(b"+OK bye\r\n")
                    return
                tls.sendall(b"+OK\r\n")

    def _tls(self, conn, rec) -> None:
        # Peek the ClientHello (do not consume it) so the peer can say which version the client offered.
        end = time.monotonic() + 5.0
        data = b""
        while time.monotonic() < end and not self._stop.is_set():
            try:
                conn.settimeout(0.5)
                data = conn.recv(16384, socket.MSG_PEEK)
            except socket.timeout:
                continue
            if len(data) >= 9 and data[0] == 0x16:
                (rec_len,) = struct.unpack(">H", data[3:5])
                if len(data) >= min(5 + rec_len, 16384):
                    break
            elif data:
                break
            else:
                return
            time.sleep(0.005)
        rec["hello_max"], rec["n_ciphers"] = parse_client_hello(data)
        hello = None if rec["hello_max"] is None else {"max": rec["hello_max"], "ciphers": rec["n_ciphers"]}
        if hello is not None:
            hello["ids"] = parse_cipher_ids(data)
            rec["ids"] = hello["ids"]
        if self._maybe_stall(conn, rec, "hello", hello):
            return
        action = self.react(hello, rec["index"]) if (self.react and hello is not None) else None
        if action:
            rec["reaction"] = action
            self._react(conn, action)
            return
        conn.settimeout(5.0)
        try:
            tls = self._ctx.wrap_socket(conn, server_side=True)
        except (ssl.SSLError, OSError):
            return
        rec["tls"] = True
        with self._lock:
            self.handshakes += 1
        try:
            tls.settimeout(1.0)
            if self.mode == "implicit":
                tls.recv(512)  # a scanner may say a little; a mail server would wait for a command
            else:
                self._after_starttls(tls)
        except (OSError, ssl.SSLError):
            pass
        finally:
            try:
                tls.close()
            except OSError:
                pass
