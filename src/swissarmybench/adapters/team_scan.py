"""Find team folders on this computer (services/team.py find; domain/team_scan.py has the places and the
rules): each system's places gathered (Windows' remote drives by GetDriveTypeW, its Network Shortcuts' folder
names, the OneDrive variables and the sync engine's MountPoint values in the registry; macOS' /Volumes and
~/Library/CloudStorage; Linux's network mounts from /proc/mounts, /mnt and /media; the folders the app
knows), then each walked 3 folders deep for swissarmybench-team.toml or an older team library's names.

Read-only, always: a folder is listed, only a marker is read, no link is followed (a folder seen twice by
its device and inode is not walked again), a root that does not answer within 2 seconds is passed by, the
whole scan stops at 10 seconds or on Cancel. `home` given (tests, SWISSARMYBENCH_FIND_HOME): every place is
under it (/Volumes as <home>/Volumes, /proc/mounts as <home>/proc/mounts with its mount points under <home>,
Windows' remote drives as <home>/Drives/<letter>, a share \\\\server\\share as <home>/Network/server/share);
nothing of the real computer is looked at.
"""

from __future__ import annotations

import json
import os
import string
import sys
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from swissarmybench.adapters.found_connections import NoRegistry, Registry, WindowsRegistry, system_name
from swissarmybench.adapters.team import TeamFiles, answers
from swissarmybench.domain import team_folder as folder_rules
from swissarmybench.domain import team_scan as rules
from swissarmybench.domain.team_scan import Found, Root

SYNC_ENGINES = r"Software\SyncEngines\Providers\OneDrive"


@dataclass
class Scan:
    found: list[Found] = field(default_factory=list)
    stopped: str | None = None
    roots: int = 0


def _remote_drives() -> list[str]:  # pragma: no cover (Windows only)
    if sys.platform != "win32":
        return []
    import ctypes

    kernel = ctypes.windll.kernel32
    mask = kernel.GetLogicalDrives()
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if mask & (1 << i) and kernel.GetDriveTypeW(f"{letter}:\\") == 4:  # DRIVE_REMOTE
            out.append(f"{letter}:\\")
    return out


class TeamFinder:
    def __init__(
        self,
        home: Path | None = None,
        system: str | None = None,
        environ: Mapping[str, str] | None = None,
        registry: Registry | None = None,
        dialogs: Path | None = None,
        projects: Callable[[], list[str]] = list,
        known: Callable[[], list[dict[str, str]]] = list,
        seconds: float = rules.SECONDS,
        reach: Callable[[str], bool] = answers,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fake = home is not None
        self.home = home or Path.home()
        self.system = system or system_name()
        if environ is not None:
            self._environ = dict(environ)
        else:
            self._environ = {} if self._fake else dict(os.environ)
        if registry is not None:
            self._registry: Registry = registry
        elif self.system == "windows" and os.name == "nt" and not self._fake:  # pragma: no cover
            self._registry = WindowsRegistry()
        else:
            self._registry = NoRegistry()
        self._dialogs = dialogs  # dialogs.json: the file picker's recent folders
        self._projects = projects  # recent_projects.json's paths
        self._known = known  # team.json's team folders joined before
        self._seconds = seconds
        self._reach = reach
        self._clock = clock

    # ===== the places =====

    def _system_path(self, path: str) -> Path:
        """A system path as the scan sees it: under the stand-in home in tests."""
        if not self._fake:
            return Path(path)
        if path.startswith("\\\\"):
            return self.home / "Network" / Path(*[p for p in path.split("\\") if p])
        return self.home / path.lstrip("/\\")

    def _children(self, folder: Path) -> list[str]:
        try:
            return sorted(
                str(folder / e.name) for e in os.scandir(folder) if e.is_dir() and not e.name.startswith(".")
            )
        except OSError:
            return []

    def _windows(self) -> list[Root]:
        env, h = self._environ, self.home
        appdata = Path(env["APPDATA"]) if env.get("APPDATA") else h / "AppData" / "Roaming"
        shortcuts_folder = appdata / "Microsoft" / "Windows" / "Network Shortcuts"
        try:
            shortcuts = [e.name for e in os.scandir(shortcuts_folder) if e.is_dir()]
        except OSError:
            shortcuts = []
        drives = self._children(h / "Drives") if self._fake else _remote_drives()
        synced = []
        for account in self._registry.subkeys("HKCU", SYNC_ENGINES, 0):
            mount = self._registry.values("HKCU", f"{SYNC_ENGINES}\\{account}", 0, ["MountPoint"]).get(
                "MountPoint"
            )
            if mount:
                synced.append(mount)
        roots = rules.windows_roots(drives, shortcuts, env, synced)
        return [
            Root(str(self._system_path(r.path)), r.why) if r.why == "network-shortcut" else r for r in roots
        ]

    def _mac(self) -> list[Root]:
        return rules.mac_roots(
            self._children(self._system_path("/Volumes")),
            self._children(self.home / "Library" / "CloudStorage"),
        )

    def _linux(self) -> list[Root]:
        try:
            text = self._system_path("/proc/mounts").read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        mounts = [str(self._system_path(m)) for m in rules.network_mounts(text)]
        return rules.linux_roots(mounts, [str(self._system_path("/mnt")), str(self._system_path("/media"))])

    def _dialog_folders(self) -> list[str]:
        """Every folder dialogs.json names (its recent folders per kind of pick: paths only)."""
        try:
            data = json.loads(self._dialogs.read_text(encoding="utf-8")) if self._dialogs else None
        except (OSError, ValueError):
            return []
        found: list[str] = []

        def gather(value: object) -> None:
            if isinstance(value, str) and (value.startswith(("/", "\\\\")) or value[1:3] in (":\\", ":/")):
                found.append(value)
            elif isinstance(value, dict):
                for item in value.values():
                    gather(item)
            elif isinstance(value, list):
                for item in value:
                    gather(item)

        gather(data)
        return found

    def roots(self) -> list[Root]:
        by_system = {"windows": self._windows, "mac": self._mac}.get(self.system, self._linux)
        dialogs, projects = self._dialog_folders(), self._projects()
        known = [Root(str(k.get("path") or ""), "known") for k in self._known() if k.get("path")]
        return rules.unique([*known, *by_system(), *rules.recent_roots(dialogs, projects)])

    # ===== one scan =====

    def _found(self, folder: Path, names: Iterable[str], why: str) -> Found | None:
        listed = set(names)
        if folder_rules.MARKER in listed:
            marker = folder_rules.read_marker(TeamFiles.marker(str(folder)), folder.name)
            if marker is None:
                return None
            kind, name, used = "marker", marker.name, marker.used_at
        elif folder_rules.is_older_library(listed):
            kind, name, used = "library", folder.name, ()
        else:
            return None
        return Found(str(folder), name, kind, True, TeamFiles.projects(str(folder)), why, tuple(used))

    def _walk(
        self, root: Root, stop: Callable[[], bool], seen: set[tuple[int, int]], out: list[Found]
    ) -> None:
        stack: list[tuple[Path, int]] = [(Path(root.path), 0)]
        while stack:
            if stop():
                return
            here, depth = stack.pop()
            try:
                facts = here.stat()
                entries = list(os.scandir(here))
            except OSError:
                continue
            if (facts.st_dev, facts.st_ino) in seen and facts.st_ino:
                continue
            seen.add((facts.st_dev, facts.st_ino))
            found = self._found(here, (e.name for e in entries), root.why)
            if found is not None:
                out.append(found)
                continue  # a team folder's own folders are its library and projects
            if depth >= rules.DEPTH:
                continue
            for entry in sorted(entries, key=lambda e: e.name, reverse=True):
                name = entry.name
                if name.startswith((".", "$")) or name in rules.SKIPPED or name == "AppData":
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append((Path(entry.path), depth + 1))
                except OSError:
                    continue

    def scan(self, cancel: threading.Event | None = None) -> Scan:
        start = self._clock()
        result = Scan()

        def stop() -> bool:
            if cancel is not None and cancel.is_set():
                result.stopped = "cancel"
            elif self._clock() - start > self._seconds:
                result.stopped = "time"
            return result.stopped is not None

        seen: set[tuple[int, int]] = set()
        roots = self.roots()
        result.roots = len(roots)
        for root in roots:
            if stop():
                break
            if self._reach(root.path):
                self._walk(root, stop, seen, result.found)
        teammates = {p for f in result.found for p in f.used_at} - {f.path for f in result.found}
        for path in sorted(teammates):
            if stop():
                break
            place = self._system_path(path) if path.startswith("\\\\") else Path(path)
            if self._reach(str(place)):
                self._walk(Root(str(place), "teammate"), stop, seen, result.found)
        result.found = rules.results(result.found, self._known())
        return result
