"""The guard's files (adapters/project_guard.py GuardFiles): one fingerprint file a guarded file in
.sab/guard/ (the owner, 2026-11-29: "Make it airtight"), so two computers saving two files at the same
instant never lose each other's fingerprint; an older project's single .sab/guard.json converted once and
removed; a rebase's versions pinned until the next release (the owner, 2026-11-29: "Pin until next
release"). Made-up files only."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

import pytest

from swissarmybench.adapters.project_guard import GuardFiles
from swissarmybench.domain import project_guard as rules
from swissarmybench.domain.project_guard import Print


def _print(path: Path) -> Print:
    data = path.read_bytes()
    stat = path.stat()
    return Print(hashlib.sha256(data).hexdigest(), stat.st_size, stat.st_mtime_ns)


def _project(tmp_path: Path) -> Path:
    folder = tmp_path / "Orders"
    (folder / ".sab").mkdir(parents=True)
    (folder / "orders.sql").write_text("select 1\n")
    (folder / "notes.md").write_text("made-up notes\n")
    return folder


def test_two_computers_saving_at_the_same_instant_lose_nothing(tmp_path: Path) -> None:
    folder = _project(tmp_path)
    ana, sam = GuardFiles(lambda: str(folder)), GuardFiles(lambda: str(folder))
    ana.replace(str(folder), ana.walk(str(folder)))
    for round_ in range(40):
        (folder / "orders.sql").write_text(f"select {round_}\n")
        (folder / "notes.md").write_text(f"made-up notes {round_}\n")
        start = threading.Barrier(2)

        def save(guard: GuardFiles, rel: str, start: threading.Barrier = start) -> None:
            start.wait()
            guard.update(str(folder), {rel: _print(folder / rel)}, [])

        threads = [
            threading.Thread(target=save, args=(ana, "orders.sql")),
            threading.Thread(target=save, args=(sam, "notes.md")),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        third = GuardFiles(lambda: str(folder))
        kept = third.read(str(folder))
        assert kept is not None
        assert rules.plan(kept, third.walk(str(folder))).outside == [], round_
    names = sorted(p.name for p in (folder / rules.GUARD_FOLDER).iterdir())
    assert names == sorted(rules.print_name(p) for p in ("orders.sql", "notes.md"))
    one = json.loads((folder / rules.GUARD_FOLDER / rules.print_name("notes.md")).read_text())
    assert set(one) == {"format", "path", "sha", "size", "mtime"} and one["path"] == "notes.md"


def test_an_older_guard_json_is_converted_once(tmp_path: Path) -> None:
    folder = _project(tmp_path)
    old = {"orders.sql": _print(folder / "orders.sql"), "notes.md": Print("0" * 64, 3, 1)}
    (folder / rules.GUARD_FILE).write_text(rules.guard_text(old))
    files = GuardFiles(lambda: str(folder))
    kept = files.read(str(folder))
    assert kept == old
    assert not (folder / rules.GUARD_FILE).exists()
    assert len(list((folder / rules.GUARD_FOLDER).iterdir())) == 2
    # Read again: the same, from the folder alone; the stale notes.md is said as changed outside the app.
    assert GuardFiles(lambda: str(folder)).read(str(folder)) == old
    assert rules.plan(old, files.walk(str(folder))).changed == ("notes.md",)
    # A fingerprint taken away goes with its file; nothing guarded yet is None.
    files.update(str(folder), {}, ["notes.md"])
    assert set(files.read(str(folder)) or {}) == {"orders.sql"}
    assert GuardFiles().read(str(tmp_path / "none")) is None


def test_a_rebase_s_versions_are_pinned_until_unpinned(tmp_path: Path) -> None:
    folder = _project(tmp_path)
    files = GuardFiles(lambda: str(folder))
    with files.pinning(str(folder), "1.4.0", ".sab/backup/2026-11-29"):
        files.keep_version(str(folder), "orders.sql", b"select 'rebased'\n")
    pins = json.loads((folder / rules.PINNED).read_text())
    assert pins["rebase"] == "1.4.0" and pins["backup"] == ".sab/backup/2026-11-29"
    assert list(pins["files"]) == ["orders.sql"]
    text = (folder / rules.PINNED).read_text()
    assert rules.pinned_text(rules.read_pinned(text)) == text  # byte-stable
    for n in range(20):
        files.keep_version(str(folder), "orders.sql", f"select {n}\n".encode())
    kept = [p.read_bytes() for p in sorted((folder / rules.VERSIONS / "orders.sql").iterdir())]
    assert b"select 'rebased'\n" in kept and len(kept) == 11
    assert "/pinned.json" in (folder / rules.GITIGNORE).read_text()
    assert files.unpin(str(folder)) is True and not (folder / rules.PINNED).exists()
    kept = [p.read_bytes() for p in sorted((folder / rules.VERSIONS / "orders.sql").iterdir())]
    assert b"select 'rebased'\n" not in kept and len(kept) == 10
    assert files.unpin(str(folder)) is False


def test_saves_in_the_same_millisecond_each_keep_a_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fast computer saves twice in one millisecond: each version still gets a name of its own, in order
    (the release machine hung here when the second name was looked for forever)."""
    from swissarmybench.adapters import project_guard as adapter

    monkeypatch.setattr(adapter, "_now_name", lambda: "20261129T081500123Z")
    folder = _project(tmp_path)
    files = GuardFiles(lambda: str(folder))
    for n in range(4):
        assert files.keep_version(str(folder), "orders.sql", f"select {n}\n".encode())
    place = folder / rules.VERSIONS / "orders.sql"
    names = sorted(p.name for p in place.iterdir())
    assert names == [
        "20261129T081500123Z",
        "20261129T081500123Z-001",
        "20261129T081500123Z-002",
        "20261129T081500123Z-003",
    ]
    assert [(place / name).read_bytes() for name in names] == [f"select {n}\n".encode() for n in range(4)]
