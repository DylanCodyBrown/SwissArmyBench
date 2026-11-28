"""Find team folders (adapters/team_scan.py over domain/team_scan.py): each system's places with made-up
folders under a stand-in home (SWISSARMYBENCH_FIND_HOME's seam), the marker and an older team library found,
the depth, links never followed into a loop, the time cap and Cancel, known folders that do not answer, and
the paths a marker says teammates joined at. Nothing of the real computer is looked at."""

from __future__ import annotations

import threading
from collections.abc import Iterable
from pathlib import Path

from swissarmybench.adapters.team_scan import SYNC_ENGINES, TeamFinder
from swissarmybench.domain import team_folder as folder_rules
from swissarmybench.domain import team_scan as rules


def _team(folder: Path, name: str, used_at: tuple[str, ...] = (), projects: int = 1) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder_rules.Marker(name, "2026-11-28T00:00:00Z", "Sam", used_at)
    (folder / folder_rules.MARKER).write_text(folder_rules.marker_text(marker))
    for i in range(projects):
        (folder / "projects" / f"Made-up {i}").mkdir(parents=True)
    return folder


def _names(found: Iterable[rules.Found]) -> list[str]:
    return [f.name for f in found]


class Registry:
    def __init__(self, mounts: dict[str, str]) -> None:
        self._mounts = mounts

    def subkeys(self, hive: str, path: str, view: int) -> list[str]:
        return list(self._mounts) if path == SYNC_ENGINES else []

    def values(self, hive: str, path: str, view: int, names: Iterable[str] | None) -> dict[str, str]:
        key = path.rsplit("\\", 1)[-1]
        return {"MountPoint": self._mounts[key]} if key in self._mounts else {}


def _finder(home: Path, system: str, **kwargs: object) -> TeamFinder:
    return TeamFinder(home=home, system=system, reach=lambda p: Path(p).is_dir(), **kwargs)  # type: ignore[arg-type]


def test_windows_places(tmp_path: Path) -> None:
    home = tmp_path / "home"
    _team(home / "Drives" / "T" / "Finance" / "Team", "Finance", projects=2)  # a mapped drive, 2 deep
    shortcuts = home / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Network Shortcuts"
    (shortcuts / "Ops (fileserver)").mkdir(parents=True)
    _team(home / "Network" / "fileserver" / "Ops", "Ops")
    _team(home / "OneDrive - Made-up Co" / "Shared" / "Team", "Synced")
    _team(home / "SharePoint" / "Library", "Library")
    environ = {"OneDriveCommercial": str(home / "OneDrive - Made-up Co")}
    finder = _finder(
        home, "windows", environ=environ, registry=Registry({"Business1": str(home / "SharePoint")})
    )
    whys = {r.why for r in finder.roots()}
    assert {"drive", "network-shortcut", "onedrive"} <= whys
    found = finder.scan().found
    assert sorted(_names(found)) == ["Finance", "Library", "Ops", "Synced"]
    assert next(f for f in found if f.name == "Finance").projects == 2


def test_mac_and_linux_places(tmp_path: Path) -> None:
    mac = tmp_path / "mac"
    _team(mac / "Volumes" / "Team", "Volume team")
    _team(mac / "Library" / "CloudStorage" / "OneDrive-MadeUp" / "Team", "Cloud team")
    assert sorted(_names(_finder(mac, "mac").scan().found)) == ["Cloud team", "Volume team"]
    linux = tmp_path / "linux"
    (linux / "proc").mkdir(parents=True)
    (linux / "proc" / "mounts").write_text(
        "//files/share /srv/share cifs rw 0 0\nfiler:/export /net/nfs nfs4 rw 0 0\n/dev/sda1 / ext4 rw 0 0\n"
    )
    _team(linux / "srv" / "share" / "Team", "Cifs team")
    _team(linux / "net" / "nfs" / "a" / "Team", "Nfs team")
    _team(linux / "media" / "sam" / "usb" / "Team", "Media team")
    _team(linux / "mnt" / "deep" / "a" / "b" / "c" / "Team", "Too deep")
    older = linux / "mnt" / "old-repo"
    for name in ("projects", "connections"):
        (older / name).mkdir(parents=True)
    (older / "README.md").write_text("# made up\n")
    found = _finder(linux, "linux").scan().found
    assert sorted(_names(found)) == ["Cifs team", "Media team", "Nfs team", "old-repo"]
    assert next(f for f in found if f.name == "old-repo").kind == "library"


def test_known_recent_teammates_links_time_and_cancel(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / "mnt").mkdir(parents=True)
    elsewhere = _team(
        tmp_path / "elsewhere" / "Team", "Recent team", used_at=(str(tmp_path / "other" / "Team"),)
    )
    _team(tmp_path / "other" / "Team", "Teammate path")
    (home / "mnt" / "loop").symlink_to(home / "mnt")  # a link back up: never followed
    dialogs = tmp_path / "dialogs.json"
    dialogs.write_text('{"folders": {"projects": ["%s"]}}' % (elsewhere / "projects" / "Made-up 0"))
    finder = _finder(
        home,
        "linux",
        dialogs=dialogs,
        projects=lambda: [str(elsewhere / "projects" / "Made-up 0")],
        known=lambda: [{"name": "Gone team", "path": str(tmp_path / "gone")}],
    )
    found = finder.scan().found
    assert _names(found) == ["Recent team", "Teammate path", "Gone team"]
    assert [f.reachable for f in found] == [True, True, False]
    assert found[1].why == "teammate" and found[0].to_json()["why"] == "a folder you used"
    cancel = threading.Event()
    cancel.set()
    assert finder.scan(cancel).stopped == "cancel"
    ticks = iter(range(0, 1000, 20))
    slow = TeamFinder(home=home, system="linux", reach=lambda p: True, clock=lambda: float(next(ticks)))
    assert slow.scan().stopped == "time"
    assert rules.words(0, "time").startswith("No team folder found. The search stopped after 10 seconds")


def test_the_places_rules() -> None:
    assert rules.network_mounts("//f/s /mnt/a\\040b cifs rw\n/dev/x / ext4 rw\nh:/e /n nfs rw\n") == [
        "/mnt/a b",
        "/n",
    ]
    assert rules.shortcut_target("Team (fileserver)") == "\\\\fileserver\\Team"
    assert rules.shortcut_target("Not a share") is None
    roots = rules.windows_roots(
        ["T:"], ["Ops (files)"], {"OneDrive": "C:\\Users\\sam\\OneDrive"}, ["C:\\Sync"]
    )
    assert [(r.path, r.why) for r in roots] == [
        ("T:\\", "drive"),
        ("\\\\files\\Ops", "network-shortcut"),
        ("C:\\Users\\sam\\OneDrive", "onedrive"),
        ("C:\\Sync", "onedrive"),
    ]
    assert [r.path for r in rules.recent_roots([], ["\\\\f\\s\\Team\\projects\\Close"])] == ["\\\\f\\s\\Team"]
    assert len(rules.unique([rules.Root("/a/", "x"), rules.Root("/A", "y")])) == 1
