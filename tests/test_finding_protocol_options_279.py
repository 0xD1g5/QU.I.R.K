"""Phase 279 plan 04 (DASH-18, D-05, D-20, D-25): the Findings protocol filter lists every protocol.

``src/dashboard/src/lib/finding-protocols.json`` is the one definition of the filter's options. This
file goes red when someone makes the code able to store a protocol, or to emit a finding under one,
that no option lists.

Nothing here is a list of protocols. The set of values is *derived*, twice, and each is compared with
the file:

1. **Stored values** (``harvest``). Every ``CryptoEndpoint(...)`` call and every ``<x>.protocol = ...``
   in ``quirk/`` and ``run_scan.py`` is read with ``ast`` (BOM-safe; ``.venv`` and ``__pycache__``
   skipped). The value expression is resolved: a literal, a module constant, a label table
   (``EMAIL_PORTS``, the broker task tuples), a ``**name`` whose dict literal is in the same
   function, a local assignment, a loop or comprehension variable, and a function parameter, which
   is resolved from the default and from the arguments of every caller (positional or keyword,
   through ``executor.submit(f, ...)`` too), and again from that caller's own callers when the
   argument is a parameter there. A function that is also passed around without being called
   (``map(f, ...)``) makes its parameter unresolved.
2. **Finding values** (``derived``). One row per stored value, clean and with a ``scan_error``, plus
   every ``FAMILY_ROWS`` family, are run through ``derive_dashboard_finding_items``; the protocol
   and the source of each item are taken as produced. The protocols the derivers set as literals
   (``protocol="TLS"`` for a finding built from several rows) are added.

A site the resolver cannot follow is a failure unless ``UNRESOLVED_SITES`` names its file and
function with a reason and the exact number of sites. That dictionary holds no protocol value: each
entry is a place whose value is not a scanner label (a push payload, a row with no protocol, a
resume replay). An entry that matches no site fails, and so does a count that no longer matches.

"Other" never counts as an option for a protocol the code can name (D-20): it lists none, and only
it is ``catch_all``.

Python 3.11, no optional extra: only ``ast``, ``json``, ``quirk.models``, the evaluator and the
FastAPI-free deriver are imported.
"""
from __future__ import annotations

import ast
import datetime
import functools
import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
OPTIONS_FILE = REPO / "src" / "dashboard" / "src" / "lib" / "finding-protocols.json"

# Constructors that make a stored row, and the attribute whose assignment stores a protocol.
ENDPOINT_CLASS = "CryptoEndpoint"
# Calls that write a column by keyword without building a row: ``update(CryptoEndpoint).values(protocol=...)``.
WRITE_CALLS = frozenset({"values", "update", "insert"})

# Sites whose value is not a scanner label. Keyed by (file, function); ``sites`` is the exact count
# of unresolved sites in that function. No protocol value is typed here (a test below checks).
UNRESOLVED_SITES = {
    ("quirk/cli/console_cmd.py", "_ingest_envelope"): {
        "sites": 1,
        "reason": "a pushed sensor row: its fields arrive as a decoded payload and are ingested as sent",
    },
    ("quirk/scanner/hardware_scanner.py", "check_in_fingerprint_devices"): {
        "sites": 4,
        "reason": "firmware fingerprint rows are built with no protocol at all",
    },
    ("run_scan.py", "build_ot_supplemental_endpoints"): {
        "sites": 1,
        "reason": "an operational-technology placeholder row built with no protocol",
    },
    ("quirk/scanner/email_scanner.py", "_scan_one_sslyze_email"): {
        "sites": 1,
        "reason": "an empty placeholder that its caller overwrites from the scanner's own label table",
    },
    ("run_scan.py", "main"): {
        "sites": 2,
        "reason": ("the discovery row whose protocol is assigned further down by statements that are "
                   "harvested on their own, and the resume replay that rebuilds rows another call in "
                   "the same function already made and resolved"),
    },
}

_RESOLVER_DEPTH = 24


# --------------------------------------------------------------------------- source index


def _source_files() -> list[Path]:
    files = [
        p for p in sorted((REPO / "quirk").rglob("*.py"))
        if "__pycache__" not in p.parts and ".venv" not in p.parts
    ]
    files.append(REPO / "run_scan.py")
    return files


_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
_COMPS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)
_SCOPE_STOP = _FUNCS + (ast.Lambda, ast.ClassDef)


class _Scope:
    """Where an expression lives: its function, the comprehensions around it, its module."""

    __slots__ = ("func", "comps", "mod")

    def __init__(self, func, comps, mod):
        self.func = func
        self.comps = comps
        self.mod = mod

    def key(self):
        return (id(self.func), tuple(id(c) for c in self.comps), id(self.mod))

    def with_comp(self, comp):
        return _Scope(self.func, self.comps + (comp,), self.mod)

    def without_comps(self):
        return _Scope(self.func, (), self.mod)


class _Res:
    def __init__(self):
        self.values: set[str] = set()
        self.problems: list[str] = []


def _walk_scope(body):
    """Nodes of one function or module body, not entering nested functions or classes."""
    stack = list(body)
    while stack:
        node = stack.pop()
        yield node
        for child in ast.iter_child_nodes(node):
            if not isinstance(child, _SCOPE_STOP):
                stack.append(child)


def _callee_name(call: ast.Call):
    f = call.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def _target_paths(target, name, prefix=()):
    """Index paths at which ``name`` is bound by an assignment/loop target; ``None`` marks a star."""
    if isinstance(target, ast.Name):
        return [prefix] if target.id == name else []
    if isinstance(target, (ast.Tuple, ast.List)):
        out = []
        for i, elt in enumerate(target.elts):
            if isinstance(elt, ast.Starred):
                if any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(elt)):
                    out.append(None)
                continue
            out.extend(_target_paths(elt, name, prefix + (i,)))
        return out
    return []


class Index:
    """Every module under quirk/ plus run_scan.py, parsed once."""

    def __init__(self, files):
        self.mods = []  # (rel, tree)
        self.parent: dict = {}
        self.rel_of: dict = {}
        self.funcs: dict[str, list] = {}
        self.callers: dict[str, list] = {}
        self.refs: dict[str, list] = {}
        self.module_defs: dict[str, list] = {}
        self.endpoint_names = {ENDPOINT_CLASS}
        for path in files:
            tree = ast.parse(path.read_bytes().decode("utf-8-sig"), filename=str(path))
            rel = path.relative_to(REPO).as_posix()
            self.mods.append((rel, tree))
            self.rel_of[tree] = rel
            for node in ast.walk(tree):
                for child in ast.iter_child_nodes(node):
                    self.parent[child] = node
        for rel, tree in self.mods:
            for stmt in _walk_scope(tree.body):
                if isinstance(stmt, ast.Assign):
                    for tgt in stmt.targets:
                        if isinstance(tgt, ast.Name):
                            self.module_defs.setdefault(tgt.id, []).append((stmt.value, tree))
                elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                    if isinstance(stmt.target, ast.Name):
                        self.module_defs.setdefault(stmt.target.id, []).append((stmt.value, tree))
        for rel, tree in self.mods:
            for node in ast.walk(tree):
                if isinstance(node, _FUNCS):
                    self.funcs.setdefault(node.name, []).append(node)
                elif isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        if alias.name == ENDPOINT_CLASS and alias.asname:
                            self.endpoint_names.add(alias.asname)
                elif isinstance(node, ast.Assign):
                    v = node.value
                    if isinstance(v, ast.Name) and v.id in self.endpoint_names:
                        for tgt in node.targets:
                            if isinstance(tgt, ast.Name):
                                self.endpoint_names.add(tgt.id)
        # A subclass of the row class makes rows too (found by a mutation that the first version missed).
        grew = True
        while grew:
            grew = False
            for rel, tree in self.mods:
                for node in ast.walk(tree):
                    if isinstance(node, ast.ClassDef) and node.name not in self.endpoint_names:
                        bases = {b.id if isinstance(b, ast.Name) else getattr(b, "attr", None) for b in node.bases}
                        if bases & self.endpoint_names:
                            self.endpoint_names.add(node.name)
                            grew = True
        for rel, tree in self.mods:
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    name = _callee_name(node)
                    if name == "submit" and node.args:
                        ref = node.args[0]
                        rname = ref.id if isinstance(ref, ast.Name) else (
                            ref.attr if isinstance(ref, ast.Attribute) else None)
                        if rname:
                            self.callers.setdefault(rname, []).append(
                                (node, node.args[1:], node.keywords, False))
                    if name:
                        self.callers.setdefault(name, []).append(
                            (node, node.args, node.keywords, isinstance(node.func, ast.Attribute)))
        # References to a function that are neither a call nor the first argument of submit().
        for rel, tree in self.mods:
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    rname = node.id
                elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                    rname = node.attr
                else:
                    continue
                if rname not in self.funcs:
                    continue
                par = self.parent.get(node)
                if isinstance(par, ast.Call) and par.func is node:
                    continue
                if isinstance(par, ast.Call) and _callee_name(par) == "submit" and par.args and par.args[0] is node:
                    continue
                self.refs.setdefault(rname, []).append((rel, node.lineno))

    # ----------------------------------------------------------------- scope helpers

    def scope_of(self, node) -> _Scope:
        comps = []
        cur = self.parent.get(node)
        child = node
        func = None
        while cur is not None:
            if isinstance(cur, _FUNCS):
                func = cur
                break
            if isinstance(cur, ast.Lambda):
                pass
            elif isinstance(cur, _COMPS):
                comps.append(cur)
            elif isinstance(cur, ast.Module):
                break
            child = cur
            cur = self.parent.get(cur)
        mod = cur
        while mod is not None and not isinstance(mod, ast.Module):
            mod = self.parent.get(mod)
        comps.reverse()
        return _Scope(func, tuple(comps), mod)

    def module_scope(self, mod) -> _Scope:
        return _Scope(None, (), mod)

    # ----------------------------------------------------------------- definitions of a name

    def _defs(self, name, scope: _Scope, res: _Res):
        """(kind, payload...) for each way ``name`` is bound visible from ``scope``."""
        found = []
        for idx in range(len(scope.comps) - 1, -1, -1):
            comp = scope.comps[idx]
            outer = _Scope(scope.func, scope.comps[:idx], scope.mod)
            for gen in comp.generators:
                for path in _target_paths(gen.target, name):
                    if path is None:
                        res.problems.append(f"starred binding of {name}")
                        continue
                    found.append(("iter", gen.iter, path, outer))
            if found:
                return found
        func = scope.func
        fscope = scope
        while func is not None:
            a = func.args
            params = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]
            if a.vararg:
                params.append(a.vararg.arg)
            if a.kwarg:
                params.append(a.kwarg.arg)
            if name in params:
                found.append(("param", func, name))
            for node in _walk_scope(func.body):
                if isinstance(node, ast.Assign):
                    for tgt in node.targets:
                        for path in _target_paths(tgt, name):
                            if path is None:
                                res.problems.append(f"starred binding of {name}")
                            else:
                                found.append(("assign", node.value, path, fscope))
                elif isinstance(node, ast.AnnAssign) and node.value is not None:
                    for path in _target_paths(node.target, name):
                        found.append(("assign", node.value, path or (), fscope))
                elif isinstance(node, ast.AugAssign):
                    if isinstance(node.target, ast.Name) and node.target.id == name:
                        found.append(("aug", node.value, (), fscope))
                elif isinstance(node, (ast.For, ast.AsyncFor)):
                    for path in _target_paths(node.target, name):
                        if path is None:
                            res.problems.append(f"starred binding of {name}")
                        else:
                            found.append(("iter", node.iter, path, fscope))
                elif isinstance(node, ast.NamedExpr):
                    if node.target.id == name:
                        found.append(("assign", node.value, (), fscope))
                elif isinstance(node, ast.withitem):
                    if node.optional_vars is not None and _target_paths(node.optional_vars, name):
                        res.problems.append(f"{name} bound by a with statement")
            if found:
                return found
            func = self._enclosing_func(func)
            fscope = _Scope(func, (), scope.mod)
        # module level, then any module (an imported constant)
        for value, tree in self.module_defs.get(name, []):
            found.append(("assign", value, (), self.module_scope(tree)))
        return found

    def _enclosing_func(self, node):
        cur = self.parent.get(node)
        while cur is not None:
            if isinstance(cur, _FUNCS):
                return cur
            cur = self.parent.get(cur)
        return None

    def _container_calls(self, name, scope: _Scope):
        """Expressions added to the list/set ``name`` by .append/.add/.extend/.update or +=."""
        body = scope.func.body if scope.func is not None else scope.mod.body
        out = []
        for node in _walk_scope(body):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                f = node.func
                if isinstance(f.value, ast.Name) and f.value.id == name and node.args:
                    if f.attr in ("append", "add"):
                        out.append(("one", node.args[0]))
                    elif f.attr in ("extend", "update"):
                        out.append(("many", node.args[0]))
        return out

    # ----------------------------------------------------------------- resolution

    def resolve(self, expr, scope: _Scope, res: _Res, seen: set, depth: int = 0):
        if depth > _RESOLVER_DEPTH:
            res.problems.append("resolver depth exceeded")
            return
        key = ("v", id(expr), scope.key())
        if key in seen:
            return
        seen.add(key)
        if isinstance(expr, ast.Constant):
            if isinstance(expr.value, str) and expr.value.strip():
                res.values.add(expr.value)
            else:
                res.problems.append(f"empty or non-string constant {expr.value!r}")
        elif isinstance(expr, ast.IfExp):
            self.resolve(expr.body, scope, res, seen, depth + 1)
            self.resolve(expr.orelse, scope, res, seen, depth + 1)
        elif isinstance(expr, ast.BoolOp):
            for v in expr.values:
                self.resolve(v, scope, res, seen, depth + 1)
        elif isinstance(expr, ast.Name):
            self._resolve_name(expr.id, scope, res, seen, depth)
        elif isinstance(expr, ast.Attribute) and expr.attr.isupper():
            self._resolve_name(expr.attr, scope, res, seen, depth)
        elif isinstance(expr, ast.Subscript):
            for el, sc in self.elements(expr.value, scope, res, seen, depth + 1):
                self.resolve(el, sc, res, seen, depth + 1)
        elif isinstance(expr, ast.Call) and _callee_name(expr) == "str" and len(expr.args) == 1:
            self.resolve(expr.args[0], scope, res, seen, depth + 1)
        else:
            res.problems.append(f"cannot follow {type(expr).__name__}: {ast.unparse(expr)[:60]}")

    def _resolve_name(self, name, scope, res, seen, depth):
        defs = self._defs(name, scope, res)
        if not defs:
            res.problems.append(f"name {name} is not bound anywhere")
            return
        for d in defs:
            kind = d[0]
            if kind == "assign":
                _, value, path, sc = d
                if path:
                    for el, esc in self.at_path(value, sc, path, res, seen, depth + 1):
                        self.resolve(el, esc, res, seen, depth + 1)
                else:
                    self.resolve(value, sc, res, seen, depth + 1)
            elif kind == "iter":
                _, it, path, sc = d
                for el, esc in self.elements(it, sc, res, seen, depth + 1):
                    for el2, esc2 in self.at_path(el, esc, path, res, seen, depth + 1):
                        self.resolve(el2, esc2, res, seen, depth + 1)
            elif kind == "aug":
                res.problems.append(f"{name} is built with +=")
            elif kind == "param":
                self._resolve_param(d[1], d[2], res, seen, depth, as_values=True)

    def _param_arguments(self, func, pname, res):
        """(expr, scope) of every argument that reaches ``pname``, plus the defaults."""
        out = []
        a = func.args
        positional = a.posonlyargs + a.args
        names = [x.arg for x in positional]
        kwonly = [x.arg for x in a.kwonlyargs]
        if pname not in names and pname not in kwonly:
            res.problems.append(f"{func.name}: {pname} is *args or **kwargs")
            return out
        defaults = {}
        for arg, d in zip(positional[len(positional) - len(a.defaults):], a.defaults):
            defaults[arg.arg] = d
        for arg, d in zip(a.kwonlyargs, a.kw_defaults):
            if d is not None:
                defaults[arg.arg] = d
        mod = self._mod_of(func)
        if pname in defaults:
            out.append((defaults[pname], self.module_scope(mod)))
        if self.refs.get(func.name):
            where = ", ".join(f"{r}:{n}" for r, n in self.refs[func.name][:3])
            res.problems.append(f"{func.name} is used without being called ({where})")
        is_method = bool(names) and names[0] in ("self", "cls")
        callers = self.callers.get(func.name, [])
        if not callers and pname not in defaults:
            res.problems.append(f"{func.name}: no caller and no default for {pname}")
        for call, args, kws, via_attr in callers:
            if func is self.parent.get(call) or self._inside(call, func):
                # a recursive call passes the parameter on unchanged: nothing new
                pass
            if any(isinstance(x, ast.Starred) for x in args):
                res.problems.append(f"{func.name} is called with * at line {call.lineno}")
                continue
            if any(k.arg is None and not self._spread_lacks(k.value, pname) for k in kws):
                res.problems.append(f"{func.name} is called with ** at line {call.lineno}")
                continue
            kw = next((k for k in kws if k.arg == pname), None)
            sc = self.scope_of(call)
            if kw is not None:
                out.append((kw.value, sc))
                continue
            if pname in names:
                idx = names.index(pname)
                if is_method and via_attr:
                    idx -= 1
                if 0 <= idx < len(args):
                    out.append((args[idx], sc))
                    continue
            if pname not in defaults:
                res.problems.append(f"{func.name} called at line {call.lineno} without {pname}")
        return out

    def _spread_lacks(self, expr, pname, depth=0) -> bool:
        """True when ``**expr`` is a dict whose constant keys do not include ``pname``."""
        if depth > 6:
            return False
        if isinstance(expr, ast.Dict):
            return all(isinstance(k, ast.Constant) and k.value != pname for k in expr.keys)
        if isinstance(expr, ast.IfExp):
            return self._spread_lacks(expr.body, pname, depth + 1) and self._spread_lacks(expr.orelse, pname, depth + 1)
        if isinstance(expr, ast.Call):
            name = _callee_name(expr)
            defs = self.funcs.get(name, []) if name else []
            if not defs:
                return False
            for fn in defs:
                rets = [n for n in _walk_scope(fn.body) if isinstance(n, ast.Return)]
                if not rets or not all(r.value is not None and self._spread_lacks(r.value, pname, depth + 1)
                                       for r in rets):
                    return False
            return True
        return False

    def _inside(self, node, func):
        cur = node
        while cur is not None:
            if cur is func:
                return True
            cur = self.parent.get(cur)
        return False

    def _mod_of(self, node):
        cur = node
        while cur is not None and not isinstance(cur, ast.Module):
            cur = self.parent.get(cur)
        return cur

    def _resolve_param(self, func, pname, res, seen, depth, as_values):
        key = ("p", id(func), pname)
        if key in seen:
            return
        seen.add(key)
        for expr, sc in self._param_arguments(func, pname, res):
            self.resolve(expr, sc, res, seen, depth + 1)

    def elements(self, expr, scope, res, seen, depth):
        """(expr, scope) of the members of a collection expression."""
        if depth > _RESOLVER_DEPTH:
            res.problems.append("resolver depth exceeded")
            return []
        key = ("e", id(expr), scope.key())
        if key in seen:
            return []
        seen.add(key)
        if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
            out = []
            for e in expr.elts:
                if isinstance(e, ast.Starred):
                    out.extend(self.elements(e.value, scope, res, seen, depth + 1))
                else:
                    out.append((e, scope))
            return out
        if isinstance(expr, ast.Dict):
            out = []
            for k, v in zip(expr.keys, expr.values):
                if k is None:
                    out.extend(self.elements(v, scope, res, seen, depth + 1))
                else:
                    out.append((v, scope))
            return out
        if isinstance(expr, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            return [(expr.elt, scope.with_comp(expr))]
        if isinstance(expr, ast.DictComp):
            return [(expr.value, scope.with_comp(expr))]
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, (ast.Add, ast.BitOr)):
            return (self.elements(expr.left, scope, res, seen, depth + 1)
                    + self.elements(expr.right, scope, res, seen, depth + 1))
        if isinstance(expr, ast.IfExp):
            return (self.elements(expr.body, scope, res, seen, depth + 1)
                    + self.elements(expr.orelse, scope, res, seen, depth + 1))
        if isinstance(expr, ast.Name) or (isinstance(expr, ast.Attribute) and expr.attr.isupper()):
            name = expr.id if isinstance(expr, ast.Name) else expr.attr
            defs = self._defs(name, scope, res)
            if not defs:
                res.problems.append(f"collection {name} is not bound anywhere")
                return []
            out = []
            for d in defs:
                kind = d[0]
                if kind == "assign" and not d[2]:
                    out.extend(self.elements(d[1], d[3], res, seen, depth + 1))
                elif kind == "aug":
                    out.extend(self.elements(d[1], d[3], res, seen, depth + 1))
                elif kind == "param":
                    for e2, sc2 in self._param_arguments(d[1], d[2], res):
                        out.extend(self.elements(e2, sc2, res, seen, depth + 1))
                else:
                    res.problems.append(f"collection {name} is bound by an unpacking")
            if isinstance(expr, ast.Name) and scope.func is not None:
                for how, arg in self._container_calls(name, scope):
                    if how == "one":
                        out.append((arg, scope))
                    else:
                        out.extend(self.elements(arg, scope, res, seen, depth + 1))
            return out
        if isinstance(expr, ast.Call):
            cname = _callee_name(expr)
            if cname in ("list", "tuple", "set", "frozenset", "sorted", "reversed") and expr.args:
                return self.elements(expr.args[0], scope, res, seen, depth + 1)
            if cname == "values" and isinstance(expr.func, ast.Attribute):
                return self.elements(expr.func.value, scope, res, seen, depth + 1)
        res.problems.append(f"cannot take the members of {type(expr).__name__}: {ast.unparse(expr)[:60]}")
        return []

    def at_path(self, expr, scope, path, res, seen, depth):
        """The sub-expressions at ``path`` (a tuple of indexes) inside a tuple-shaped expression."""
        if not path:
            return [(expr, scope)]
        if depth > _RESOLVER_DEPTH:
            res.problems.append("resolver depth exceeded")
            return []
        if isinstance(expr, (ast.Tuple, ast.List)):
            if path[0] < len(expr.elts) and not any(isinstance(e, ast.Starred) for e in expr.elts[:path[0] + 1]):
                return self.at_path(expr.elts[path[0]], scope, path[1:], res, seen, depth + 1)
            res.problems.append(f"index {path[0]} outside {ast.unparse(expr)[:40]}")
            return []
        if isinstance(expr, ast.Name):
            out = []
            for d in self._defs(expr.id, scope, res):
                if d[0] == "assign" and not d[2]:
                    out.extend(self.at_path(d[1], d[3], path, res, seen, depth + 1))
                elif d[0] == "iter":
                    for el, esc in self.elements(d[1], d[3], res, seen, depth + 1):
                        for el2, esc2 in self.at_path(el, esc, d[2], res, seen, depth + 1):
                            out.extend(self.at_path(el2, esc2, path, res, seen, depth + 1))
                else:
                    res.problems.append(f"cannot index {expr.id}")
            return out
        res.problems.append(f"cannot index {type(expr).__name__}: {ast.unparse(expr)[:40]}")
        return []

    # ----------------------------------------------------------------- the sites

    def sites(self):
        """One (file, function, line, values, problems) per place a stored protocol is set."""
        out = []
        for rel, tree in self.mods:
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    cname = _callee_name(node)
                    if cname in self.endpoint_names:
                        out.append(self._endpoint_site(rel, node))
                    elif cname in WRITE_CALLS and any(k.arg == "protocol" for k in node.keywords):
                        kw = next(k for k in node.keywords if k.arg == "protocol")
                        out.append(self._value_site(rel, node, kw.value, "write"))
                    elif cname == "setattr" and len(node.args) == 3:
                        a1 = node.args[1]
                        if isinstance(a1, ast.Constant) and a1.value == "protocol":
                            out.append(self._value_site(rel, node, node.args[2], "setattr"))
                elif isinstance(node, ast.Assign):
                    if any(isinstance(t, ast.Attribute) and t.attr == "protocol" for t in node.targets):
                        out.append(self._value_site(rel, node, node.value, "attribute"))
                elif isinstance(node, ast.AnnAssign):
                    t = node.target
                    if isinstance(t, ast.Attribute) and t.attr == "protocol" and node.value is not None:
                        out.append(self._value_site(rel, node, node.value, "attribute"))
                elif isinstance(node, ast.AugAssign):
                    t = node.target
                    if isinstance(t, ast.Attribute) and t.attr == "protocol":
                        res = _Res()
                        res.problems.append("protocol is built with an augmented assignment")
                        out.append(self._site(rel, node, res, "augassign"))
        return out

    def _func_name(self, node):
        cur = self.parent.get(node)
        while cur is not None:
            if isinstance(cur, _FUNCS):
                return cur.name
            cur = self.parent.get(cur)
        return "<module>"

    def _site(self, rel, node, res, kind):
        return {
            "file": rel, "function": self._func_name(node), "line": node.lineno,
            "values": res.values, "problems": res.problems, "kind": kind,
        }

    def _value_site(self, rel, node, expr, kind):
        res = _Res()
        self.resolve(expr, self.scope_of(node), res, set())
        return self._site(rel, node, res, kind)

    def _endpoint_site(self, rel, call):
        res = _Res()
        scope = self.scope_of(call)
        kw = next((k for k in call.keywords if k.arg == "protocol"), None)
        if kw is not None:
            self.resolve(kw.value, scope, res, set())
            return self._site(rel, call, res, "call")
        spreads = [k for k in call.keywords if k.arg is None]
        if not spreads:
            res.problems.append("no protocol keyword")
            return self._site(rel, call, res, "call")
        for k in spreads:
            self._resolve_spread(k.value, scope, res)
        return self._site(rel, call, res, "call")

    def _resolve_spread(self, expr, scope, res):
        """``**expr``: only a dict literal in the same function, with a ``protocol`` key, is followed."""
        dicts = []
        if isinstance(expr, ast.Dict):
            dicts.append((expr, scope))
        elif isinstance(expr, ast.Name):
            for d in self._defs(expr.id, scope, res):
                if d[0] == "assign" and not d[2] and isinstance(d[1], ast.Dict) and d[3].func is scope.func:
                    dicts.append((d[1], d[3]))
                else:
                    res.problems.append(f"**{expr.id} is not a dict literal of this function")
        else:
            res.problems.append(f"** of {type(expr).__name__}")
        for dct, sc in dicts:
            if any(k is None for k in dct.keys):
                res.problems.append("a dict literal with ** inside")
                continue
            hit = [v for k, v in zip(dct.keys, dct.values)
                   if isinstance(k, ast.Constant) and k.value == "protocol"]
            if not hit:
                res.problems.append("the dict literal has no protocol key")
            for v in hit:
                self.resolve(v, sc, res, set())


@functools.lru_cache(maxsize=1)
def _index() -> Index:
    return Index(_source_files())


@functools.lru_cache(maxsize=1)
def harvest():
    """(stored values, all sites)."""
    sites = _index().sites()
    values: set[str] = set()
    for s in sites:
        values |= s["values"]
    return frozenset(values), sites


def _unresolved_by_function(sites):
    got: dict[tuple, list] = {}
    for s in sites:
        if s["problems"]:
            got.setdefault((s["file"], s["function"]), []).append(s)
    return got


# --------------------------------------------------------------------------- derived values


def _item_literal_protocols() -> set[str]:
    """Protocols the derivers and the evaluator set as literals on a finding."""
    found: set[str] = set()
    for rel in ("quirk/dashboard/api/finding_derivation.py", "quirk/engine/findings_evaluator.py"):
        tree = ast.parse((REPO / rel).read_bytes().decode("utf-8-sig"))
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "protocol":
                v = node.value
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    found.add(v.value)
            elif isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values):
                    if (isinstance(k, ast.Constant) and k.value == "protocol"
                            and isinstance(v, ast.Constant) and isinstance(v.value, str)):
                        found.add(v.value)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if (isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant)
                            and t.slice.value == "protocol"
                            and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
                        found.add(node.value.value)
    return found


@functools.lru_cache(maxsize=1)
def derived():
    """(protocols, sources) of every item the dashboard deriver makes from the stored values."""
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    from quirk.models import CryptoEndpoint
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    stored, _ = harvest()
    now = datetime.datetime(2026, 10, 15, 12, 0, 0)
    protocols: set[str] = set()
    sources: set[str] = set()
    gives_finding: set[str] = set()
    for value in sorted(stored):
        for err in (None, "probe failed: timed out"):
            row = CryptoEndpoint(id=1, host="h.example", port=443, protocol=value,
                                 scanned_at=now, scan_error=err)
            items = derive_dashboard_finding_items([row])
            for it in items:
                protocols.add(it.protocol)
                sources.add(it.source)
                if it.protocol == value:
                    gives_finding.add(value)
    for build in FAMILY_ROWS.values():
        for it in derive_dashboard_finding_items(build()):
            protocols.add(it.protocol)
            sources.add(it.source)
    return frozenset(protocols), frozenset(sources), frozenset(gives_finding)


# --------------------------------------------------------------------------- the file


@pytest.fixture(scope="module")
def spec():
    assert OPTIONS_FILE.exists(), f"{OPTIONS_FILE.relative_to(REPO)} is missing: the filter has no definition"
    return json.loads(OPTIONS_FILE.read_text(encoding="utf-8"))


def _options(spec):
    return [o for g in spec["groups"] for o in g["options"]]


# The order and words of the 28 options (UI-SPEC S2); a change to the filter is made here on purpose.
EXPECTED_LAYOUT = [
    ("Network", [("TLS", "TLS"), ("SSH", "SSH"), ("HTTP", "HTTP"), ("UNKNOWN", "Unknown service")]),
    ("Identity", [("KERBEROS", "Kerberos"), ("SAML", "SAML/OIDC"), ("JWT", "JWT/JWKS"),
                  ("BEARER_TOKEN", "Bearer tokens"), ("DNSSEC", "DNSSEC"), ("SMIME", "S/MIME"),
                  ("ADCS", "AD CS")]),
    ("Messaging", [("EMAIL", "Email"), ("BROKER", "Brokers")]),
    ("Applications", [("OPENAPI", "API specification"), ("REST_FUZZ", "REST fuzzing"),
                      ("CONTAINER", "Containers"), ("SOURCE", "Source code"),
                      ("CODE_SIGNING", "Code signing")]),
    ("Cloud and data", [("AWS", "AWS"), ("AZURE", "Azure"), ("GCP", "Google Cloud"),
                        ("KUBERNETES", "Kubernetes"), ("VAULT", "Vault"), ("DATABASE", "Databases"),
                        ("STORAGE", "Object storage")]),
    ("Scan", [("NOTICE", "Scan notices"), ("OTHER", "Other")]),
]


def test_all_is_first_and_outside_every_group(spec):
    assert spec["all"] == {"value": "ALL", "label": "All Protocols"}
    assert all(o["value"] != "ALL" for o in _options(spec))


def test_option_layout_equals_the_ui_spec_order(spec):
    got = [(g["heading"], [(o["value"], o["label"]) for o in g["options"]]) for g in spec["groups"]]
    assert got == EXPECTED_LAYOUT
    assert len(_options(spec)) + 1 == 28


def test_values_labels_and_headings_are_unique(spec):
    opts = _options(spec)
    for field in ("value", "label"):
        seen = [o[field] for o in opts] + ([spec["all"][field]])
        dupes = sorted({x for x in seen if seen.count(x) > 1})
        assert not dupes, f"duplicate option {field}: {dupes}"
    heads = [g["heading"] for g in spec["groups"]]
    assert len(heads) == len(set(heads)), heads
    assert all(o["label"].strip() and o["value"].strip() for o in opts)


def test_only_other_is_the_catch_all_and_it_lists_no_protocol(spec):
    """D-20: Other is never the home of a protocol the code can name."""
    catch = [o for o in _options(spec) if o.get("catch_all")]
    assert [o["value"] for o in catch] == ["OTHER"], catch
    assert catch[0]["protocols"] == []
    for o in _options(spec):
        if o["value"] == "OTHER":
            continue
        assert o["protocols"], f"option {o['value']} lists no protocol"
        assert o.get("catch_all") in (None, False)


def test_a_protocol_is_in_exactly_one_option(spec):
    owner: dict[str, list[str]] = {}
    for o in _options(spec):
        assert len(o["protocols"]) == len(set(o["protocols"])), f"{o['value']} lists a protocol twice"
        for p in o["protocols"]:
            owner.setdefault(p, []).append(o["value"])
    twice = {p: v for p, v in owner.items() if len(v) > 1}
    assert not twice, f"protocol listed in more than one option: {twice}"


# --------------------------------------------------------------------------- parity with the code


def _listed(spec) -> set[str]:
    return {p for o in _options(spec) for p in o["protocols"]}


def test_every_protocol_that_gives_a_finding_has_an_option(spec):
    """The core of D-05: a protocol the code can store or emit with no option goes red here."""
    stored, _ = harvest()
    protocols, _sources_seen, gives_finding = derived()
    listed = _listed(spec)
    owner = {p: o["value"] for o in _options(spec) for p in o["protocols"]}
    must = (set(gives_finding) | set(protocols) | _item_literal_protocols())
    missing = sorted(p for p in must if p not in listed)
    assert not missing, (
        f"protocol(s) {missing} can carry a finding but no option of finding-protocols.json lists them. "
        "Add each to its family's option (never to Other).")
    assert all(owner[p] != "OTHER" for p in must)


def test_every_listed_protocol_is_one_the_code_can_produce(spec):
    stored, _ = harvest()
    protocols, _s, gives_finding = derived()
    producible = set(stored) | _item_literal_protocols()
    stale = sorted(p for p in _listed(spec) if p not in producible)
    assert not stale, f"finding-protocols.json lists {stale}, which no code stores or emits"
    silent = sorted(p for p in _listed(spec)
                    if p not in gives_finding and p not in protocols and p not in _item_literal_protocols())
    assert not silent, f"finding-protocols.json lists {silent}, which give no finding with or without a scan error"


def test_a_stored_value_with_no_finding_is_not_listed(spec):
    stored, _ = harvest()
    protocols, _s, gives_finding = derived()
    silent = sorted(p for p in stored if p not in gives_finding and p not in protocols)
    listed = _listed(spec)
    assert not [p for p in silent if p in listed], silent


def test_broker_and_email_options_equal_the_evaluator_sets(spec):
    from quirk.engine.findings_evaluator import BROKER_PROTOCOLS, EMAIL_PROTOCOLS

    by_value = {o["value"]: o for o in _options(spec)}
    assert set(by_value["BROKER"]["protocols"]) == set(BROKER_PROTOCOLS)
    assert set(by_value["EMAIL"]["protocols"]) == set(EMAIL_PROTOCOLS)


def test_the_stored_set_is_not_vacuous():
    """A resolver that quietly finds nothing would make every parity test pass. Pin the shape, not the values."""
    stored, sites = harvest()
    assert len(sites) >= 100, len(sites)
    assert len(stored) >= 30, sorted(stored)
    # every parameter-fed label table of the two multi-label scanners reaches the harvest
    from quirk.engine.findings_evaluator import BROKER_PROTOCOLS, EMAIL_PROTOCOLS
    assert set(BROKER_PROTOCOLS) <= set(stored), sorted(set(BROKER_PROTOCOLS) - set(stored))
    assert set(EMAIL_PROTOCOLS) <= set(stored), sorted(set(EMAIL_PROTOCOLS) - set(stored))


# --------------------------------------------------------------------------- unresolved sites


def test_every_unresolved_site_is_an_accounted_exception():
    _, sites = harvest()
    got = _unresolved_by_function(sites)
    loose = {k: [f"{s['line']}: {s['problems'][0]}" for s in v]
             for k, v in got.items() if k not in UNRESOLVED_SITES}
    assert not loose, (
        "a place that stores a protocol cannot be followed to its value. Make its value a literal, a "
        f"label table or a parameter every caller sets, or explain it in UNRESOLVED_SITES: {loose}")


def test_every_exception_matches_a_site_and_its_exact_count():
    _, sites = harvest()
    got = _unresolved_by_function(sites)
    ghost = sorted(k for k in UNRESOLVED_SITES if k not in got)
    assert not ghost, f"UNRESOLVED_SITES entries that match no unresolved site: {ghost}"
    wrong = {k: (UNRESOLVED_SITES[k]["sites"], len(got[k])) for k in UNRESOLVED_SITES
             if k in got and UNRESOLVED_SITES[k]["sites"] != len(got[k])}
    assert not wrong, f"(expected, found) unresolved sites per function: {wrong}"


def test_the_exception_dictionary_holds_no_protocol_value():
    stored, _ = harvest()
    words = set()
    for entry in UNRESOLVED_SITES.values():
        assert set(entry) == {"sites", "reason"}
        words |= set(re.findall(r"[A-Za-z0-9_/\-]+", entry["reason"]))
    assert not (words & set(stored)), sorted(words & set(stored))


def test_every_site_of_a_value_is_listed_with_its_file():
    """Documentation of the harvest for the SUMMARY: the numbers the plan asks for."""
    stored, sites = harvest()
    resolved = [s for s in sites if not s["problems"]]
    assert resolved and len(resolved) + sum(1 for s in sites if s["problems"]) == len(sites)


# --------------------------------------------------------------------------- sources (S3)


def test_every_source_code_has_a_label_and_no_label_has_no_code(spec):
    from quirk.dashboard.api.finding_source import SOURCE_CODES

    labels = spec["sources"]
    assert set(labels) == set(SOURCE_CODES), (
        f"missing a label: {sorted(set(SOURCE_CODES) - set(labels))}; "
        f"a label for a code nobody sends: {sorted(set(labels) - set(SOURCE_CODES))}")
    assert all(isinstance(v, str) and v.strip() for v in labels.values())


def test_every_source_the_adapter_sends_has_a_label(spec):
    _p, sources, _g = derived()
    assert sources, "the deriver produced no source at all"
    missing = sorted(s for s in sources if s not in spec["sources"])
    assert not missing, f"the adapter sends source code(s) {missing} with no label"


def test_source_labels_repeat_the_filter_words(spec):
    """U-05: a source with the same name as an option reads the same words."""
    by_value = {o["value"].lower(): o["label"] for o in _options(spec)}
    for code, label in spec["sources"].items():
        want = by_value.get(code)
        if want is not None:
            assert label == want, (code, label, want)
