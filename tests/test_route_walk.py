"""Phase 260 SECG-01 (D-01, D-02, D-04, A-01): the shared recursive route walker.

FastAPI 0.135.2 (local ``.venv``) flattens ``include_router()`` routes onto
``app.routes``; FastAPI 0.166.0 (CI) keeps them under ``_IncludedRouter``
wrappers. Every test here must pass on both lines, and the synthetic-wrapper
tests exercise the nested branch even where the local pin never builds one.
"""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

from fastapi import Depends
from fastapi.routing import APIRoute

from tests._route_walk import normalise_path, walk_api_routes


def _endpoint():
    return None


def _wrapper(routes, prefix, dependencies=None):
    """A duck-typed ``_IncludedRouter``: ``original_router`` + ``include_context``."""
    ctx = SimpleNamespace(prefix=prefix)
    if dependencies is not None:
        ctx.dependencies = dependencies
    cls = type("_IncludedRouter", (), {})
    wrapped = cls()
    wrapped.original_router = SimpleNamespace(routes=routes)
    wrapped.include_context = ctx
    return wrapped


def _walked_api_pairs(app) -> set[tuple[str, str]]:
    pairs = set()
    for route, path, _deps in walk_api_routes(app.routes):
        if not path.startswith("/api/"):
            continue
        for method in route.methods or ():
            pairs.add((method, normalise_path(path)))
    return pairs


def _openapi_api_pairs(app) -> set[tuple[str, str]]:
    methods = {"get", "post", "put", "patch", "delete", "head", "options"}
    pairs = set()
    for path, ops in app.openapi()["paths"].items():
        if not path.startswith("/api/"):
            continue
        for method in ops:
            if method in methods:
                pairs.add((method.upper(), normalise_path(path)))
    return pairs


def test_walker_finds_api_routes(monkeypatch):
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    from quirk.dashboard.api.app import create_app

    paths = [p for _r, p, _d in walk_api_routes(create_app().routes)]
    assert any(p.startswith("/api/") for p in paths), paths


def test_walker_covers_openapi_api_paths(monkeypatch):
    """D-02: OpenAPI's /api/ set is a subset of the walker's (fresh app each)."""
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    from quirk.dashboard.api.app import create_app

    walked = _walked_api_pairs(create_app())
    documented = _openapi_api_pairs(create_app())
    assert documented, "OpenAPI documents no /api/ routes: comparison is vacuous"
    missing = documented - walked
    assert not missing, f"routes in OpenAPI but not walked: {sorted(missing)}"


def test_normalise_path_strips_converter():
    assert normalise_path("/api/reports/latest/{fmt:path}") == "/api/reports/latest/{fmt}"
    assert (
        normalise_path("/api/scans/{scan_id:path}/reports/{fmt:path}")
        == "/api/scans/{scan_id}/reports/{fmt}"
    )
    assert normalise_path("/api/scans/{scan_id}") == "/api/scans/{scan_id}"


def test_synthetic_nested_include_carries_include_dependencies():
    """A-01: include-time dependencies live on include_context under 0.166."""
    from quirk.dashboard.api.middleware.auth import require_auth

    inner_route = APIRoute("/y", endpoint=_endpoint, methods=["GET"])
    inner = _wrapper([inner_route], "/x", dependencies=[])
    outer = _wrapper([inner], "/api", dependencies=[Depends(require_auth)])

    found = list(walk_api_routes([outer]))
    assert len(found) == 1, found
    route, path, deps = found[0]
    assert route is inner_route
    assert path == "/api/x/y"
    assert require_auth in deps


def test_context_without_dependencies_still_recurses():
    inner_route = APIRoute("/scans", endpoint=_endpoint, methods=["GET"])
    wrapped = _wrapper([inner_route], "/api")
    assert not hasattr(wrapped.include_context, "dependencies")

    found = list(walk_api_routes([wrapped]))
    assert [(r, p) for r, p, _d in found] == [(inner_route, "/api/scans")]
    assert found[0][2] == frozenset()


def test_flat_apiroute_is_yielded():
    from quirk.dashboard.api.middleware.auth import require_auth

    route = APIRoute(
        "/api/flat",
        endpoint=_endpoint,
        methods=["GET"],
        dependencies=[Depends(require_auth)],
    )
    found = list(walk_api_routes([route]))
    assert found == [(route, "/api/flat", frozenset({require_auth}))]


# --------------------------------------------------------------------------
# Single-walker guard (D-01): no test re-grows a flat APIRoute loop
# --------------------------------------------------------------------------

_TESTS_DIR = Path(__file__).resolve().parent
_WALKER_FILE = "_route_walk.py"


def _is_routes_iter(node) -> bool:
    """``<anything>.routes`` as a loop or comprehension iterable."""
    return isinstance(node, ast.Attribute) and node.attr == "routes"


def _has_apiroute_isinstance(nodes) -> bool:
    for top in nodes:
        for node in ast.walk(top):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "isinstance"
                and len(node.args) == 2
            ):
                continue
            for name in ast.walk(node.args[1]):
                if isinstance(name, ast.Name) and name.id == "APIRoute":
                    return True
                if isinstance(name, ast.Attribute) and name.attr == "APIRoute":
                    return True
    return False


class _FlatLoopFinder(ast.NodeVisitor):
    def __init__(self):
        self.stack: list[str] = []
        self.found: set[str] = set()

    def _scoped(self, node):
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = _scoped
    visit_AsyncFunctionDef = _scoped
    visit_ClassDef = _scoped

    def _qualname(self) -> str:
        return ".".join(self.stack) or "<module>"

    def visit_For(self, node):
        if _is_routes_iter(node.iter) and _has_apiroute_isinstance(node.body):
            self.found.add(self._qualname())
        self.generic_visit(node)

    visit_AsyncFor = visit_For

    def _comprehension(self, node):
        for gen in node.generators:
            if _is_routes_iter(gen.iter):
                parts = list(gen.ifs)
                parts.append(getattr(node, "elt", None) or node.key)
                if _has_apiroute_isinstance(parts):
                    self.found.add(self._qualname())
        self.generic_visit(node)

    visit_ListComp = _comprehension
    visit_SetComp = _comprehension
    visit_GeneratorExp = _comprehension
    visit_DictComp = _comprehension


def flat_route_loops(source: str) -> set[str]:
    """Function qualnames in ``source`` that iterate ``.routes`` with an APIRoute isinstance."""
    finder = _FlatLoopFinder()
    finder.visit(ast.parse(source))
    return finder.found


def test_single_walker_guard():
    """Only tests/_route_walk.py may pair ``.routes`` iteration with isinstance(APIRoute).

    Findings are keyed by (file, function qualname), never line numbers. The
    file set is read from disk at run time.
    """
    offenders = []
    for path in sorted(_TESTS_DIR.glob("*.py")):
        if path.name == _WALKER_FILE:
            continue
        for qualname in sorted(flat_route_loops(path.read_text(encoding="utf-8"))):
            offenders.append((path.name, qualname))
    assert offenders == [], (
        "flat route loops found; use tests._route_walk.walk_api_routes "
        f"(a flat loop sees zero routes under FastAPI >= 0.141): {offenders}"
    )


def test_single_walker_guard_can_fail():
    snippet = (
        "from fastapi.routing import APIRoute\n"
        "def collect(app):\n"
        "    for r in app.routes:\n"
        "        if isinstance(r, APIRoute):\n"
        "            yield r\n"
        "class Holder:\n"
        "    def paths(self, app):\n"
        "        return [r.path for r in app.routes if isinstance(r, APIRoute)]\n"
        "def fine(app):\n"
        "    for r in app.routes:\n"
        "        print(r)\n"
    )
    assert flat_route_loops(snippet) == {"collect", "Holder.paths"}
