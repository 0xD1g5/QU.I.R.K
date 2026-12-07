"""Phase 255 D-31 (DOCS-08): tests for scripts/vault_hub_index.py.

Every test builds a synthetic Obsidian vault under ``tmp_path`` and a
synthetic MILESTONES.md / milestones/ ROADMAP directory next to it. Nothing
here reads the operator's real vault or the real ``.planning/`` tree (both
are absent in CI), so the whole file runs everywhere.

Vault layout used by the fixture::

    tmp_path/vault/                      <- whole vault (link resolution)
        .obsidian/workspace.md           <- ignored
        .trash/old.md                    <- ignored
        Other/Elsewhere.md
        20_Dev-Work/QUIRK/               <- --vault-root (notes checked)
            _QUIRK-Hub.md
            Phases/Phase-1-A.md ...
"""
from __future__ import annotations

from pathlib import Path

import pytest

from scripts import vault_hub_index as vhi
from scripts.vault_hub_index import BEGIN, END, main

HUB_TEXT = (
    "---\nproject: QU.I.R.K.\ntype: hub\n---\n\n"
    "# QUIRK Hub\n\nHand-written intro with [[Phase-1-A]].\n\n"
    "## Phases\n\n- [[Phase-10-C]] hand list\n"
)

MILESTONES_TEXT = (
    "# Milestones\n\n"
    "## v1.0 First (Shipped: 2026-01-01)\n\n"
    "**Phases completed:** 2 phases (1–2), 3 plans\n\n"
    "## v0.9 Older (Shipped: 2025-01-01)\n\n"
    "**Phases completed:** 3 phases, 9 plans\n"
)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")
    return path


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    whole = tmp_path / "vault"
    root = whole / "20_Dev-Work" / "QUIRK"
    _write(root / "_QUIRK-Hub.md", HUB_TEXT)
    for name in ("Phase-1-A.md", "Phase-2.1-B.md", "Phase-10-C.md",
                 "Phase-999.5-Idea.md"):
        _write(root / "Phases" / name, f"# {name}\n\nSee [[Roadmap]].\n")
    _write(root / "Roadmap.md", "# Roadmap\n")
    _write(whole / "Other" / "Elsewhere.md", "# elsewhere\n")
    _write(whole / ".obsidian" / "workspace.md", "[[Nope-Obsidian]]\n")
    _write(whole / ".trash" / "old.md", "[[Nope-Trash]]\n")
    return root


@pytest.fixture
def planning(tmp_path: Path) -> Path:
    """A synthetic .planning/MILESTONES.md (no milestones/ dir yet)."""
    return _write(tmp_path / "planning" / "MILESTONES.md", MILESTONES_TEXT)


def _run(vault: Path, milestones: Path, *mode: str) -> int:
    return main([*mode, "--vault-root", str(vault),
                 "--milestones", str(milestones)])


def _block(text: str) -> str:
    start = text.index(BEGIN)
    end = text.index(END) + len(END)
    return text[start:end]


def _snapshot(whole: Path) -> dict[str, bytes]:
    return {str(p.relative_to(whole)): p.read_bytes()
            for p in sorted(whole.rglob("*")) if p.is_file()}


# --- block generation -------------------------------------------------------

def test_write_inserts_block_under_phase_index_and_keeps_hand_text(
        vault, planning):
    assert _run(vault, planning, "--write") == 0
    text = (vault / "_QUIRK-Hub.md").read_text(encoding="utf-8")
    assert text.startswith(HUB_TEXT), "hand-written text must be untouched"
    tail = text[len(HUB_TEXT):]
    assert "## Phase Index" in tail
    assert tail.index("## Phase Index") < tail.index(BEGIN)
    block = _block(text)
    order = [block.index(f"[[{n}|") for n in
             ("Phase-1-A", "Phase-2.1-B", "Phase-10-C", "Phase-999.5-Idea")]
    assert order == sorted(order), "numeric sort 1, 2.1, 10, 999.5"
    groups = [block.index(g) for g in
              ("v1.0 First", "Other phases", "Backlog notes")]
    assert groups == sorted(groups)
    assert "- [[Phase-1-A|1]] A" in block
    assert "- [[Phase-2.1-B|2.1]] B" in block
    other = block[block.index("Other phases"):block.index("Backlog notes")]
    assert "Phase-10-C" in other
    backlog = block[block.index("Backlog notes"):]
    assert "Phase-999.5-Idea" in backlog
    first = block[block.index("v1.0 First"):block.index("Other phases")]
    # 2.1 is an insert after the integer upper endpoint 2: it is in range.
    assert "Phase-1-A" in first and "Phase-2.1-B" in first


def test_slug_hyphens_become_spaces(vault, planning):
    _write(vault / "Phases" / "Phase-3-Multi-Word-Slug.md", "x\n")
    assert _run(vault, planning, "--write") == 0
    text = (vault / "_QUIRK-Hub.md").read_text(encoding="utf-8")
    assert "- [[Phase-3-Multi-Word-Slug|3]] Multi Word Slug" in text


def test_write_is_idempotent_and_check_passes(vault, planning, capsys):
    assert _run(vault, planning, "--write") == 0
    first = (vault / "_QUIRK-Hub.md").read_bytes()
    assert _run(vault, planning, "--write") == 0
    assert (vault / "_QUIRK-Hub.md").read_bytes() == first
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 0, capsys.readouterr()


def test_write_replaces_only_between_existing_markers(vault, planning):
    hub = vault / "_QUIRK-Hub.md"
    _write(hub, HUB_TEXT + f"\n{BEGIN}\nstale\n{END}\n\n## After\n\ntail\n")
    assert _run(vault, planning, "--write") == 0
    text = hub.read_text(encoding="utf-8")
    assert text.startswith(HUB_TEXT + "\n" + BEGIN)
    assert text.endswith(f"{END}\n\n## After\n\ntail\n")
    assert "stale" not in text
    assert text.count(BEGIN) == 1 and "## Phase Index" not in text


def test_check_reports_drift_inside_block(vault, planning, capsys):
    assert _run(vault, planning, "--write") == 0
    hub = vault / "_QUIRK-Hub.md"
    text = hub.read_text(encoding="utf-8")
    _write(hub, text.replace("- [[Phase-10-C|10]] C", "- [[Phase-10-C|10]] Z"))
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 1
    out = capsys.readouterr()
    assert "DRIFT" in (out.out + out.err)


def test_check_reports_missing_block(vault, planning, capsys):
    assert _run(vault, planning, "--check") == 1
    out = capsys.readouterr()
    assert "DRIFT" in (out.out + out.err)


def test_new_phase_note_is_drift_until_written(vault, planning, capsys):
    assert _run(vault, planning, "--write") == 0
    _write(vault / "Phases" / "Phase-11-New.md", "x\n")
    assert _run(vault, planning, "--check") == 1
    assert _run(vault, planning, "--write") == 0
    assert "[[Phase-11-New|11]]" in (vault / "_QUIRK-Hub.md").read_text(
        encoding="utf-8")


def test_non_phase_files_and_subfolders_are_not_listed(vault, planning):
    _write(vault / "Phases" / "hardware-matrix-x.md", "x\n")
    _write(vault / "Phases" / "Sub" / "Phase-50-Nested.md", "x\n")
    assert _run(vault, planning, "--write") == 0
    block = _block((vault / "_QUIRK-Hub.md").read_text(encoding="utf-8"))
    assert "hardware-matrix-x" not in block
    assert "Phase-50-Nested" not in block


# --- milestone grouping -----------------------------------------------------

def test_range_includes_decimal_phases(tmp_path, vault):
    ms = _write(tmp_path / "p" / "MILESTONES.md",
                "## v2.0 Mid (Shipped: x)\n\n"
                "**Phases completed:** 3 phases (3–5), 4 plans\n")
    _write(vault / "Phases" / "Phase-4.1-Insert.md", "x\n")
    _write(vault / "Phases" / "Phase-3-Low.md", "x\n")
    _write(vault / "Phases" / "Phase-5-High.md", "x\n")
    assert _run(vault, ms, "--write") == 0
    block = _block((vault / "_QUIRK-Hub.md").read_text(encoding="utf-8"))
    mid = block[block.index("v2.0 Mid"):block.index("Other phases")]
    for n in ("Phase-3-Low", "Phase-4.1-Insert", "Phase-5-High"):
        assert n in mid


def test_ascii_hyphen_range_is_parsed(tmp_path, vault):
    ms = _write(tmp_path / "p" / "MILESTONES.md",
                "## v3.0 Hy (Shipped: x)\n\n"
                "**Phases completed:** 2 phases (1-2), 4 plans\n")
    assert _run(vault, ms, "--write") == 0
    block = _block((vault / "_QUIRK-Hub.md").read_text(encoding="utf-8"))
    assert "Phase-1-A" in block[block.index("v3.0 Hy"):
                                block.index("Other phases")]


def test_roadmap_fallback_claims_phase(tmp_path, vault, planning):
    # v0.9 has no range in MILESTONES.md; its archived ROADMAP names phase 10.
    _write(planning.parent / "milestones" / "v0.9-ROADMAP.md",
           "# Roadmap\n\n### Phase 10: Something\n\n### Phase 1: Dup\n")
    assert _run(vault, planning, "--write") == 0
    block = _block((vault / "_QUIRK-Hub.md").read_text(encoding="utf-8"))
    older = block[block.index("v0.9 Older"):block.index("Backlog notes")]
    assert "Phase-10-C" in older
    # Phase 1 is already claimed by the v1.0 range: ranges win.
    assert "Phase-1-A" not in older


def test_roadmap_fallback_first_claim_in_version_order(tmp_path, vault):
    ms = _write(tmp_path / "p" / "MILESTONES.md",
                "## v1.10 Later (Shipped: x)\n\n**Phases completed:** 1\n\n"
                "## v1.9 Earlier (Shipped: x)\n\n**Phases completed:** 1\n")
    _write(ms.parent / "milestones" / "v1.10-ROADMAP.md", "### Phase 10: X\n")
    _write(ms.parent / "milestones" / "v1.9-ROADMAP.md", "### Phase 10: X\n")
    assert _run(vault, ms, "--write") == 0
    block = _block((vault / "_QUIRK-Hub.md").read_text(encoding="utf-8"))
    earlier = block[block.index("v1.9 Earlier"):]
    assert "Phase-10-C" in earlier.split("Other phases")[0]
    assert "v1.10 Later" not in block, "empty groups are not emitted"


def test_missing_milestones_degrades_to_numeric(tmp_path, vault, capsys):
    missing = tmp_path / "nope" / "MILESTONES.md"
    assert _run(vault, missing, "--write") == 0
    block = _block((vault / "_QUIRK-Hub.md").read_text(encoding="utf-8"))
    assert "Other phases" in block and "Backlog notes" in block
    assert "### v" not in block
    capsys.readouterr()
    assert _run(vault, missing, "--check") == 0, capsys.readouterr()


# --- wikilink check ---------------------------------------------------------

def _written(vault: Path, planning: Path) -> None:
    assert _run(vault, planning, "--write") == 0


def test_dead_link_is_reported(vault, planning, capsys):
    _written(vault, planning)
    _write(vault / "Notes" / "N.md", "see [[Missing-Note]]\n")
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 1
    out = capsys.readouterr().out
    assert "DEAD" in out and "Missing-Note" in out


def test_embed_dead_link_is_reported(vault, planning, capsys):
    _written(vault, planning)
    _write(vault / "Notes" / "N.md", "![[missing.png]]\n")
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 1
    assert "DEAD" in capsys.readouterr().out


def test_ambiguous_link_is_reported_and_path_qualified_resolves(
        tmp_path, vault, planning, capsys):
    whole = tmp_path / "vault"
    _write(vault / "Folder" / "Dup.md", "a\n")
    _write(whole / "Elsewhere" / "Dup.md", "b\n")
    _write(vault / "Notes" / "N.md", "[[Folder/Dup]] and [[Dup]]\n")
    _written(vault, planning)
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 1
    out = capsys.readouterr().out
    assert "AMBIGUOUS Dup" in out
    assert "DEAD" not in out, "path-qualified [[Folder/Dup]] resolves"
    _write(vault / "Notes" / "N.md", "[[Folder/Dup]] only\n")
    assert _run(vault, planning, "--check") == 0


def test_alias_heading_and_table_escaped_pipe_resolve(vault, planning, capsys):
    _written(vault, planning)
    _write(vault / "Notes" / "N.md",
           "| a | [[Phase-1-A\\|1]] |\n|---|---|\n"
           "[[Phase-1-A#Heading|x]] [[Phase-1-A#Heading]] "
           "[[Phase-1-A|alias]] ![[Phase-1-A]] [[#Local heading]]\n"
           "[[Other/Elsewhere]] [[Elsewhere.md]]\n")
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 0, capsys.readouterr()


def test_fenced_and_inline_code_are_ignored(vault, planning, capsys):
    _written(vault, planning)
    _write(vault / "Notes" / "N.md",
           "```\n[[Missing-In-Backticks]]\n```\n"
           "~~~md\n[[Missing-In-Tildes]]\n~~~\n"
           "inline `[[Missing-Inline]]` code\n")
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 0, capsys.readouterr()


def test_obsidian_and_trash_dirs_are_ignored_for_resolution(
        tmp_path, vault, planning, capsys):
    whole = tmp_path / "vault"
    # A file only present under .trash must not satisfy a link.
    _write(whole / ".trash" / "Gone.md", "x\n")
    _write(vault / "Notes" / "N.md", "[[Gone]]\n")
    _written(vault, planning)
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 1
    assert "DEAD" in capsys.readouterr().out


def test_links_outside_vault_root_are_not_checked(
        tmp_path, vault, planning, capsys):
    # A dead link in a note outside 20_Dev-Work/QUIRK is not this tool's job.
    _write(tmp_path / "vault" / "Other" / "Bad.md", "[[Totally-Missing]]\n")
    _written(vault, planning)
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 0, capsys.readouterr()


# --- safety -----------------------------------------------------------------

def test_write_touches_only_the_hub(tmp_path, vault, planning):
    whole = tmp_path / "vault"
    before = _snapshot(tmp_path)
    assert _run(vault, planning, "--write") == 0
    after = _snapshot(tmp_path)
    changed = {k for k in before.keys() | after.keys()
               if before.get(k) != after.get(k)}
    hub_key = str((vault / "_QUIRK-Hub.md").relative_to(tmp_path))
    assert changed == {hub_key}
    assert whole.is_dir()


def test_missing_vault_root_exits_2(tmp_path, planning):
    assert main(["--check", "--vault-root", str(tmp_path / "absent"),
                 "--milestones", str(planning)]) == 2


def test_missing_hub_is_never_created(vault, planning, capsys):
    (vault / "_QUIRK-Hub.md").unlink()
    assert _run(vault, planning, "--write") == 1
    assert not (vault / "_QUIRK-Hub.md").exists()


def test_env_override_selects_vault_root(vault, planning, monkeypatch):
    monkeypatch.setenv("QUIRK_VAULT_ROOT", str(vault))
    assert main(["--write", "--milestones", str(planning)]) == 0
    assert BEGIN in (vault / "_QUIRK-Hub.md").read_text(encoding="utf-8")


def test_mode_is_required():
    with pytest.raises(SystemExit):
        main([])


def test_resolver_unit_contract(tmp_path):
    whole = tmp_path / "v"
    _write(whole / "A" / "X.md", "x")
    _write(whole / "B" / "X.md", "x")
    _write(whole / "C" / "Y.md", "x")
    index = vhi.build_index(whole)
    assert len(vhi.resolve(index, "X")) == 2
    assert [p.as_posix() for p in vhi.resolve(index, "A/X")] == ["A/X.md"]
    assert [p.as_posix() for p in vhi.resolve(index, "Y")] == ["C/Y.md"]
    assert vhi.resolve(index, "Z") == []


def test_decimal_insert_after_integer_upper_endpoint_is_in_range(tmp_path, vault):
    # Live run 2026-12-06: v5.9 reads "(135–138 + gap-closure phases 138.1,
    # 138.2)" but 138.1/138.2 fell into "Other phases". A decimal insert
    # after an integer upper endpoint belongs to that milestone; a decimal
    # upper endpoint (186.1) stays exact, and overlaps go to the narrowest.
    ms = _write(tmp_path / "p" / "MILESTONES.md",
                "## v2.1 Tail (Shipped: x)\n\n"
                "**Phases completed:** 2 phases (5.1–5.2), 1 plan\n\n"
                "## v2.0 Mid (Shipped: x)\n\n"
                "**Phases completed:** 3 phases (3–5), 4 plans\n\n"
                "## v1.9 Exact (Shipped: x)\n\n"
                "**Phases completed:** 2 phases (6–7.1), 4 plans\n")
    for name in ("Phase-5-High.md", "Phase-5.1-Ins.md", "Phase-5.3-Late.md",
                 "Phase-7.1-End.md", "Phase-7.2-After.md"):
        _write(vault / "Phases" / name, "x\n")
    assert _run(vault, ms, "--write") == 0
    block = _block((vault / "_QUIRK-Hub.md").read_text(encoding="utf-8"))
    # Groups sort by their first phase: Mid (5), Tail (5.1), Exact (7.1).
    mid = block[block.index("v2.0 Mid"):block.index("v2.1 Tail")]
    tail = block[block.index("v2.1 Tail"):block.index("v1.9 Exact")]
    exact = block[block.index("v1.9 Exact"):block.index("Other phases")]
    other = block[block.index("Other phases"):]
    assert "Phase-5-High" in mid and "Phase-5.3-Late" in mid
    assert "Phase-5.1-Ins" in tail, "narrowest range wins"
    assert "Phase-7.1-End" in exact
    assert "Phase-7.2-After" in other, "decimal upper endpoint is exact"


# --- code review WR-03: whole-vault lookup ---------------------------------

def test_whole_vault_is_the_obsidian_ancestor(tmp_path, vault):
    assert vhi.find_whole_vault(vault) == tmp_path / "vault"


def test_root_at_the_vault_itself_never_indexes_above_it(
        tmp_path, planning, capsys):
    # --vault-root pointed at the vault (the folder holding .obsidian/): the
    # old code indexed two levels above it, so a same-named file outside the
    # vault made a link AMBIGUOUS.
    whole = tmp_path / "flat-vault"
    (whole / ".obsidian").mkdir(parents=True)
    hub = _write(whole / "_QUIRK-Hub.md", HUB_TEXT)
    _write(whole / "Phases" / "Phase-1-A.md", "x\n")
    _write(whole / "Phases" / "Phase-10-C.md", "x\n")
    _write(tmp_path.parent / f"{tmp_path.name}-stray" / "Phase-1-A.md", "x\n")
    assert main(["--write", "--vault-root", str(whole),
                 "--milestones", str(planning)]) == 0
    assert hub.is_file()
    capsys.readouterr()
    rc = main(["--check", "--vault-root", str(whole),
               "--milestones", str(planning)])
    out = capsys.readouterr().out
    assert "AMBIGUOUS" not in out
    assert rc == 0, out


def test_no_obsidian_ancestor_falls_back_to_root_with_note(
        tmp_path, planning, capsys):
    root = tmp_path / "plain" / "notes" / "QUIRK"
    _write(root / "_QUIRK-Hub.md", HUB_TEXT)
    _write(root / "Phases" / "Phase-1-A.md", "x\n")
    _write(root / "Phases" / "Phase-10-C.md", "x\n")
    assert vhi.find_whole_vault(root) == root.resolve()
    assert main(["--write", "--vault-root", str(root),
                 "--milestones", str(planning)]) == 0
    capsys.readouterr()
    assert main(["--check", "--vault-root", str(root),
                 "--milestones", str(planning)]) == 0
    assert ".obsidian" in capsys.readouterr().err


@pytest.mark.parametrize("shallow", ["/QUIRK", "/"])
def test_shallow_root_without_obsidian_is_refused(shallow):
    with pytest.raises(vhi.VaultRootError):
        vhi.find_whole_vault(Path(shallow))


def test_filesystem_root_exits_2_without_walking(planning, capsys):
    assert main(["--check", "--vault-root", "/",
                 "--milestones", str(planning)]) == 2
    assert "vault" in capsys.readouterr().err


def test_lookup_never_goes_above_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    root = home / "notes" / "QUIRK"
    root.mkdir(parents=True)
    # An .obsidian/ above $HOME must not be adopted as the vault.
    (tmp_path / ".obsidian").mkdir()
    monkeypatch.setattr(vhi.pathlib.Path, "home",
                        classmethod(lambda cls: home))
    assert vhi.find_whole_vault(root) == root.resolve()
    with pytest.raises(vhi.VaultRootError):
        vhi.find_whole_vault(home)
    with pytest.raises(vhi.VaultRootError):
        vhi.find_whole_vault(tmp_path)


# --- code review WR-04: malformed markers ----------------------------------

@pytest.mark.parametrize("body", [
    f"{END}\nold\n{BEGIN}\n",                                  # reversed
    f"{BEGIN}\na\n{END}\n\n{BEGIN}\nstale\n{END}\n",           # duplicated
    f"{BEGIN}\nno end\n",                                      # BEGIN only
    f"{END}\nno begin\n",                                      # END only
    f"quoted `{BEGIN}` in prose\n\n{BEGIN}\nx\n{END}\n",       # extra BEGIN
], ids=["reversed", "duplicated", "begin-only", "end-only", "quoted-begin"])
@pytest.mark.parametrize("mode", ["--check", "--write"])
def test_malformed_markers_exit_2_without_writing(
        vault, planning, capsys, body, mode):
    hub = _write(vault / "_QUIRK-Hub.md", HUB_TEXT + "\n" + body)
    before = hub.read_bytes()
    capsys.readouterr()
    assert _run(vault, planning, mode) == 2
    assert "malformed" in capsys.readouterr().err
    assert hub.read_bytes() == before


# --- code review IN-06: fences, symlinked / non-UTF-8 / CRLF hubs -----------

@pytest.mark.parametrize("note", [
    "```\n```python\n[[Missing-Info-String]]\n```\n",
    "````\n```\n[[Missing-Short-Close]]\n````\n",
    "~~~\n```\n[[Missing-Other-Char]]\n~~~\n",
], ids=["info-string-not-a-close", "shorter-close", "other-fence-char"])
def test_fence_closes_only_on_a_bare_fence_of_at_least_opening_length(
        vault, planning, capsys, note):
    _written(vault, planning)
    _write(vault / "Notes" / "N.md", note)
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 0, capsys.readouterr()


def test_link_after_a_long_fence_closes_is_checked(vault, planning, capsys):
    _written(vault, planning)
    _write(vault / "Notes" / "N.md",
           "````\n[[Ignored]]\n`````\n[[Missing-After-Fence]]\n")
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 1
    out = capsys.readouterr().out
    assert "Missing-After-Fence" in out and "Ignored" not in out


def test_symlinked_hub_write_exits_2_cleanly(vault, planning, capsys):
    hub = vault / "_QUIRK-Hub.md"
    real = _write(vault / "Real-Hub.md", HUB_TEXT)
    hub.unlink()
    hub.symlink_to(real)
    capsys.readouterr()
    assert _run(vault, planning, "--write") == 2
    assert "symlink" in capsys.readouterr().err
    assert hub.is_symlink()
    assert real.read_text(encoding="utf-8") == HUB_TEXT


@pytest.mark.parametrize("mode", ["--check", "--write"])
def test_non_utf8_hub_exits_2_cleanly(vault, planning, capsys, mode):
    hub = vault / "_QUIRK-Hub.md"
    hub.write_bytes(b"# Hub\n\xff\xfe not utf-8\n")
    capsys.readouterr()
    assert _run(vault, planning, mode) == 2
    assert "UTF-8" in capsys.readouterr().err
    assert hub.read_bytes() == b"# Hub\n\xff\xfe not utf-8\n"


def test_crlf_hub_keeps_crlf_line_endings(vault, planning, capsys):
    hub = vault / "_QUIRK-Hub.md"
    hub.write_bytes(HUB_TEXT.replace("\n", "\r\n").encode("utf-8"))
    assert _run(vault, planning, "--write") == 0
    raw = hub.read_bytes()
    assert BEGIN.encode() in raw
    assert b"\n" not in raw.replace(b"\r\n", b"")
    assert raw.startswith(HUB_TEXT.replace("\n", "\r\n").encode("utf-8"))
    first = raw
    assert _run(vault, planning, "--write") == 0
    assert hub.read_bytes() == first
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 0, capsys.readouterr()


def test_mixed_line_endings_hub_is_not_rewritten_as_crlf(vault, planning, capsys):
    """Code review IN-08: only a uniformly CRLF hub is written back as CRLF;
    a mixed hub keeps every existing line ending as it was."""
    hub = vault / "_QUIRK-Hub.md"
    lines = HUB_TEXT.splitlines(keepends=True)
    mixed = "".join(ln.replace("\n", "\r\n") if i % 2 else ln
                    for i, ln in enumerate(lines))
    assert "\r\n" in mixed and mixed.count("\r\n") < mixed.count("\n")
    hub.write_bytes(mixed.encode("utf-8"))
    assert _run(vault, planning, "--write") == 0
    raw = hub.read_bytes()
    assert raw.startswith(mixed.encode("utf-8")), "existing endings changed"
    block = raw[raw.index(BEGIN.encode()):]
    assert b"\r\n" not in block
    first = raw
    assert _run(vault, planning, "--write") == 0
    assert hub.read_bytes() == first
    capsys.readouterr()
    assert _run(vault, planning, "--check") == 0, capsys.readouterr()
