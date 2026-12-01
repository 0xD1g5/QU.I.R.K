"""QU.I.R.K. -- Quantum Infrastructure Readiness Kit

Version resolution (D-84-R1 / v4.10 D-02):
``pyproject.toml [project.version]`` is the canonical source of truth. The
``__version__`` attribute below derives from installed package metadata via
``importlib.metadata.version`` so there is no second literal to keep in sync.

For unpackaged dev runs (fresh checkout, never ``pip install -e .``-d), the
``PackageNotFoundError`` fallback parses ``pyproject.toml`` directly via
``tomllib`` so importing the package never fails on a bare clone.
"""
from importlib.metadata import PackageNotFoundError, version as _pkg_version

_DIST_NAME = "quirk-scanner"


def _version_from_text(text):
    """Return ``[project].version`` from pyproject text without tomllib.

    A strict regex on the ``[project]`` table (Phase 235.1 D-04); a trailing
    ``# comment`` after the quoted value is allowed (Phase 244 IN-09).
    """
    import re

    m = re.search(r"^\[project\]\s*$", text, re.M)
    if not m:
        raise KeyError("project")
    body = text[m.end():]
    nxt = re.search(r"^\[", body, re.M)
    table = body[: nxt.start()] if nxt else body
    v = re.search(r'^version\s*=\s*"([^"]+)"\s*(?:#.*)?$', table, re.M)
    if not v:
        raise KeyError("version")
    return v.group(1)


def _read_pyproject_version():
    """Unpackaged dev run: parse pyproject.toml at the repo root.

    ``tomllib`` only exists from 3.11 and a bare 3.10 clone may lack the
    ``tomli`` backport, so fall back to ``_version_from_text`` rather than
    failing the import. Every helper stays local to this function so the
    fallback leaves the same package namespace as packaged mode (IN-09).
    """
    from pathlib import Path

    try:
        import tomllib
    except ModuleNotFoundError:
        try:
            import tomli as tomllib  # type: ignore[no-redef]
        except ModuleNotFoundError:
            tomllib = None  # type: ignore[assignment]

    errors = (OSError, KeyError, ValueError)
    if tomllib is not None:
        errors = (OSError, KeyError, tomllib.TOMLDecodeError)

    path = Path(__file__).resolve().parent.parent / "pyproject.toml"
    try:
        text = path.read_text(encoding="utf-8")
        if tomllib is not None:
            return tomllib.loads(text)["project"]["version"]
        return _version_from_text(text)
    except errors:
        # Last-resort sentinel — keeps imports safe even in pathological envs.
        return "0.0.0+unknown"


try:
    __version__ = _pkg_version(_DIST_NAME)
except PackageNotFoundError:
    __version__ = _read_pyproject_version()
