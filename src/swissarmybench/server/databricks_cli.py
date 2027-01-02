"""The Databricks CLI, a separate program (not a Python package), the one process a bundle's action starts
(server/ is where a process is started): found on the PATH or in the state folder's databricks-cli/, its
version asked, a bundle action run as a child process with its output streamed, and, on the user's
Install, the pinned release fetched from Databricks' GitHub releases and checked against the release's own
SHA256SUMS before its one program is unpacked into the state folder.

The child's environment is the server's with every Databricks and Azure sign-in variable taken out
(domain/bundles.py CLEARED), then the chosen connection's: a profile or a stray variable never signs in.

SWISSARMYBENCH_DATABRICKS_CLI names a Python script that stands in for the CLI
(tests/databricks_cli_standin.py): it is run with this Python and counts as installed. The tests never reach
Databricks.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from swissarmybench.domain import bundles as rules

STANDIN = "SWISSARMYBENCH_DATABRICKS_CLI"
OnLine = Callable[[str], Any]


def _system() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


class DatabricksCli:
    """This computer's Databricks CLI: where it is, its version, a run, the install."""

    def __init__(self, folder: Path, fetch: Callable[[str], bytes] | None = None) -> None:
        self.folder = folder  # the state folder's databricks-cli/
        self._fetch = fetch or _fetch

    def _own(self) -> Path:
        return self.folder / ("databricks.exe" if _system() == "windows" else "databricks")

    def command(self) -> list[str] | None:
        """How to start it: the stand-in with this Python, the state folder's copy, else the PATH's."""
        standin = os.environ.get(STANDIN)
        if standin:
            return [sys.executable, standin]
        own = self._own()
        if own.is_file():
            return [str(own)]
        found = shutil.which("databricks")
        return [found] if found else None

    def where(self) -> str | None:
        found = self.command()
        return found[-1] if found else None

    def version(self) -> str | None:
        """`databricks --version`, read; None when it is not there or does not answer in ten seconds."""
        found = self.command()
        if found is None:
            return None

        try:
            done = subprocess.run(  # noqa: S603 (the CLI's own path, no shell)
                [*found, "--version"], capture_output=True, text=True, timeout=10, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        return rules.version_of(done.stdout + done.stderr)

    async def run(
        self, argv: list[str], env: Mapping[str, str], cwd: str, on_line: OnLine, stop: asyncio.Event
    ) -> tuple[int, str]:
        """The CLI with `argv` after its own name, in the bundle's folder: each line of its output told as it
        comes (stdout and stderr together), its exit code and the whole output. `stop` set: it is killed."""
        found = self.command()
        if found is None:
            raise FileNotFoundError(rules.NO_CLI)
        clean = {k: v for k, v in os.environ.items() if k not in rules.CLEARED}
        process = await asyncio.create_subprocess_exec(
            *found, *argv[1:], cwd=cwd, env=clean | dict(env), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip
        lines: list[str] = []
        stopper = asyncio.ensure_future(stop.wait())

        async def read() -> None:
            if process.stdout is None:
                return
            async for raw in process.stdout:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                lines.append(line)
                said = on_line(line)
                if asyncio.iscoroutine(said):
                    await said

        reader = asyncio.ensure_future(read())
        await asyncio.wait({reader, stopper}, return_when=asyncio.FIRST_COMPLETED)
        if stopper.done() and not reader.done():
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            lines.append("Stopped.")
        with contextlib.suppress(Exception):
            await reader
        stopper.cancel()
        code = await process.wait()
        return code, "\n".join(lines)

    def install(self, on_step: Callable[[str], None] | None = None) -> dict[str, Any]:
        """The pinned release for this computer: its SHA256SUMS, then its archive, checked, unpacked into
        the state folder's databricks-cli/ (a temporary folder first, then one move). {path, version}."""
        say = on_step or (lambda _: None)
        name = rules.asset(_system(), platform.machine())
        say("Reading the release's checksums…")
        sums = self._fetch(rules.url_of(rules.sums_file())).decode("utf-8", "replace")
        expected = rules.checksum_in(sums, name)
        if expected is None:
            raise ValueError(f"The release's SHA256SUMS does not list {name}: nothing was installed.")
        say(f"Downloading {name}…")
        data = self._fetch(rules.url_of(name))
        got = hashlib.sha256(data).hexdigest()
        if got != expected:
            raise ValueError(f"{name} does not match its checksum: nothing was installed.")
        say("Unpacking…")
        binary = "databricks.exe" if _system() == "windows" else "databricks"
        self.folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.folder) as temporary:
            target = Path(temporary) / binary
            target.write_bytes(_member(data, name, binary))
            target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            os.replace(target, self._own())
        return {"path": str(self._own()), "version": rules.RELEASE}


def _member(data: bytes, name: str, binary: str) -> bytes:
    """The CLI's one program out of its archive (a zip or a tar.gz), by its name, nothing else unpacked."""
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                if Path(info.filename).name == binary and not info.is_dir():
                    return archive.read(info)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for member in archive.getmembers():
                if Path(member.name).name == binary and member.isfile():
                    extracted = archive.extractfile(member)
                    if extracted is not None:
                        return extracted.read()
    raise ValueError(f"{name} holds no {binary}: nothing was installed.")


def _fetch(url: str) -> bytes:
    """One GET (the system's proxy settings as urllib reads them), 120 seconds at most."""
    if not url.startswith("https://github.com/databricks/cli/releases/download/"):
        raise ValueError("Only Databricks' own releases are fetched.")
    with urllib.request.urlopen(url, timeout=120) as answer:  # noqa: S310 (https, the one address above)
        return bytes(answer.read())
