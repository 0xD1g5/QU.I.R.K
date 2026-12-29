"""The bounded daemon worker that runs one sslyze scan for the email and broker scanners (Phase 278 D-42, D-57, D-64).

sslyze has no cancel. A scan that stalls (or, on sslyze 6, one whose connectivity tester thread died on an
unexpected record) cannot be stopped from outside, so the scan runs on a daemon thread and the caller is released
at a deadline. The thread keeps what it holds, its process-wide slot and its host's share, until it really ends:
that is what bounds threads and sockets (D-42) and what keeps one stalling host from taking the workers of the
others (D-57). Both returns happen in one ``finally``, so a slot comes back on every path that ends the worker.

D-64: the time of a task has two parts with two bounds. ``acquire_wait`` bounds the wait for a worker (the host's
share and a process slot); ``after_grant`` is called when both are granted and returns how long the scan may then
run, so a port that queued behind its host's other ports still gets its whole deadline. A wait that runs out raises
``SlotWaitExpired`` (``ProcessSlotsBusy`` when it was the process limit); a host whose workers have all been abandoned raises ``SlotsAbandoned`` at once.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional


class WorkerTimeout(Exception):
    """The worker did not finish (or no slot was free) within the time given."""


class SlotUnavailable(WorkerTimeout):
    """No worker could be started: the host holds its share, or the process limit is reached."""


class SlotWaitExpired(SlotUnavailable):
    """The wait for a free worker ran out. The workers may be perfectly healthy, only busy."""


class ProcessSlotsBusy(SlotWaitExpired):
    """The wait for a free process-wide worker ran out."""


class SlotsAbandoned(SlotUnavailable):
    """Every worker the host may hold has been abandoned (stalled): none will be free in time."""


class Ticket:
    __slots__ = ("abandoned", "ended")

    def __init__(self) -> None:
        self.abandoned = False
        self.ended = False


class PerHostCap:
    """At most ``cap`` workers per host key, live or abandoned (D-57).

    A caller that finds the host at its cap waits for a sibling to end, until its own time is up
    (``SlotWaitExpired``); it is refused at once when every one of the host's workers has been abandoned
    (``SlotsAbandoned``: they end only when sslyze gives up, minutes later, so waiting is pointless). Entries of
    hosts without workers are dropped.
    """

    def __init__(self, cap: int) -> None:
        self._cap = max(1, int(cap))
        self._cond = threading.Condition()
        self._live: dict = {}
        self._abandoned: dict = {}

    def acquire(self, key, wait: float) -> Ticket:
        end = time.monotonic() + max(0.0, wait)
        with self._cond:
            while True:
                if self._abandoned.get(key, 0) >= self._cap:
                    raise SlotsAbandoned(f"host {key} holds {self._cap} abandoned workers")
                if self._live.get(key, 0) < self._cap:
                    self._live[key] = self._live.get(key, 0) + 1
                    return Ticket()
                remaining = end - time.monotonic()
                if remaining <= 0:
                    raise SlotWaitExpired(f"host {key} holds {self._cap} workers")
                self._cond.wait(remaining)

    def abandon(self, key, ticket: Ticket) -> None:
        """The caller leaves; the worker keeps running and keeps counting against the host."""
        with self._cond:
            if not ticket.ended and not ticket.abandoned:
                ticket.abandoned = True
                self._abandoned[key] = self._abandoned.get(key, 0) + 1

    def end(self, key, ticket: Ticket) -> None:
        """The worker ended (or was never started)."""
        with self._cond:
            if ticket.ended:
                return
            ticket.ended = True
            self._live[key] = self._live.get(key, 0) - 1
            if self._live[key] <= 0:
                self._live.pop(key, None)
            if ticket.abandoned:
                self._abandoned[key] = self._abandoned.get(key, 0) - 1
                if self._abandoned[key] <= 0:
                    self._abandoned.pop(key, None)
            self._cond.notify_all()

    def idle(self) -> bool:
        with self._cond:
            return not self._live and not self._abandoned


def run_in_daemon(
    fn: Callable[[], Any],
    wait: float,
    slots: threading.BoundedSemaphore,
    name: str = "quirk-sslyze-worker",
    cap: Optional[PerHostCap] = None,
    key: Any = None,
    *,
    acquire_wait: Optional[float] = None,
    after_grant: Optional[Callable[[], float]] = None,
) -> Any:
    """Run ``fn()`` on a daemon thread and return its value, waiting at most ``wait`` seconds.

    Re-raises what ``fn`` raised, in the caller's thread, so the caller's own exception handling is unchanged.
    Raises ``SlotUnavailable`` (``SlotWaitExpired`` or ``SlotsAbandoned``) when the host (``cap`` and ``key``,
    D-57) or the process (``slots``) has no free worker in time, and ``WorkerTimeout`` when the worker is still
    running at the end: the caller is released, the worker keeps its slots until it ends on its own and counts as
    abandoned against its host. The thread is a daemon, never one of a ``ThreadPoolExecutor`` (those are joined
    at interpreter exit), so a stalled peer cannot keep the process alive (D-42).

    D-64: by default ``wait`` covers the wait for the slots and the run together. With ``acquire_wait`` the wait
    for the slots has its own bound, and with ``after_grant`` the run time is whatever that callable returns
    once the slots are granted (``wait`` is then not used for the run).
    """
    started = time.monotonic()
    first_wait = wait if acquire_wait is None else acquire_wait
    if first_wait <= 0:
        raise WorkerTimeout()
    ticket = cap.acquire(key, first_wait) if cap is not None else None
    if not slots.acquire(timeout=max(0.0, first_wait - (time.monotonic() - started))):
        if cap is not None:
            cap.end(key, ticket)
        raise ProcessSlotsBusy("no free worker in the process")
    granted = time.monotonic()
    try:
        run_wait = after_grant() if after_grant is not None else wait - (granted - started)
    except BaseException:
        slots.release()
        if cap is not None:
            cap.end(key, ticket)
        raise
    box: dict = {}
    done = threading.Event()

    def _body() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # handed to the caller; never lost in the thread
            box["error"] = exc
        finally:
            slots.release()
            if cap is not None:
                cap.end(key, ticket)
            done.set()

    worker = threading.Thread(target=_body, name=name, daemon=True)
    try:
        worker.start()
    except BaseException:
        slots.release()
        if cap is not None:
            cap.end(key, ticket)
        raise
    if not done.wait(max(0.0, run_wait - (time.monotonic() - granted))):
        if cap is not None:
            cap.abandon(key, ticket)
        raise WorkerTimeout()
    if "error" in box:
        raise box["error"]
    return box.get("value")
