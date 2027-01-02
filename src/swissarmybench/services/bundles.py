"""Databricks Asset Bundles in the app (domain/bundles.py: the rules; the owner, 2027-01-01). A bundle the
open workspace holds (services/repository.py finds it) is validated, deployed, run, summarised and destroyed
by the Databricks CLI, a child process, signed in as a saved Databricks connection chosen per target.

  status    the CLI: found or not (its one sentence and Install), where, its version, the pinned release
  install   the pinned release fetched and checked into the state folder (the user's click; the agent's on
            Allow), the app locked while it runs
  list      every bundle with its targets (each one's connection and sign-in), resources and problems
  check     the app's own check of a bundle's shape (the CLI's Validate is the whole one)
  choose    which saved Databricks connection a target signs in with (this computer's state folder's
            bundle_connections.json: the workspace's folder, the bundle, the target and a connection's name;
            nothing is written into the repository)
  do        validate, deploy, run, summary, destroy on a target: the agent's always on the user's Allow;
            the user's Deploy to a production target and every Destroy asked first; Deploy and Destroy hold
            the app's one lock (Cancel stops the child); each line told to the pages as it comes
            (`bundle_output`), every secret's value taken out; the outcome in plain words; Deploy, Run and
            Destroy a change in the project's history (its words, target, outcome; never a secret)
  runs      the last actions' outcomes and output (memory only)
"""

from __future__ import annotations

import asyncio
import itertools
import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Protocol

from swissarmybench.domain import blade_settings, databricks, portability, variable_refs
from swissarmybench.domain import bundles as rules
from swissarmybench.domain.blades import Blade
from swissarmybench.services.changes import raised
from swissarmybench.services.ports import Approvals
from swissarmybench.services.workspace import Conflict, Refused, Workspace

KEPT_RUNS = 20
_ids = itertools.count(1)


class Cli(Protocol):
    """adapters/bundles.py DatabricksCli."""

    def where(self) -> str | None: ...

    def version(self) -> str | None: ...

    async def run(
        self,
        argv: list[str],
        env: Mapping[str, str],
        cwd: str,
        on_line: Callable[[str], Any],
        stop: asyncio.Event,
    ) -> tuple[int, str]: ...

    def install(self, on_step: Callable[[str], None] | None = None) -> dict[str, Any]: ...


class Choices(Protocol):
    """A small JSON state file (adapters/atomic_files.py JsonFile): {"<folder>|<bundle>#<target>": name}."""

    def read(self) -> Any: ...

    def write(self, data: Any) -> None: ...


class Found(Protocol):
    """services/repository.py Repository."""

    def where(self) -> str: ...

    def bundles(self, again: bool = False) -> list[rules.Bundle]: ...

    def bundle(self, path: Any) -> tuple[str, rules.Bundle]: ...


class Bundles:
    def __init__(
        self,
        ws: Workspace,
        found: Found,
        cli: Cli,
        approvals: Approvals,
        connections: Callable[[], list[dict[str, Any]]],
        signing: Callable[[str], dict[str, Any] | None],
        choices: Choices,
    ) -> None:
        self.ws = ws
        self._found = found
        self._cli = cli
        self._approvals = approvals
        self._connections = connections  # the saved Databricks connections: [{name, host, local}]
        self._signing = signing  # a connection's code, settings and secrets by name (never answered)
        self._choices = choices
        self._runs: list[dict[str, Any]] = []
        self._stops: dict[str, asyncio.Event] = {}

    # ===== the CLI =====

    async def status(self, body: Any = None, who: str = "user") -> dict[str, Any]:
        where, version = await asyncio.to_thread(lambda: (self._cli.where(), self._cli.version()))
        answer: dict[str, Any] = {
            "found": where is not None,
            "path": where,
            "version": version,
            "release": rules.RELEASE,
        }
        if where is None:
            answer["words"] = rules.NO_CLI
            answer["install"] = {
                "label": "Install",
                "route": "/bundles/cli/install",
                "release": rules.RELEASE,
            }
        return answer

    async def install(self, body: Any = None, who: str = "user") -> dict[str, Any]:
        await self._approvals.allowed(
            who,
            subject="the Databricks CLI",
            action=f"Install the Databricks CLI {rules.RELEASE}",
            detail=f"Download the Databricks CLI {rules.RELEASE} from Databricks' GitHub releases, check it "
            "against its published checksum and put it in this app's state folder.",
            otherwise="The Databricks CLI stays as it is",
        )
        async with self.ws.locks.held(f"Installing the Databricks CLI {rules.RELEASE}…", who=who) as lock:
            loop = asyncio.get_running_loop()

            def step(words: str) -> None:
                asyncio.run_coroutine_threadsafe(lock.progress(words), loop)

            try:
                made = await asyncio.to_thread(self._cli.install, step)
            except (OSError, ValueError) as error:
                raise Refused(f"The Databricks CLI was not installed: {error}") from None
        self.ws.audit.write(who, "databricks_cli_installed", None, version=rules.RELEASE)
        return {"installed": True} | made

    # ===== the bundles and their targets =====

    def _key(self, bundle: rules.Bundle, target: rules.Target) -> str:
        return f"{self._found.where()}|{bundle.path}#{target.name}"

    def _kept(self) -> dict[str, str]:
        kept = self._choices.read()
        return {str(k): str(v) for k, v in kept.items()} if isinstance(kept, dict) else {}

    def _chosen(self, bundle: rules.Bundle, target: rules.Target) -> tuple[str | None, str]:
        """The connection a target signs in with, and why: the one chosen, else the one whose host is the
        target's, else none."""
        chosen = self._kept().get(self._key(bundle, target))
        names = {c["name"] for c in self._connections()}
        if isinstance(chosen, str) and chosen in names:
            return chosen, "chosen"
        host = bundle.host_of(target).casefold()
        same = [
            c["name"] for c in self._connections() if host and str(c.get("host") or "").casefold() == host
        ]
        if len(same) == 1:
            return same[0], f"the one saved Databricks connection on {host}"
        return (
            None,
            "pick a saved Databricks connection" if not same else f"{len(same)} connections are on {host}",
        )

    def _target_json(self, bundle: rules.Bundle, target: rules.Target) -> dict[str, Any]:
        name, why = self._chosen(bundle, target)
        out = target.to_json() | {"host": bundle.host_of(target), "connection": name, "why": why}
        found = next((c for c in self._connections() if c["name"] == name), None)
        if found is not None:
            out["sign_in"] = rules.SIGN_IN_WORDS.get(str(found.get("sign_in")), "")
            if found.get("sign_in") == "personal_token":
                out["local"] = portability.PERSONAL_TOKEN.words()
        return out

    def _bundle_json(self, bundle: rules.Bundle) -> dict[str, Any]:
        return bundle.to_json() | {"targets": [self._target_json(bundle, t) for t in bundle.targets]}

    async def listing(self, body: Any = None, who: str = "user") -> dict[str, Any]:
        found = await asyncio.to_thread(self._found.bundles, True)
        return {
            "bundles": [self._bundle_json(b) for b in found],
            "connections": [c["name"] for c in self._connections()],
        }

    async def check(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{path}: the bundle, its targets and the app's own check of its shape."""
        _, bundle = await asyncio.to_thread(self._found.bundle, (body or {}).get("path"))
        errors = [p for p in bundle.problems if p.get("severity") == "error"]
        words = (
            f"{len(bundle.problems)} problem{'' if len(bundle.problems) == 1 else 's'} found by the app's "
            "own check; Validate asks the Databricks CLI for the whole one."
            if bundle.problems
            else "The app's own check found nothing; Validate asks the Databricks CLI for the whole check."
        )
        return self._bundle_json(bundle) | {"ok": not errors, "words": words}

    async def choose(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{path, target, connection}: which saved Databricks connection the target signs in with (None
        clears it), kept by name in this computer's state folder (never in the repository)."""
        if not isinstance(body, dict):
            raise ValueError('Send {"path", "target", "connection"}.')
        _, bundle = await asyncio.to_thread(self._found.bundle, body.get("path"))
        target = self._target(bundle, body.get("target"))
        connection = body.get("connection")
        if connection is not None and connection not in {c["name"] for c in self._connections()}:
            raise Refused(f"{connection} is not a saved Databricks connection.")
        kept = self._kept()
        kept.pop(self._key(bundle, target), None)
        if connection:
            kept[self._key(bundle, target)] = connection
        await asyncio.to_thread(self._choices.write, dict(sorted(kept.items())))
        self.ws.audit.write(who, "bundle_target_connection", bundle.path, target=target.name)
        return self._target_json(bundle, target)

    def _target(self, bundle: rules.Bundle, name: Any) -> rules.Target:
        try:
            return bundle.target(name if isinstance(name, str) else None)
        except rules.BundleError as error:
            raise Refused(str(error)) from None

    # ===== an action =====

    def _env(self, bundle: rules.Bundle, target: rules.Target) -> tuple[dict[str, str], str]:
        name, why = self._chosen(bundle, target)
        if name is None:
            raise Refused(
                f"Say which saved Databricks connection {bundle.name}'s {target.name} target signs in with "
                f"({why}): bundles_targets choose, or the target's Sign in with."
            )
        signing = self._signing(name)
        if signing is None:
            raise Refused(f"{name} is not a saved Databricks connection.")
        env, problem = rules.sign_in(signing["code"], signing["settings"], signing["secrets"])
        if problem is not None:
            raise Refused(f"{name}: {problem}")
        return env, name

    async def do(self, body: Any, who: str = "user") -> dict[str, Any]:
        """{path, action, target?, resource?}: the action on the target (its default when none is named)."""
        if not isinstance(body, dict):
            raise ValueError('Send {"path", "action", "target", "resource"?}.')
        try:
            action = rules.action_of(body.get("action"))
        except rules.BundleError as error:
            raise ValueError(str(error)) from None
        folder, bundle = await asyncio.to_thread(self._found.bundle, body.get("path"))
        target = self._target(bundle, body.get("target"))
        resource = None
        if action == "run":
            try:
                resource = rules.resource_of(bundle, body.get("resource")).key
            except rules.BundleError as error:
                raise Refused(str(error)) from None
        where = await asyncio.to_thread(self._cli.where)
        if where is None:
            raise Conflict(rules.NO_CLI)
        env, connection = self._env(bundle, target)
        if rules.needs_allow(action, target, who):
            await self._approvals.allowed(
                who,
                subject=bundle.name,
                action=f"{rules.ACTION_WORDS[action]} to {target.name}",
                detail=rules.question(bundle, action, target, resource) + f" It signs in as {connection}.",
                otherwise=f"{bundle.name} stays as it is on {target.name}",
                even_the_user=who != "agent",
            )
        argv = rules.argv("databricks", action, target.name, resource)
        cwd = f"{folder}/{bundle.folder}" if bundle.folder else folder
        return await self._run(action, bundle, target, resource, argv, env, cwd, who, connection)

    async def _run(
        self,
        action: str,
        bundle: rules.Bundle,
        target: rules.Target,
        resource: str | None,
        argv: list[str],
        env: dict[str, str],
        cwd: str,
        who: str,
        connection: str,
    ) -> dict[str, Any]:
        run_id = f"bundle{next(_ids)}"
        secrets = rules.secret_names(env)
        stop = asyncio.Event()
        self._stops[run_id] = stop

        async def line(text: str) -> None:
            await self.ws.live.broadcast(
                {"type": "bundle_output", "run": run_id, "line": rules.masked(text, secrets)}
            )

        try:
            if action in ("deploy", "destroy"):
                words = f"{rules.ACTION_WORDS[action]} {bundle.name} to {target.name}…"
                async with self.ws.locks.held(words, who=who, cancel=stop.set):
                    code, out = await self._cli.run(argv, env, cwd, line, stop)
            else:
                code, out = await self._cli.run(argv, env, cwd, line, stop)
        except FileNotFoundError:
            raise Conflict(rules.NO_CLI) from None
        finally:
            self._stops.pop(run_id, None)
        out = rules.masked(out, secrets)
        said = rules.outcome(action, code, out, bundle, target)
        answer = {
            "run": run_id,
            "path": bundle.path,
            "action": action,
            "target": target.name,
            "resource": resource,
            "connection": connection,
            "code": code,
            "output": rules.cut(out),
        } | said
        self._runs = [answer, *self._runs][:KEPT_RUNS]
        details: dict[str, Any] = {"target": target.name, "outcome": "ok" if said["ok"] else "failed"}
        if action in rules.WRITES:
            words = rules.history_words(action, bundle, target, resource, bool(said["ok"]))
            details |= raised("bundle", bundle.name, None, None, words=words)
        self.ws.audit.write(who, f"bundle_{action}", bundle.path, **details)
        if not said["ok"]:
            raise Conflict(said["words"], details=rules.cut(out))
        return answer

    async def runs(self, body: Any = None, who: str = "user") -> dict[str, Any]:
        return {"runs": self._runs}

    async def stop(self, body: Any, who: str = "user") -> dict[str, Any]:
        run_id = str((body or {}).get("run") or "")
        event = self._stops.get(run_id)
        if event is None:
            raise Refused(f"No bundle action {run_id} is running.")
        event.set()
        return {"stopped": run_id}


# ===== the saved Databricks connections, as the bundles read them (bootstrap hands in the store) =====


def _settings(blade: Blade, lookup: Callable[[str], str | None]) -> dict[str, str]:
    """A connection's settings by name, each `${NAME}` resolved on this computer (one not set left empty)."""
    out: dict[str, str] = {}
    for setting in blade_settings.detect_settings(blade.code):
        value = str(setting.value)
        try:
            out[setting.name] = variable_refs.resolve(value, lookup)
        except variable_refs.MissingVariables:
            out[setting.name] = ""
    return out


def databricks_rows(blades: Iterable[Blade], lookup: Callable[[str], str | None]) -> list[dict[str, Any]]:
    """Every saved Databricks connection: {name, host, http_path, sign_in} (names and places only)."""
    rows = []
    for blade in blades:
        if blade.template != databricks.TEMPLATE:
            continue
        settings = _settings(blade, lookup)
        rows.append(
            {
                "name": blade.name,
                "host": re.sub(r"^https?://", "", settings.get("server", "")).rstrip("/"),
                "http_path": settings.get("http path", ""),
                "sign_in": rules.sign_in_of(blade.code),
            }
        )
    return rows


def signing_of(
    blade: Blade | None, lookup: Callable[[str], str | None], saved: Callable[[Blade], Mapping[str, str]]
) -> dict[str, Any] | None:
    """A Databricks connection's code, settings and the values of the secrets its sign-in asks for (the
    keyring's saved value, else a variable of that name): handed to the CLI's child only, never answered."""
    if blade is None or blade.template != databricks.TEMPLATE:
        return None
    kept = saved(blade)
    secrets = {
        role: kept.get(name) or lookup(name) or lookup(variable_refs.env_name_for_secret(name))
        for role, name in rules.secret_roles(blade.code).items()
    }
    return {"code": blade.code, "settings": _settings(blade, lookup), "secrets": secrets}
