"""The one shared recursive API route walker (Phase 260 SECG-01, D-01, A-01).

FastAPI exposes included routers in two shapes, and every test that inspects
``app.routes`` must handle both:

* fastapi < 0.141 (the local ``.venv`` pin, 0.135.2) flattens every
  ``include_router()`` route onto ``app.routes`` as a plain ``APIRoute`` whose
  ``path`` already carries the include prefix and whose ``dependencies``
  already carry include-time dependencies.
* fastapi >= 0.141 (CI resolves 0.166.0) keeps them under an
  ``_IncludedRouter`` wrapper. The real ``APIRoute`` objects live under
  ``original_router.routes``; the include prefix and the include-time
  dependencies (``include_router(..., dependencies=[...])``) live on
  ``include_context`` and are NOT copied onto ``route.dependencies``. Nested
  includes are further ``_IncludedRouter`` wrappers, so prefixes and
  dependencies accumulate down the tree.

A flat ``isinstance(route, APIRoute)`` loop over ``app.routes`` therefore sees
zero ``/api/`` routes under CI's FastAPI, and an auth gate built on it passes
vacuously.

The nested branch is duck-typed on the two attributes (``original_router`` and
``include_context``) rather than on the private class name, so a synthetic
wrapper in a test and the real class both take it. ``include_context`` may lack
a ``dependencies`` attribute (a bare ``SimpleNamespace(prefix=...)``), which is
treated as no dependencies.

``fastapi.routing.iter_route_contexts`` is deliberately not used: it does not
exist on 0.135.2, and the walker must give the same answer on both lines.
"""
from __future__ import annotations

import re
from typing import Iterable, Iterator

from fastapi.routing import APIRoute

_CONVERTER = re.compile(r"\{([^}:]+):[^}]+\}")


def _walk_leaves(
    routes: Iterable, prefix: str = "", inherited: tuple = ()
) -> Iterator[tuple[object, str, tuple]]:
    """Yield ``(route, full_path, inherited_dependencies)`` for every leaf route
    of any type, unwrapping ``_IncludedRouter`` wrappers on the way down."""
    for route in routes:
        original = getattr(route, "original_router", None)
        ctx = getattr(route, "include_context", None)
        if original is not None and ctx is not None:
            yield from _walk_leaves(
                original.routes,
                prefix + (getattr(ctx, "prefix", "") or ""),
                inherited + tuple(getattr(ctx, "dependencies", ()) or ()),
            )
        else:
            yield route, prefix + (getattr(route, "path", "") or ""), inherited


def walk_api_routes(
    routes: Iterable, prefix: str = "", inherited: tuple = ()
) -> Iterator[tuple[APIRoute, str, frozenset]]:
    """Yield ``(route, full_path, dependency_callables)`` for every APIRoute.

    ``full_path`` is the accumulated include prefix plus ``route.path``;
    ``dependency_callables`` is the frozenset of ``Depends(...).dependency``
    callables inherited from every enclosing include context plus the route's
    own ``dependencies`` (which include router-level ``APIRouter(dependencies=)``).

    Any other route type is not yielded here; ``unclassified_api_routes``
    reports the ones under ``/api/`` so a gate cannot miss them (260 WR-08).
    """
    for route, path, inh in _walk_leaves(routes, prefix, inherited):
        if isinstance(route, APIRoute):
            deps = frozenset(d.dependency for d in (*inh, *route.dependencies))
            yield route, path, deps


#: Non-APIRoute routes under ``/api/`` that a gate may accept, keyed on
#: ``(route type name, full path)`` with the reason. Empty: none exist today.
UNCLASSIFIED_API_ROUTE_EXEMPTIONS: dict[tuple[str, str], str] = {}


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def unclassified_api_routes(
    app, exemptions: dict[tuple[str, str], str] | None = None
) -> list[str]:
    """Every route under ``/api/`` that is not an ``APIRoute`` (a WebSocket
    route, a Starlette ``Route`` from ``app.add_route``, a ``Mount``, ...).

    FastAPI leaves these out of OpenAPI too, so the D-02 OpenAPI check cannot
    see them; the API-auth gates fail on any that is not in ``exemptions``.
    Returned as sorted ``"<TypeName> <path>"`` strings.
    """
    allowed = UNCLASSIFIED_API_ROUTE_EXEMPTIONS if exemptions is None else exemptions
    found = set()
    for route, path, _inh in _walk_leaves(app.routes):
        if isinstance(route, APIRoute) or not _is_api_path(path):
            continue
        name = type(route).__name__
        if (name, path) not in allowed:
            found.add(f"{name} {path}")
    return sorted(found)


def normalise_path(path: str) -> str:
    """Strip Starlette path converters: ``{fmt:path}`` -> ``{fmt}`` (OpenAPI form)."""
    return _CONVERTER.sub(r"{\1}", path)


_OPENAPI_METHODS = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options"}
)


def openapi_api_pairs(app) -> set[tuple[str, str]]:
    """``(METHOD, normalised_path)`` for every ``/api/`` operation in OpenAPI.

    D-02: an API-auth gate proves it saw the real route table by checking that
    this set is contained in the set it walked.
    """
    pairs = set()
    for path, ops in app.openapi()["paths"].items():
        if not path.startswith("/api/"):
            continue
        for method in ops:
            if method in _OPENAPI_METHODS:
                pairs.add((method.upper(), normalise_path(path)))
    return pairs


def walked_api_pairs(app) -> set[tuple[str, str]]:
    """``(METHOD, normalised_path)`` for every ``/api/`` route the walker finds."""
    pairs = set()
    for route, path, _deps in walk_api_routes(app.routes):
        if path.startswith("/api/"):
            for method in route.methods or ():
                pairs.add((method, normalise_path(path)))
    return pairs
