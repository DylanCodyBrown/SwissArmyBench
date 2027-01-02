"""Databricks Asset Bundles (the owner, 2027-01-01: "I also want to build in support to help with managing
databricks ci/cd pipelines"; chosen: "Asset Bundles: open, edit and check databricks.yml; validate, deploy and
run a bundle to dev, test or prod from the app and the agent"). A bundle is a folder with a databricks.yml:
its targets (dev, test, prod: each a workspace and a mode), its resources (jobs, pipelines) and the files they
use. The Databricks CLI does the work (`databricks bundle validate | deploy | run | summary | destroy`); these
are the rules around it. Pure: the caller hands in the parsed YAML and what the CLI printed; no I/O.

It reads top to bottom in the order a bundle is used:

  1. Read      read(document, file, included): the bundle's name, its targets, its jobs and pipelines and the
               files each uses (a task's notebook, Python file or SQL file; a pipeline's libraries), each path
               relative to the file that names it, as the CLI reads them
  2. Check     problems(document, text): the app's own check of the shape (bundle.name, a target's mode, one
               default, a job task's task_key, known resource kinds); the whole check is the CLI's Validate
               (`databricks bundle schema` is the published JSON schema; the app does not carry a copy)
  3. Sign in   sign_in(code, settings, secrets): the CLI's environment variables from a saved Databricks
               connection, by its sign-in (a service principal by OAuth machine-to-machine, an app
               registration
               through Microsoft Entra, a managed identity, a personal access token); the values are handed to
               the child process only, never kept, logged or answered
  4. Act       argv(cli, action, target, resource): each action's command line (JSON out where the CLI gives
               it; Deploy and Destroy with --auto-approve, the app having asked first), needs_allow (the
               agent's always; Deploy and Destroy to a production target the user's too), outcome (what the
               CLI printed, in plain words), the history's words
  5. Install   the pinned CLI release (RELEASE), its file for this system, its checksum read from the
               release's SHA256SUMS; the starter (STARTER): a minimal databricks.yml with dev and prod
"""

from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

FILE = "databricks.yml"
ACTIONS: tuple[str, ...] = ("validate", "deploy", "run", "summary", "destroy")
WRITES: frozenset[str] = frozenset({"deploy", "run", "destroy"})  # each a change in the project's history
ASKED_FIRST: frozenset[str] = frozenset({"destroy"})  # the user's too, whatever the target: it removes things
MODES: tuple[str, ...] = ("development", "production")
ACTION_WORDS = {
    "validate": "Validate",
    "deploy": "Deploy",
    "run": "Run",
    "summary": "Summary",
    "destroy": "Destroy",
}
# The top-level keys a databricks.yml may hold (the CLI's bundle/config Root; the schema is the whole list).
TOP_KEYS: frozenset[str] = frozenset(
    {
        "bundle",
        "include",
        "variables",
        "targets",
        "environments",
        "resources",
        "workspace",
        "artifacts",
        "sync",
        "permissions",
        "run_as",
        "presets",
        "experimental",
        "python",
        "scripts",
        "git",
    }
)
# The resource kinds the app knows by name; another is passed to the CLI, said as a warning.
RESOURCE_KINDS: frozenset[str] = frozenset(
    {
        "jobs",
        "pipelines",
        "schemas",
        "volumes",
        "clusters",
        "dashboards",
        "apps",
        "experiments",
        "models",
        "registered_models",
        "model_serving_endpoints",
        "quality_monitors",
        "secret_scopes",
        "sql_warehouses",
        "database_instances",
        "database_catalogs",
        "synced_database_tables",
        "alerts",
    }
)
RUNNABLE: tuple[str, ...] = ("jobs", "pipelines")
MAX_OUTPUT = 20_000  # characters of the CLI's output kept for the answer (the rest said as cut)

NO_CLI = (
    "The Databricks CLI is not installed: Install it from the bundle's panel (a pinned release from "
    "Databricks' GitHub releases, checked against its checksum), or put `databricks` on the PATH."
)


class BundleError(ValueError):
    """A request that is not one (an action, a target, a resource), said in one sentence."""


# ===== 1. Read =====


@dataclass(frozen=True)
class Target:
    name: str
    mode: str = ""
    default: bool = False
    host: str = ""

    def to_json(self) -> dict[str, Any]:
        return {"name": self.name, "mode": self.mode, "default": self.default, "host": self.host}


@dataclass(frozen=True)
class Resource:
    kind: str  # jobs, pipelines
    key: str  # its resource key: what `bundle run <key>` names
    name: str
    files: tuple[str, ...] = ()  # relative to the bundle's folder
    warehouses: tuple[str, ...] = ()  # a SQL task's warehouse_id

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "key": self.key,
            "name": self.name,
            "files": list(self.files),
            "warehouses": list(self.warehouses),
        }


@dataclass(frozen=True)
class Bundle:
    path: str  # its databricks.yml, relative to the project
    name: str
    targets: tuple[Target, ...] = ()
    resources: tuple[Resource, ...] = ()
    includes: tuple[str, ...] = ()  # the files its include: names, relative to the project
    variables: tuple[str, ...] = ()
    host: str = ""  # the top workspace's host, when it names one
    problems: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def folder(self) -> str:
        return posixpath.dirname(self.path)

    def target(self, name: str | None) -> Target:
        if not self.targets:
            raise BundleError(f"{self.path} has no targets: add one under targets:.")
        if name is None or name == "":
            chosen = next((t for t in self.targets if t.default), None)
            if chosen is None:
                raise BundleError(f"Say which target: {', '.join(t.name for t in self.targets)}.")
            return chosen
        for one in self.targets:
            if one.name == name:
                return one
        raise BundleError(f"{self.path} has no target {name}: {', '.join(t.name for t in self.targets)}.")

    def host_of(self, target: Target) -> str:
        return target.host or self.host

    def files(self) -> list[str]:
        """Every file its resources use, each once, in order."""
        seen: dict[str, None] = {}
        for resource in self.resources:
            for f in resource.files:
                seen.setdefault(f, None)
        return list(seen)

    def to_json(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "folder": self.folder,
            "name": self.name,
            "targets": [t.to_json() for t in self.targets],
            "resources": [r.to_json() for r in self.resources],
            "includes": list(self.includes),
            "variables": list(self.variables),
            "files": self.files(),
            "problems": list(self.problems),
        }


def _map(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _host(workspace: Any) -> str:
    host = str(_map(workspace).get("host") or "").strip()
    return re.sub(r"^https?://", "", host).rstrip("/")


def _joined(folder: str, path: Any) -> str | None:
    """A path a resource names, relative to the project (it is relative to the file that names it); a
    workspace path (/Workspace/..., starts with /) or one with a variable is not a file here."""
    if not isinstance(path, str) or not path.strip() or path.startswith("/") or "${" in path:
        return None
    return posixpath.normpath(posixpath.join(folder, path.strip()))


def _task_files(task: Mapping[str, Any], folder: str) -> tuple[list[str], list[str]]:
    files: list[str] = []
    warehouses: list[str] = []
    found = [
        _map(task.get("notebook_task")).get("notebook_path"),
        _map(task.get("spark_python_task")).get("python_file"),
        _map(_map(task.get("sql_task")).get("file")).get("path"),
        _map(task.get("dbt_task")).get("project_directory"),
    ]
    warehouse = _map(task.get("sql_task")).get("warehouse_id")
    if isinstance(warehouse, str) and warehouse.strip():
        warehouses.append(warehouse.strip())
    for path in found:
        joined = _joined(folder, path)
        if joined is not None:
            files.append(joined)
    return files, warehouses


def _pipeline_files(pipeline: Mapping[str, Any], folder: str) -> list[str]:
    files: list[str] = []
    for library in pipeline.get("libraries") or []:
        entry = _map(library)
        for kind in ("notebook", "file"):
            joined = _joined(folder, _map(entry.get(kind)).get("path"))
            if joined is not None:
                files.append(joined)
    return files


def _resources(resources: Any, folder: str) -> list[Resource]:
    out: list[Resource] = []
    for key, job in _map(_map(resources).get("jobs")).items():
        files: list[str] = []
        warehouses: list[str] = []
        for task in _map(job).get("tasks") or []:
            more, ware = _task_files(_map(task), folder)
            files += more
            warehouses += ware
        out.append(
            Resource("jobs", str(key), str(_map(job).get("name") or key), tuple(files), tuple(warehouses))
        )
    for key, pipeline in _map(_map(resources).get("pipelines")).items():
        files = _pipeline_files(_map(pipeline), folder)
        out.append(Resource("pipelines", str(key), str(_map(pipeline).get("name") or key), tuple(files)))
    return out


def _targets(document: Mapping[str, Any]) -> list[Target]:
    targets = _map(document.get("targets")) or _map(document.get("environments"))
    return [
        Target(
            str(name),
            str(_map(t).get("mode") or ""),
            _map(t).get("default") is True,
            _host(_map(t).get("workspace")),
        )
        for name, t in targets.items()
    ]


def read(
    document: Any, path: str, included: Mapping[str, Any] | None = None, problems: Sequence[Any] = ()
) -> Bundle:
    """The bundle in `path` (its databricks.yml, relative to the project) from its parsed YAML, and the files
    its include: names (their paths relative to the project -> their parsed YAML), merged as the CLI merges
    them: each file's resources under its own folder."""
    root = _map(document)
    folder = posixpath.dirname(path)
    resources = _resources(root.get("resources"), folder)
    targets = _targets(root)
    for target_name, target in _map(root.get("targets")).items():  # a target's own resources
        del target_name
        resources += [r for r in _resources(_map(target).get("resources"), folder) if r not in resources]
    for name, more in sorted((included or {}).items()):
        resources += _resources(_map(more).get("resources"), posixpath.dirname(name))
    merged: dict[tuple[str, str], Resource] = {}
    for resource in resources:
        merged.setdefault((resource.kind, resource.key), resource)
    bundle = _map(root.get("bundle"))
    return Bundle(
        path=path,
        name=str(bundle.get("name") or posixpath.basename(folder) or "bundle"),
        targets=tuple(targets),
        resources=tuple(merged.values()),
        includes=tuple(sorted(included or {})),
        variables=tuple(str(k) for k in _map(root.get("variables"))),
        host=_host(root.get("workspace")),
        problems=tuple(problems),
    )


def include_patterns(document: Any) -> list[str]:
    """The root file's include: patterns (only the root's apply, as the CLI says)."""
    found = _map(document).get("include") or []
    return [str(p) for p in found if isinstance(p, str)] if isinstance(found, list) else []


# ===== 2. Check =====


def line_of(text: str, *keys: str) -> int:
    """The line (from 1) where the last of `keys` is written, found after the one before it; 1 when none."""
    lines = text.splitlines()
    start = 0
    found = 0
    for key in keys:
        pattern = re.compile(rf"^\s*-?\s*{re.escape(key)}\s*:")
        for i in range(start, len(lines)):
            if pattern.match(lines[i]):
                found, start = i, i + 1
                break
    return found + 1


def _problem(severity: str, message: str, text: str, *keys: str) -> dict[str, Any]:
    return {"severity": severity, "message": message, "line": line_of(text, *keys) if keys else 1}


def _check_targets(root: Mapping[str, Any], text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    targets = root.get("targets")
    if targets is None:
        return [_problem("warning", "No targets: add targets such as dev and prod to deploy to.", text)]
    if not isinstance(targets, Mapping):
        return [_problem("error", "targets is a mapping of target names.", text, "targets")]
    defaults = [name for name, t in targets.items() if _map(t).get("default") is True]
    if len(defaults) > 1:
        out.append(_problem("error", f"Only one target may be the default: {', '.join(defaults)}.", text))
    for name, target in targets.items():
        if target is not None and not isinstance(target, Mapping):
            out.append(_problem("error", f"The target {name} is a mapping.", text, "targets", str(name)))
            continue
        mode = _map(target).get("mode")
        if mode is not None and mode not in MODES:
            out.append(
                _problem(
                    "error",
                    f"The target {name}'s mode is development or production, not {mode}.",
                    text,
                    "targets",
                    str(name),
                    "mode",
                )
            )
        if (
            mode == "production"
            and not _host(_map(target).get("workspace"))
            and not _host(root.get("workspace"))
        ):
            out.append(
                _problem(
                    "warning",
                    f"The production target {name} names no workspace host: it deploys to the "
                    "workspace the sign-in chooses.",
                    text,
                    "targets",
                    str(name),
                )
            )
    return out


def _check_resources(resources: Any, text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if resources is None:
        return out
    if not isinstance(resources, Mapping):
        return [_problem("error", "resources is a mapping of resource kinds.", text, "resources")]
    for kind, items in resources.items():
        if kind not in RESOURCE_KINDS:
            out.append(
                _problem(
                    "warning",
                    f"{kind} is not a resource kind the app knows: Validate asks the CLI.",
                    text,
                    "resources",
                    str(kind),
                )
            )
        if not isinstance(items, Mapping):
            out.append(_problem("error", f"resources.{kind} is a mapping of resource keys.", text, str(kind)))
            continue
        if kind == "jobs":
            for key, job in items.items():
                for task in _map(job).get("tasks") or []:
                    if not isinstance(task, Mapping) or not task.get("task_key"):
                        out.append(
                            _problem(
                                "error",
                                f"Every task of the job {key} needs a task_key.",
                                text,
                                "jobs",
                                str(key),
                                "tasks",
                            )
                        )
                        break
    return out


def problems(document: Any, text: str) -> list[dict[str, Any]]:
    """The app's own check of a databricks.yml's shape: each problem's severity (error or warning), its one
    sentence and its line. The whole check is the CLI's Validate."""
    if document is None:
        return [_problem("error", "The file is empty: a bundle starts with bundle: and its name:.", text)]
    if not isinstance(document, Mapping):
        return [_problem("error", "A databricks.yml is a mapping: bundle:, targets:, resources:.", text)]
    out: list[dict[str, Any]] = []
    for key in document:
        if key not in TOP_KEYS:
            out.append(_problem("warning", f"{key} is not a key a bundle knows at its top.", text, str(key)))
    name = _map(document.get("bundle")).get("name")
    if not isinstance(name, str) or not name.strip():
        out.append(_problem("error", "The bundle needs a name: bundle: name: my_bundle.", text, "bundle"))
    include = document.get("include")
    if include is not None and not (isinstance(include, list) and all(isinstance(i, str) for i in include)):
        out.append(_problem("error", "include is a list of file patterns.", text, "include"))
    out += _check_targets(document, text)
    out += _check_resources(document.get("resources"), text)
    for name_of, target in _map(document.get("targets")).items():
        out += _check_resources(_map(target).get("resources"), text) if _map(target) else []
        del name_of
    return out


# ===== 3. Sign in =====

SIGN_IN_WORDS = {
    "service_principal": "a service principal (OAuth machine-to-machine)",
    "app_registration": "an app registration (Microsoft Entra)",
    "managed_identity": "a managed identity",
    "personal_token": "a personal access token (Local connection: it signs in as you)",
}


def sign_in_of(code: str) -> str:
    """Which of the Databricks connection's four sign-ins its code is (domain/databricks.py's marks)."""
    if "/oidc/v1/token" in code:
        return "service_principal"
    if "IDENTITY_HEADER" in code:
        return "managed_identity"
    if "# Sign in as an app registration" in code:
        return "app_registration"
    return "personal_token"


_SECRET_OF = {
    "client_secret": re.compile(r"""client_secret\s*=\s*secret\(\s*["']([^"']+)["']"""),
    "token": re.compile(r"""access_token\s*=\s*secret\(\s*["']([^"']+)["']"""),
}


def secret_roles(code: str) -> dict[str, str]:
    """The secret names the connection's code asks for, by their part: {client_secret, token} (the names its
    secret("...") calls give, a renamed one as it is now)."""
    return {role: found.group(1) for role, pattern in _SECRET_OF.items() if (found := pattern.search(code))}


def sign_in(
    code: str, settings: Mapping[str, str], secret: Mapping[str, str | None]
) -> tuple[dict[str, str], str | None]:
    """The CLI's environment from a saved Databricks connection: its host (server_hostname) and its sign-in's
    variables (DATABRICKS_AUTH_TYPE chooses the one, so a profile or another variable never mixes in). The
    values come from the connection's settings and its secrets by name; none is kept. A missing one: the
    environment so far and its one sentence."""
    kind = sign_in_of(code)
    host = str(settings.get("server") or "").strip()
    env: dict[str, str] = {"DATABRICKS_HOST": f"https://{re.sub(r'^https?://', '', host)}"} if host else {}
    if not host:
        return env, "The connection names no server (server_hostname): set it on its card first."
    if kind == "service_principal":
        env |= {
            "DATABRICKS_AUTH_TYPE": "oauth-m2m",
            "DATABRICKS_CLIENT_ID": str(settings.get("client_id") or ""),
        }
        value = secret.get("client_secret")
        if not value:
            return env, "The connection's client secret is not set on this computer: set it on its card."
        env["DATABRICKS_CLIENT_SECRET"] = value
    elif kind == "app_registration":
        env |= {
            "DATABRICKS_AUTH_TYPE": "azure-client-secret",
            "ARM_CLIENT_ID": str(settings.get("client_id") or ""),
            "ARM_TENANT_ID": str(settings.get("tenant_id") or ""),
        }
        value = secret.get("client_secret")
        if not value:
            return env, "The connection's client secret is not set on this computer: set it on its card."
        env["ARM_CLIENT_SECRET"] = value
    elif kind == "managed_identity":
        env |= {"DATABRICKS_AUTH_TYPE": "azure-msi", "ARM_USE_MSI": "true"}
        client = str(settings.get("managed identity client id") or "").strip()
        if client:
            env["ARM_CLIENT_ID"] = client
    else:
        env["DATABRICKS_AUTH_TYPE"] = "pat"
        value = secret.get("token")
        if not value:
            return (
                env,
                "The connection's personal access token is not set on this computer: set it on its card.",
            )
        env["DATABRICKS_TOKEN"] = value
    return env, None


# The variables the CLI reads that the app never passes through from the server's own environment: the
# sign-in is the chosen connection's alone.
CLEARED: tuple[str, ...] = (
    "DATABRICKS_HOST",
    "DATABRICKS_TOKEN",
    "DATABRICKS_CLIENT_ID",
    "DATABRICKS_CLIENT_SECRET",
    "DATABRICKS_AUTH_TYPE",
    "DATABRICKS_CONFIG_PROFILE",
    "DATABRICKS_ACCOUNT_ID",
    "ARM_CLIENT_ID",
    "ARM_CLIENT_SECRET",
    "ARM_TENANT_ID",
    "ARM_USE_MSI",
    "DATABRICKS_BUNDLE_TARGET",
)


def secret_names(env: Mapping[str, str]) -> list[str]:
    """The values an answer or a log must never hold (their names: the secrets' own)."""
    return [
        env[k] for k in ("DATABRICKS_TOKEN", "DATABRICKS_CLIENT_SECRET", "ARM_CLIENT_SECRET") if env.get(k)
    ]


def masked(text: str, secrets: Sequence[str]) -> str:
    """The CLI's output with every secret's value taken out (a long enough one: a short one would mask
    words)."""
    for value in secrets:
        if value and len(value) >= 6:
            text = text.replace(value, "••••")
    return text


# ===== 4. Act =====


def action_of(value: Any) -> str:
    if value not in ACTIONS:
        raise BundleError(f"The action is one of {', '.join(ACTIONS)}.")
    return str(value)


def argv(cli: str, action: str, target: str, resource: str | None = None) -> list[str]:
    """The CLI's command line for an action on a target. Run starts the job or pipeline and does not wait
    (--no-wait: its page on the workspace follows it); Deploy and Destroy skip the CLI's own question
    (--auto-approve: the app asked first, where it asks)."""
    action = action_of(action)
    base = [cli, "bundle", action, "--target", target]
    if action in ("validate", "summary"):
        return [*base, "--output", "json"]
    if action == "deploy":
        return [*base, "--auto-approve"]
    if action == "destroy":
        return [*base, "--auto-approve"]
    if not resource or not re.fullmatch(r"[A-Za-z0-9_.\-]+", resource):
        raise BundleError("Run names a job or pipeline of the bundle by its key: resource.")
    return [cli, "bundle", "run", resource, "--target", target, "--no-wait"]


def resource_of(bundle: Bundle, key: Any) -> Resource:
    for resource in bundle.resources:
        if resource.key == key or f"{resource.kind}.{resource.key}" == key:
            return resource
    runnable = [r.key for r in bundle.resources if r.kind in RUNNABLE]
    raise BundleError(f"{bundle.name} has no job or pipeline {key}: {', '.join(runnable) or 'none'}.")


def needs_allow(action: str, target: Target, who: str) -> bool:
    """The agent's every action waits for the user's Allow (Validate and Summary too: they sign in as the
    connection); the user's own Deploy to a production target and every Destroy are asked first."""
    if who == "agent":
        return True
    return action in ASKED_FIRST or (action == "deploy" and target.mode == "production")


def question(bundle: Bundle, action: str, target: Target, resource: str | None) -> str:
    what = ACTION_WORDS[action]
    where = f"the target {target.name}" + (f" ({target.mode})" if target.mode else "")
    host = bundle.host_of(target)
    on = f" on {host}" if host else ""
    if action == "destroy":
        return (
            f"Destroy {bundle.name} on {where}{on}? It removes the jobs, pipelines and files it deployed "
            "there."
        )
    if action == "run":
        return f"Run {resource} of {bundle.name} on {where}{on}?"
    return f"{what} {bundle.name} to {where}{on}?"


def _json_of(out: str) -> Any:
    start = out.find("{")
    if start < 0:
        return None
    try:
        return json.loads(out[start:])
    except ValueError:
        return None


_URL = re.compile(r"https://\S+")


def outcome(action: str, code: int, out: str, bundle: Bundle, target: Target) -> dict[str, Any]:
    """What the CLI said, in plain words: {ok, words, urls, resources?, problems?}."""
    what = ACTION_WORDS[action]
    found = _json_of(out) if action in ("validate", "summary") else None
    urls = sorted(set(u.rstrip(").,") for u in _URL.findall(out)))[:20]
    answer: dict[str, Any] = {"ok": code == 0, "urls": urls}
    if isinstance(found, Mapping):
        deployed = []
        for kind, items in _map(found.get("resources")).items():
            for key, item in _map(items).items():
                deployed.append(
                    {
                        "kind": kind,
                        "key": key,
                        "id": str(_map(item).get("id") or ""),
                        "url": str(_map(item).get("url") or ""),
                    }
                )
        if deployed:
            answer["resources"] = deployed
    if code == 0:
        said = {
            "validate": f"{bundle.name} is valid for {target.name}.",
            "deploy": f"Deployed {bundle.name} to {target.name}.",
            "run": f"Started on {target.name}" + (f": {urls[0]}" if urls else "."),
            "summary": f"{bundle.name} on {target.name}: {len(answer.get('resources', []))} resources "
            "deployed.",
            "destroy": f"Destroyed {bundle.name} on {target.name}.",
        }
        answer["words"] = said[action]
    else:
        first = next(
            (line.strip() for line in out.splitlines() if line.strip().lower().startswith("error")),
            next((line.strip() for line in reversed(out.splitlines()) if line.strip()), ""),
        )
        answer["words"] = (
            f"{what} of {bundle.name} on {target.name} failed: {first[:300] or f'exit code {code}'}"
        )
    return answer


def history_words(action: str, bundle: Bundle, target: Target, resource: str | None, ok: bool) -> str:
    """The project's history's line: the action, the bundle, the target, the outcome; never a secret."""
    what = {"deploy": "Deployed", "run": "Ran", "destroy": "Destroyed"}.get(action, ACTION_WORDS[action])
    thing = f"{resource} of {bundle.name}" if resource else bundle.name
    where = "to" if action == "deploy" else "on"
    return f"{what} {thing} {where} {target.name}" + ("" if ok else " (it failed)")


def cut(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + f"\n… {len(text) - MAX_OUTPUT} more characters cut"


# ===== 5. Install, and the starter =====

# The pinned release of the Databricks CLI (the owner's to move): Databricks' GitHub releases, one archive
# per system, checked against the release's own SHA256SUMS before it is unpacked.
RELEASE = "1.20.0"
RELEASES = "https://github.com/databricks/cli/releases/download"


def asset(system: str, machine: str, version: str = RELEASE) -> str:
    """The release's file for this computer: databricks_cli_<version>_<os>_<arch>.<zip | tar.gz>."""
    os_name = {"windows": "windows", "macos": "darwin", "linux": "linux"}.get(system)
    arch = {"x86_64": "amd64", "amd64": "amd64", "arm64": "arm64", "aarch64": "arm64"}.get(machine.lower())
    if os_name is None or arch is None:
        raise BundleError(
            f"The Databricks CLI has no release for {system} on {machine}: install it yourself."
        )
    ending = "zip" if os_name == "windows" else "tar.gz"
    return f"databricks_cli_{version}_{os_name}_{arch}.{ending}"


def sums_file(version: str = RELEASE) -> str:
    return f"databricks_cli_{version}_SHA256SUMS"


def url_of(name: str, version: str = RELEASE) -> str:
    return f"{RELEASES}/v{version}/{name}"


def checksum_in(sums: str, name: str) -> str | None:
    """The file's sha256 in a SHA256SUMS text (`<hex>  <name>` lines)."""
    for line in sums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            return parts[0]
    return None


def version_of(output: str) -> str | None:
    found = re.search(r"v?(\d+\.\d+\.\d+)", output or "")
    return found.group(1) if found else None


_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_\-]{0,63}")


def bundle_name(name: Any) -> str:
    """A new bundle's name (its folder's too): letters, digits, _ and -, starting with a letter."""
    text = str(name or "").strip()
    if text.lower().endswith(".yml"):
        text = text[:-4]
    if not _NAME.fullmatch(text):
        raise BundleError(
            f"{text!r} is not a bundle's name: letters, digits, _ and -, starting with a letter."
        )
    return text


def starter(name: str, host: str = "") -> str:
    """A minimal valid databricks.yml: the bundle's name, one job running one SQL file on a SQL warehouse,
    and two targets: dev (development, the default) and prod (production). Placeholders are words to
    change."""
    workspace = host or "adb-1234567890.12.azuredatabricks.net"
    return f"""# A Databricks Asset Bundle: Validate, Deploy and Run it from the Workbench.
bundle:
  name: {name}

resources:
  jobs:
    {name}_job:
      name: {name}_job
      tasks:
        - task_key: run_sql
          sql_task:
            warehouse_id: my_warehouse_id
            file:
              path: ./src/query.sql

targets:
  dev:
    mode: development
    default: true
    workspace:
      host: https://{workspace}

  prod:
    mode: production
    workspace:
      host: https://{workspace}
"""
