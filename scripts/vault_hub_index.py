"""Generate the Obsidian hub's phase index and check every vault wikilink.

WHY (Phase 255 D-31, DOCS-08): ``_QUIRK-Hub.md`` linked phase notes from a
hand-kept list, and 140 of 269 phase notes had fallen off it. This script
regenerates one marker-delimited block of the hub from the ``Phases/``
directory at run time, so the index cannot drift from the notes on disk, and
it resolves every ``[[...]]`` / ``![[...]]`` in the QUIRK vault folder so a
dead or ambiguous wikilink is caught by the same command.

It is NOT CI-gated: the vault lives on the operator's machine, not in CI. Run
it at phase close and at milestone boundaries::

    .venv/bin/python -m scripts.vault_hub_index --check
    .venv/bin/python -m scripts.vault_hub_index --write

Options:
    --vault-root PATH   the QUIRK vault folder (default: $QUIRK_VAULT_ROOT,
                        else ~/vaults/Digs/20_Dev-Work/QUIRK). Links resolve
                        across the WHOLE vault, as Obsidian resolves
                        basenames vault-wide. The vault is the nearest folder
                        at or above the root holding ``.obsidian/`` (never
                        above $HOME); with none, the root itself.
    --milestones PATH   .planning/MILESTONES.md (default: this repo's). When
                        absent (CI) the block degrades to numeric grouping.
    --roadmaps-dir PATH archived ``v*-ROADMAP.md`` files used as the grouping
                        fallback for milestones with no phase range
                        (default: ``<milestones dir>/milestones``).

Block: everything between ``<!-- vault_hub_index:begin -->`` and
``<!-- vault_hub_index:end -->``. ``--write`` replaces only that span; when
the markers are absent it appends them under a ``## Phase Index`` heading.
Nothing outside the markers changes, the hub is written atomically, and no
other file is ever written. A missing hub is reported, never created.

Grouping: a phase belongs to the milestone whose ``**Phases completed:**``
range (``(248–254)``, inclusive, decimals between the endpoints included,
and an integer upper endpoint N also takes N.x inserts) contains it; overlapping ranges go to the narrowest one. Milestones with no
range fall back to the ``### Phase N:`` headings of their archived ROADMAP,
first claim in version order. Anything else is "Other phases"; ``999.x``
notes are "Backlog notes".

Exit codes:
    0  --check: block matches and every wikilink resolves to exactly one
       note; --write: the block was written (or already current). Links are
       verified by --check only.
    1  block drift (or missing hub), a DEAD link, or an AMBIGUOUS link
    2  vault root absent, unreadable or unusable (the filesystem root,
       $HOME or above it, or one level below the filesystem root, with no
       ``.obsidian/`` folder at or above it); or malformed hub markers (not
       exactly one begin marker followed by one end marker), a hub that is
       not valid UTF-8, or (--write) a symlinked hub, with nothing written
"""

from __future__ import annotations

import argparse
import os
from os import walk  # os.walk, not Path.walk (3.12+)
import pathlib
import re
import sys

from scripts.sync_vault_guides import (DEFAULT_VAULT_ROOT, VaultPathError,
                                       _atomic_write)

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_MILESTONES = REPO_ROOT / ".planning" / "MILESTONES.md"
HUB_NAME = "_QUIRK-Hub.md"
BEGIN = "<!-- vault_hub_index:begin -->"
END = "<!-- vault_hub_index:end -->"
FIX_CMD = "python -m scripts.vault_hub_index --write"
SKIP_DIRS = {".obsidian", ".trash"}

PHASE_RE = re.compile(r"^Phase-(\d+(?:\.\d+)*)-(.+)\.md$")
MILESTONE_RE = re.compile(r"^## (v[\d.]+) (.+?) \(")
RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)[–-](\d+(?:\.\d+)?)")
ROADMAP_PHASE_RE = re.compile(r"^### Phase (\d+(?:\.\d+)*):", re.M)
ROADMAP_FILE_RE = re.compile(r"^(v[\d.]+?)-ROADMAP\.md$")
WIKILINK_RE = re.compile(r"!?\[\[([^\[\]\n]+?)\]\]")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
INLINE_CODE_RE = re.compile(r"(`+)(?:(?!\1).)+?\1")
PIPE_RE = re.compile(r"\\?\|")

Num = tuple[int, ...]


def _num(text: str) -> Num:
    return tuple(int(p) for p in text.split("."))


def _as_float(n: Num) -> float:
    return float(".".join(str(p) for p in n[:2]))


def _version_key(version: str) -> Num:
    return _num(version.lstrip("v").strip("."))


# --- phase notes and grouping -----------------------------------------------

def phase_notes(vault_root: pathlib.Path) -> list[tuple[Num, str, str]]:
    """(number tuple, number string, stem) for top-level Phases/Phase-*.md."""
    phases_dir = vault_root / "Phases"
    out = []
    if phases_dir.is_dir():
        for p in phases_dir.iterdir():
            m = PHASE_RE.match(p.name)
            if m and p.is_file():
                out.append((_num(m.group(1)), m.group(1), p.stem))
    out.sort()
    return out


def parse_milestones(text: str) -> list[tuple[str, str, Num | None, Num | None]]:
    """(version, title, lo, hi) per ``## vX.Y Title (`` heading, file order."""
    out = []
    current = None
    for line in text.splitlines():
        m = MILESTONE_RE.match(line)
        if m:
            current = [m.group(1), m.group(2).strip(), None, None]
            out.append(current)
            continue
        if current is not None and current[2] is None and \
                line.startswith("**Phases completed:**"):
            r = RANGE_RE.search(line)
            if r:
                current[2], current[3] = _num(r.group(1)), _num(r.group(2))
    return [tuple(x) for x in out]


def _in_range(n: Num, lo: Num, hi: Num) -> bool:
    # A decimal insert between the endpoints belongs to the range (4.1 in
    # 3..5). An integer upper endpoint also takes its own decimal inserts
    # (138.1 in 135..138: MILESTONES.md writes "135–138 + gap-closure phases
    # 138.1, 138.2"); a decimal upper endpoint is exact (186.2 not in
    # 177..186.1). Overlaps are settled by the narrowest range in the caller.
    if len(hi) == 1 and n[0] == hi[0]:
        hi = n
    width = max(len(n), len(lo), len(hi))
    pad = lambda t: t + (0,) * (width - len(t))  # noqa: E731
    return pad(lo) <= pad(n) <= pad(hi)


def milestone_groups(numbers: list[Num], milestones_path: pathlib.Path,
                     roadmaps_dir: pathlib.Path) -> dict[Num, str]:
    """Map phase number -> "vX.Y Title" (unmapped phases are absent)."""
    try:
        text = milestones_path.read_text(encoding="utf-8")
    except OSError:
        return {}
    milestones = parse_milestones(text)
    assigned: dict[Num, str] = {}
    for n in numbers:
        best = None
        for version, title, lo, hi in milestones:
            if lo is None or not _in_range(n, lo, hi):
                continue
            span = _as_float(hi) - _as_float(lo)
            if best is None or span < best[0]:
                best = (span, f"{version} {title}")
        if best:
            assigned[n] = best[1]
    # Fallback: archived ROADMAP headings for range-less milestones.
    rangeless = {v: f"{v} {t}" for v, t, lo, _ in milestones if lo is None}
    if rangeless and roadmaps_dir.is_dir():
        files = []
        for p in roadmaps_dir.iterdir():
            m = ROADMAP_FILE_RE.match(p.name)
            if m and m.group(1) in rangeless and p.is_file():
                files.append((_version_key(m.group(1)), m.group(1), p))
        wanted = set(numbers)
        for _, version, p in sorted(files):
            try:
                body = p.read_text(encoding="utf-8")
            except OSError:
                continue
            for m in ROADMAP_PHASE_RE.finditer(body):
                n = _num(m.group(1))
                if n in wanted and n not in assigned:
                    assigned[n] = rangeless[version]
    return assigned


def render_block(vault_root: pathlib.Path, milestones_path: pathlib.Path,
                 roadmaps_dir: pathlib.Path) -> str:
    notes = phase_notes(vault_root)
    groups = milestone_groups([n for n, _, _ in notes], milestones_path,
                              roadmaps_dir)
    ordered: dict[str, list[str]] = {}
    other, backlog = [], []

    def line(num_s: str, stem: str) -> str:
        slug = stem[len("Phase-") + len(num_s) + 1:]
        return f"- [[{stem}|{num_s}]] {slug.replace('-', ' ')}"

    named = {}
    for n, num_s, stem in notes:
        if n[0] == 999:
            backlog.append(line(num_s, stem))
        elif n in groups:
            named.setdefault(groups[n], []).append((n, line(num_s, stem)))
        else:
            other.append(line(num_s, stem))
    for name, rows in sorted(named.items(), key=lambda kv: kv[1][0][0]):
        ordered[name] = [r for _, r in rows]
    if other:
        ordered["Other phases"] = other
    if backlog:
        ordered["Backlog notes"] = backlog

    out = [BEGIN,
           f"_Generated by `{FIX_CMD}` from Phases/ "
           f"({len(notes)} notes); do not hand-edit this block._", ""]
    for name, rows in ordered.items():
        out += [f"### {name}", "", *rows, ""]
    out.append(END)
    return "\n".join(out)


class MarkerError(Exception):
    """The hub's index markers are malformed (code review WR-04)."""


def block_span(hub_text: str) -> tuple[int, int] | None:
    """(start, end) of the marker block, or None when both markers are absent.

    Code review WR-04: exactly one BEGIN followed by exactly one END is the
    only valid block. A reversed pair, a second block, a lone marker, or a
    marker quoted in prose raises :class:`MarkerError` instead of crashing,
    reading the wrong block, or overwriting hand text.
    """
    n_begin, n_end = hub_text.count(BEGIN), hub_text.count(END)
    if n_begin == 0 and n_end == 0:
        return None
    if n_begin != 1 or n_end != 1:
        raise MarkerError(
            f"malformed index markers: {n_begin} begin and {n_end} end "
            f"marker(s); expected exactly one of each")
    start = hub_text.find(BEGIN)
    end = hub_text.find(END, start + len(BEGIN))
    if end == -1:
        raise MarkerError("malformed index markers: the end marker comes "
                          "before the begin marker")
    return start, end + len(END)


def splice(hub_text: str, block: str) -> str:
    span = block_span(hub_text)
    if span is not None:
        start, end = span
        return hub_text[:start] + block + hub_text[end:]
    sep = "" if hub_text.endswith("\n") else "\n"
    return hub_text + sep + "\n## Phase Index\n\n" + block + "\n"


def current_block(hub_text: str) -> str | None:
    span = block_span(hub_text)
    if span is None:
        return None
    return hub_text[span[0]:span[1]]


# --- wikilink resolution ------------------------------------------------------

def _walk(base: pathlib.Path):
    for dirpath, dirnames, filenames in walk(base):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for f in filenames:
            yield pathlib.Path(dirpath) / f


def build_index(whole_vault: pathlib.Path) -> dict[str, list[pathlib.PurePosixPath]]:
    """Basename (with and, for .md, without extension) -> vault-relative paths."""
    index: dict[str, list[pathlib.PurePosixPath]] = {}
    for p in _walk(whole_vault):
        rel = pathlib.PurePosixPath(p.relative_to(whole_vault).as_posix())
        keys = {rel.name}
        if rel.suffix == ".md":
            keys.add(rel.stem)
        for k in keys:
            index.setdefault(k, []).append(rel)
    return index


def resolve(index, target: str) -> list[pathlib.PurePosixPath]:
    """Every vault file a link target can mean (0 = dead, >1 = ambiguous)."""
    target = target.strip().lstrip("/")
    name = target.rsplit("/", 1)[-1]
    cands = index.get(name, [])
    if "/" not in target:
        return sorted(set(cands))
    hits = set()
    for rel in cands:
        full = rel.as_posix()
        bare = full[:-3] if full.endswith(".md") else full
        for form in (full, bare):
            if form == target or form.endswith("/" + target):
                hits.add(rel)
    return sorted(hits)


def link_targets(text: str):
    """Yield link targets outside fenced and inline code."""
    fence = None
    for line in text.splitlines():
        if fence is None:
            m = FENCE_RE.match(line)
            if m:
                fence = m.group(1)
                continue
        else:
            # Code review IN-06: only a bare fence of the same character and
            # at least the opening length closes it ("```python" or a shorter
            # run inside a longer fence does not).
            closing = line.strip()
            if (len(closing) >= len(fence)
                    and closing == fence[0] * len(closing)):
                fence = None
            continue
        line = INLINE_CODE_RE.sub("", line)
        for lm in WIKILINK_RE.finditer(line):
            target = PIPE_RE.split(lm.group(1), 1)[0]
            target = target.split("#", 1)[0].split("^", 1)[0].strip()
            if target:
                yield target


class VaultRootError(Exception):
    """The vault root cannot be used safely (code review WR-03)."""


def find_whole_vault(vault_root: pathlib.Path) -> pathlib.Path:
    """The Obsidian vault that holds ``vault_root``.

    Code review WR-03: the vault is the nearest ancestor (or ``vault_root``
    itself) holding ``.obsidian/``, never a fixed number of levels up. The
    search never goes above ``$HOME`` and never looks at the filesystem
    root. With no ``.obsidian/`` found, ``vault_root`` itself is used, unless
    it is the filesystem root, ``$HOME`` or above it, or a single directory
    below the filesystem root: those raise :class:`VaultRootError`.
    """
    root = vault_root.resolve()
    home = pathlib.Path.home().resolve()
    above_home = root == home or home.is_relative_to(root)
    if not above_home:
        for candidate in (root, *root.parents):
            if candidate == pathlib.Path(candidate.anchor):
                break
            if (candidate / ".obsidian").is_dir():
                return candidate
            if candidate == home:
                break
    if above_home or len(root.parts) < 3:
        raise VaultRootError(
            f"refusing to index {root} as the vault: no .obsidian/ folder at "
            f"or above it, and it is the filesystem root, $HOME or above "
            f"$HOME, or one level below the filesystem root")
    return root


def check_links(vault_root: pathlib.Path,
                whole: pathlib.Path | None = None) -> tuple[list[str], list[str]]:
    if whole is None:
        whole = find_whole_vault(vault_root)
    index = build_index(whole)
    dead, ambiguous = [], {}
    for p in sorted(_walk(vault_root)):
        if p.suffix != ".md":
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        note = p.relative_to(vault_root).as_posix()
        for target in link_targets(text):
            hits = resolve(index, target)
            if not hits:
                dead.append(f"DEAD {note} -> {target}")
            elif len(hits) > 1:
                ambiguous.setdefault(target, hits)
    amb = [f"AMBIGUOUS {t}: " + ", ".join(h.as_posix() for h in hits)
           for t, hits in sorted(ambiguous.items())]
    return dead, amb


# --- CLI ------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    ap.add_argument("--vault-root", default=None)
    ap.add_argument("--milestones", default=None)
    ap.add_argument("--roadmaps-dir", default=None)
    args = ap.parse_args(argv)

    root_str = (args.vault_root or os.environ.get("QUIRK_VAULT_ROOT")
                or str(DEFAULT_VAULT_ROOT))
    vault_root = pathlib.Path(root_str).expanduser()
    if not vault_root.is_dir() or not os.access(vault_root, os.R_OK):
        print(f"vault root absent or unreadable: {vault_root}",
              file=sys.stderr)
        return 2
    vault_root = vault_root.resolve()
    try:
        whole = find_whole_vault(vault_root)
    except VaultRootError as exc:
        print(f"vault root unusable: {exc}", file=sys.stderr)
        return 2
    if not (whole / ".obsidian").is_dir():
        print(f"note: no .obsidian/ folder at or above {vault_root}; "
              f"resolving links within the vault root only", file=sys.stderr)
    milestones = pathlib.Path(args.milestones or DEFAULT_MILESTONES).expanduser()
    roadmaps = (pathlib.Path(args.roadmaps_dir).expanduser() if args.roadmaps_dir
                else milestones.parent / "milestones")
    if not milestones.is_file():
        print(f"note: {milestones} absent; numeric grouping only",
              file=sys.stderr)

    hub = vault_root / HUB_NAME
    if not hub.resolve().is_relative_to(vault_root) or not hub.is_file():
        print(f"hub note missing or outside the vault root: {hub} "
              f"(never created by this script)", file=sys.stderr)
        return 1
    if args.write and hub.is_symlink():
        print(f"hub note is a symlink; refusing to write through it: {hub}",
              file=sys.stderr)
        return 2
    try:
        hub_text = hub.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        print(f"hub note is not valid UTF-8: {hub} ({exc})", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"hub note unreadable: {hub} ({exc})", file=sys.stderr)
        return 2
    # Code review IN-06 / IN-08: keep a CRLF hub CRLF. Only a uniformly CRLF
    # hub is worked on as LF and converted back on write; a hub with mixed
    # endings is left as is, so no existing line ending changes.
    crlf = "\r\n" in hub_text and \
        hub_text.count("\r\n") == hub_text.count("\n")
    if crlf:
        hub_text = hub_text.replace("\r\n", "\n")
    try:
        block_span(hub_text)
    except MarkerError as exc:
        print(f"{HUB_NAME}: {exc}; fix the markers by hand (nothing written)",
              file=sys.stderr)
        return 2
    block = render_block(vault_root, milestones, roadmaps)

    rc = 0
    if args.write:
        new_text = splice(hub_text, block)
        if new_text != hub_text:
            try:
                _atomic_write(hub, new_text.replace("\n", "\r\n")
                              if crlf else new_text)
            except VaultPathError as exc:
                print(f"refusing to write the hub: {exc}", file=sys.stderr)
                return 2
            print(f"wrote phase index block to {hub}")
        else:
            print("phase index block already current")
        print("run --check to verify wikilinks")
        return 0
    if current_block(hub_text) != block:
        print(f"DRIFT: {HUB_NAME} phase index block differs from Phases/ "
              f"(fix: {FIX_CMD})")
        rc = 1

    dead, amb = check_links(vault_root, whole)
    for msg in dead + amb:
        print(msg)
    if dead or amb:
        rc = 1
    if rc == 0:
        print(f"OK: {len(phase_notes(vault_root))} phase notes indexed, "
              f"no dead or ambiguous wikilink")
    return rc


if __name__ == "__main__":
    sys.exit(main())
