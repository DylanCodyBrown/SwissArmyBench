"""Find team folders (the owner, 2026-11-28: "I also want a detection mechanism to scan the computer for the
shared library"): where a team folder may be on this computer, and what one found looks like. On the user's
click only (or the agent's on Allow): never at start, never in the background.

  places     Windows: the mapped network drives (drive type remote), Network Shortcuts (a network location's
             folder is named "<share> (<server>)", read as \\\\server\\share: its name, never its target.lnk),
             the OneDrive and SharePoint synced roots (the OneDrive variables, the sync engine's folders);
             macOS: /Volumes, ~/Library/CloudStorage; Linux: the network mounts (cifs, nfs, smbfs) and /mnt,
             /media; everywhere: the folders the app already knows (dialogs.json, recent_projects.json: a
             shared project's team is two folders up), team folders joined before, the paths teammates joined
             at (a marker's used_at)
  limits     3 folders deep below each root, 10 seconds overall (said when hit), no link followed, nothing
             read but the marker; names and paths only
  a match    a folder with swissarmybench-team.toml, or a team library made from a repository (README.md,
             projects/ and connections/ or catalog/: names only)

Pure rules: no I/O.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

DEPTH: int = 3  # folders below each root
SECONDS: float = 10.0  # the whole scan
NETWORK_FILESYSTEMS: frozenset[str] = frozenset({"cifs", "smb3", "smbfs", "nfs", "nfs4"})
ONEDRIVE_VARIABLES: tuple[str, ...] = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")
SKIPPED: frozenset[str] = frozenset(
    {"node_modules", ".git", ".venv", "__pycache__", "$RECYCLE.BIN", "System Volume Information", "sandbox"}
)
STOPPED: dict[str, str] = {
    "time": "The search stopped after 10 seconds: some folders were not looked through.",
    "cancel": "Cancelled: what was found until then is listed.",
}
_PROJECT = re.compile(r"^(?P<team>.+?)[\\/]+projects[\\/]+[^\\/]+[\\/]*$")
_SHORTCUT = re.compile(r"^(?P<share>.+?) \((?P<server>[^()\\/]+)\)$")


@dataclass(frozen=True)
class Root:
    """A folder the scan starts at, and why it is looked at."""

    path: str
    why: str  # drive, network-shortcut, onedrive, volume, cloud, mount, recent, known


@dataclass(frozen=True)
class Found:
    """A team folder found (or known and not answering)."""

    path: str
    name: str
    kind: str  # marker | library (an older team library, from a repository)
    reachable: bool = True
    projects: int = 0
    why: str = ""
    used_at: tuple[str, ...] = ()

    def to_json(self, joined: str | None = None) -> dict[str, Any]:
        return {
            "path": self.path,
            "name": self.name,
            "kind": self.kind,
            "reachable": self.reachable,
            "projects": self.projects,
            "why": WHY.get(self.why, self.why),
            "joined": joined is not None and _same(self.path, joined),
        }


WHY: dict[str, str] = {
    "drive": "a mapped network drive",
    "network-shortcut": "a network location",
    "onedrive": "a OneDrive or SharePoint folder",
    "volume": "a mounted volume",
    "cloud": "a cloud storage folder",
    "mount": "a network mount",
    "folder": "a mounted folder",
    "recent": "a folder you used",
    "known": "a team folder joined before",
    "teammate": "a path a teammate joined at",
}


def _same(one: str, other: str) -> bool:
    def norm(p: str) -> str:
        return p.replace("\\", "/").rstrip("/").casefold()

    return norm(one) == norm(other)


def network_mounts(text: str) -> list[str]:
    """/proc/mounts' mount points of network file systems (cifs, nfs, smbfs); \\040 is a space."""
    out: list[str] = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[2].lower() in NETWORK_FILESYSTEMS:
            out.append(parts[1].replace("\\040", " ").replace("\\011", "\t"))
    return out


def shortcut_target(name: str) -> str | None:
    """A Network Shortcuts folder's name, "Team (fileserver)", as the share it names: \\\\fileserver\\Team."""
    found = _SHORTCUT.match(name.strip())
    if not found:
        return None
    return "\\\\" + found["server"].strip() + "\\" + found["share"].strip()


def windows_roots(
    remote_drives: Iterable[str], shortcuts: Iterable[str], environ: Mapping[str, str], synced: Iterable[str]
) -> list[Root]:
    out = [
        Root(d.rstrip("\\/") + "\\" if re.fullmatch(r"[A-Za-z]:[\\/]?", d) else d, "drive")
        for d in remote_drives
    ]
    out += [Root(t, "network-shortcut") for t in (shortcut_target(s) for s in shortcuts) if t]
    out += [Root(environ[v], "onedrive") for v in ONEDRIVE_VARIABLES if environ.get(v)]
    out += [Root(s, "onedrive") for s in synced if s]
    return out


def mac_roots(volumes: Iterable[str], cloud: Iterable[str]) -> list[Root]:
    return [*(Root(v, "volume") for v in volumes), *(Root(c, "cloud") for c in cloud)]


def linux_roots(mounts: Iterable[str], folders: Iterable[str]) -> list[Root]:
    return [*(Root(m, "mount") for m in mounts), *(Root(f, "folder") for f in folders)]


def recent_roots(dialog_folders: Iterable[str], projects: Iterable[str]) -> list[Root]:
    """The folders the app already knows: the file picker's recent folders, and each recent project's folder
    two up (a shared project sits in <team>/projects/<name>)."""
    out = [Root(f, "recent") for f in dialog_folders if f]
    for path in projects:
        found = _PROJECT.match(path)
        if found:
            out.append(Root(found["team"], "recent"))
    return out


def unique(roots: Iterable[Root]) -> list[Root]:
    """Each folder once (either slash, any case), the first reason kept."""
    seen: dict[str, Root] = {}
    for root in roots:
        norm = root.path.replace("\\", "/").rstrip("/").casefold() or root.path
        seen.setdefault(norm, root)
    return list(seen.values())


def results(found: Iterable[Found], known: Iterable[Mapping[str, str]]) -> list[Found]:
    """The found folders, each once (the first way it was found), then the known ones that did not answer;
    reachable first, then by name."""
    out: dict[str, Found] = {}
    for one in found:
        out.setdefault(one.path.replace("\\", "/").rstrip("/").casefold(), one)
    for item in known:
        path = str(item.get("path") or "")
        norm = path.replace("\\", "/").rstrip("/").casefold()
        if path and norm not in out:
            name = str(item.get("name") or re.split(r"[\\/]+", path.rstrip("\\/"))[-1])
            out[norm] = Found(path, name, "marker", reachable=False, why=str(item.get("why") or "known"))
    return sorted(out.values(), key=lambda f: (not f.reachable, f.name.casefold(), f.path.casefold()))


def words(count: int, stopped: str | None) -> str:
    said = "No team folder found." if not count else f"{count} team folder{'' if count == 1 else 's'} found."
    return f"{said} {STOPPED[stopped]}" if stopped in STOPPED else said
