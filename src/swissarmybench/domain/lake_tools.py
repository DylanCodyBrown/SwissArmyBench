# ruff: noqa: E501 (the tools are code as text, written as they run; their lines are their own)
"""What the app asks of a lake connection to model its Delta tables and browse it (the owner, 2027-01-01),
as text run after the connection's own code, in its child process, with its sign-in (server/blade_runner.py's
mode "lake"). It reaches only what every lake connection's code has had since it was first made (its `store`:
walk, get, url; `source` and `duck` to read a table), so a connection saved long ago answers it too.

    lake_tool(conn, {"op": "state", "path"})            the Delta table at a path as its log says it is now
    lake_tool(conn, {"op": "check", "path", "checks"})  how many rows break each check (a DuckDB condition)
    lake_tool(conn, {"op": "commit", "path", "version", "lines"})
                                                        the next version of the log written, only if no other
                                                        writer wrote it first (a folder here: a hard link; Azure
                                                        Data Lake Storage and OneLake: a rename that refuses an
                                                        existing name; S3: looked for just before, then written)
    lake_tool(conn, {"op": "list", "path"})             the folders under a path, each saying whether it is a
                                                        Delta table
    lake_tool(conn, {"op": "find", "path", "depth", "limit"})
                                                        every folder holding a _delta_log under a path, to a
                                                        depth: its path, last version and commit time, columns,
                                                        the size of its files where the listing gives it

Every message has its signatures and tokens taken out (the connection's `hidden`). Pure text: no I/O here.
"""

from __future__ import annotations

MAX_DEPTH: int = 10  # folders below the place Browse lakes looks into
MAX_FOUND: int = 500  # Delta tables one look lists
DETAILED: int = 60  # of them, those whose log is read for its columns and last commit

TOOLS: str = (
    f"\n_FIND_MOST, _DETAILED = {MAX_FOUND}, {DETAILED}\n"  # noqa: S608 (code as text: its names are quoted)
    + r'''

import json as _json
import os as _os
import re as _re
import urllib.error as _urlerror
import urllib.parse as _urlparse
import urllib.request as _urlrequest
import uuid as _uuid


def _clean(path):
    return "/".join(p for p in str(path or "").replace("\\", "/").split("/") if p and p != ".")


def _under(path, name):
    return "/".join(p for p in (_clean(path), name) if p)


def _listed(store, path, depth):
    """The listing under a path ([] when there is nothing there: Azure's PathNotFound, a folder not made)."""
    try:
        return store.walk(_clean(path), depth)
    except LakeError as error:
        if _re.search(r"PathNotFound|does not exist|404", str(error)):
            return []
        raise


def _normal(meta):
    """metaData as the log holds it (a checkpoint's maps come back as lists of pairs)."""
    meta = dict(meta or {})
    for key in ("configuration",):
        value = meta.get(key)
        meta[key] = dict(value) if isinstance(value, list) else dict(value or {})
    fmt = dict(meta.get("format") or {"provider": "parquet"})
    options = fmt.get("options")
    fmt["options"] = dict(options) if isinstance(options, list) else dict(options or {})
    meta["format"] = fmt
    meta["partitionColumns"] = list(meta.get("partitionColumns") or [])
    return meta


def _state(store, path):
    path = _clean(path)
    entries = _listed(store, _under(path, "_delta_log"), 0)
    names = [e["path"].rsplit("/", 1)[-1] for e in entries]
    if not any(_re.fullmatch(r"\d{20}\.(json|checkpoint\.parquet)", n) for n in names):
        here = [e for e in _listed(store, path, 0) if not e["path"].rstrip("/").endswith("_delta_log")]
        return {"exists": False, "has_files": bool(here)}
    log = DeltaLog(store, path, entries)
    protocol, meta, stamp = None, None, None
    for version in sorted(log.commits, reverse=True):
        for action in log._lines(version):
            if "protocol" in action and protocol is None:
                protocol = action["protocol"]
            if "metaData" in action and meta is None:
                meta = action["metaData"]
            if "commitInfo" in action and stamp is None:
                stamp = action["commitInfo"].get("timestamp")
        if protocol is not None and meta is not None:
            break
        if version - 1 not in log.commits:
            break
    if protocol is None or meta is None:
        oldest = min(log.commits) if log.commits else log.latest + 1
        at = max((v for v in log.checkpoints if v <= oldest or not log.commits), default=None)
        if at is None:
            raise LakeError(f"{path}'s log has no schema or protocol from its first version on: it cannot be changed here.")
        for row in log._checkpoint(at):
            if row.get("protocol") and protocol is None:
                protocol = row["protocol"]
            if row.get("metaData") and meta is None:
                meta = row["metaData"]
    if stamp is None and log.latest in log.commits:
        stamp = log.commits[log.latest].get("modified", 0) * 1000
    return {"exists": True, "version": log.latest, "protocol": dict(protocol or {}), "metadata": _normal(meta),
            "timestamp": stamp}


def _table_of(path):
    path = _clean(path)
    schema, _, name = path.rpartition("/")
    return {"schema": schema, "table": name or "table", "kind": "delta", "format": "delta", "path": path,
            "files": [], "size": 0, "partitions": [], "version": None, "when": None}


def _check(conn, path, checks):
    found, _ = conn.source(_table_of(path))
    duck = conn.duck()
    counts = {}
    try:
        total = int(duck.execute(f"SELECT count(*) FROM {found}").fetchall()[0][0])
        for check in checks or []:
            counts[str(check["name"])] = int(duck.execute(f"SELECT count(*) FROM {found} WHERE {check['where']}").fetchall()[0][0])
    except Exception as error:
        raise LakeError(f"The lake could not check {path}: {hidden(error).splitlines()[0][:300]}") from None
    return {"rows": total, "counts": counts}


class _Taken(Exception):
    """Another writer wrote that version first."""


def _azure_call(store, method, path, query="", data=b"", headers=None):
    address = store._address(path, query)
    request = _urlrequest.Request(address, data if method != "GET" else None, {**store.headers(), **(headers or {})}, method=method)
    try:
        with _urlrequest.urlopen(request, timeout=120) as answer:
            return answer.status
    except _urlerror.HTTPError as refused:
        if refused.code in (409, 412):
            raise _Taken() from None
        said = refused.read().decode("utf-8", "replace")[:300]
        raise LakeError(hidden(f"{method} {path} was refused ({refused.code}): {said}")) from None


def _put_new(store, relative, text):
    """`text` written at `relative` (below the place) only if nothing is there yet."""
    data = text.encode("utf-8")
    if isinstance(store, LocalStore):
        target = store.url(relative)
        _os.makedirs(_os.path.dirname(target), exist_ok=True)
        partial = f"{target}.{_uuid.uuid4().hex}.sab-writing"
        with open(partial, "wb") as file:
            file.write(data)
            file.flush()
            _os.fsync(file.fileno())
        try:
            _os.link(partial, target)  # refuses a name that is there: no other writer is overwritten
        except FileExistsError:
            raise _Taken() from None
        except OSError:  # a file system with no hard links: create it only if absent
            try:
                handle = _os.open(target, _os.O_CREAT | _os.O_EXCL | _os.O_WRONLY)
            except FileExistsError:
                raise _Taken() from None
            with _os.fdopen(handle, "wb") as file:
                file.write(data)
        finally:
            _os.remove(partial)
        return "a new name, refused if taken"
    if isinstance(store, AzureStore):
        full = store._full(relative)
        folder, _, name = full.rpartition("/")
        partial = f"{folder}/.sab-{_uuid.uuid4().hex}-{name}"
        _azure_call(store, "PUT", partial, "resource=file", b"")
        _azure_call(store, "PATCH", partial, "action=append&position=0", data, {"Content-Type": "application/octet-stream"})
        _azure_call(store, "PATCH", partial, f"action=flush&position={len(data)}", b"")
        source = "/" + _urlparse.quote(f"{store.filesystem}/{partial}") + (f"?{store.sas}" if store.sas else "")
        try:
            _azure_call(store, "PUT", full, "mode=legacy", b"", {"x-ms-rename-source": source, "If-None-Match": "*"})
        except _Taken:
            _azure_call(store, "DELETE", partial)
            raise
        return "a rename that refuses a name that is there"
    url = store.url(relative)
    duck = store.duck() if hasattr(store, "duck") else None
    if duck is None:
        raise LakeError("This lake's store cannot be written here.")
    folder = url.rsplit("/", 1)[0]
    if url in {str(r[0]) for r in duck.execute("SELECT file FROM glob(?)", [f"{folder}/*"]).fetchall()}:
        raise _Taken()
    lines = text.rstrip("\n").split("\n")
    duck.execute(
        "COPY (SELECT line FROM (SELECT unnest(?) AS line, generate_subscripts(?, 1) AS i) ORDER BY i) "
        f"TO {quoted(url)} (FORMAT csv, HEADER false, QUOTE '', ESCAPE '', DELIMITER E'\\x1f')",
        [lines, lines],
    )
    return "looked for just before it was written (S3 cannot refuse a second writer here)"


def _commit(store, path, version, lines):
    path = _clean(path)
    now = _state(store, path)
    latest = now["version"] if now["exists"] else -1
    if latest != int(version) - 1:
        raise LakeError(f"{path} is at version {latest} now, not {int(version) - 1}: another writer changed it. Look again (Dry run) before applying.")
    name = _under(path, f"_delta_log/{int(version):020d}.json")
    try:
        how = _put_new(store, name, "\n".join(lines) + "\n")
    except _Taken:
        raise LakeError(f"Another writer wrote version {int(version)} of {path} first: nothing was written. Look again (Dry run) before applying.") from None
    return {"version": int(version), "path": path, "written": name, "how": how}


def _folders(store, path):
    path = _clean(path)
    entries = _listed(store, path, 1)
    dirs = {e["path"] for e in entries if e["dir"]}
    base = f"{path}/" if path else ""
    out = []
    for d in sorted(dirs):
        rest = d[len(base):] if d.startswith(base) else d
        if "/" in rest or rest in ("", "_delta_log"):
            continue
        out.append({"path": d, "name": rest, "delta": f"{d}/_delta_log" in dirs})
    return {"path": path, "delta": f"{base}_delta_log" in dirs, "folders": out}


def _find(store, path, depth, most):
    path = _clean(path)
    depth, most = max(0, min(int(depth), 10)), max(1, min(int(most), _FIND_MOST))
    entries = _listed(store, path, depth + 1)
    dirs = {e["path"] for e in entries if e["dir"]}
    logs = sorted(d[: -len("/_delta_log")] if d.endswith("/_delta_log") else "" for d in dirs
                  if d == "_delta_log" or d.endswith("/_delta_log"))
    if path and (f"{path}/_delta_log" in dirs):
        logs = [path] + [t for t in logs if t != path]
    found = []
    for t in logs:
        if any(t != o and t.startswith(o + "/") for o in found) or (path and not (t == path or t.startswith(path + "/"))):
            continue
        found.append(t)
    truncated = len(found) > most
    tables = []
    for n, t in enumerate(found[:most]):
        inside = [e for e in entries if not e["dir"] and e["path"].startswith(t + "/")
                  and "/_delta_log/" not in "/" + e["path"][len(t):]]
        sizes = [e["size"] for e in inside]
        row = {"path": t, "name": t.rsplit("/", 1)[-1], "folder": t.rpartition("/")[0],
               "size": sum(sizes) if any(sizes) else None, "files": len(inside)}
        if n < _DETAILED:
            try:
                state = _state(store, t)
                fields = _json.loads(state["metadata"].get("schemaString") or "{}").get("fields") or []
                row |= {"version": state["version"], "timestamp": state["timestamp"], "columns": len(fields),
                        "partitions": state["metadata"].get("partitionColumns") or []}
            except Exception as error:
                row["problem"] = hidden(error).splitlines()[0][:200]
        tables.append(row)
    return {"path": path, "depth": depth, "tables": tables, "truncated": truncated, "looked": len(entries)}


def lake_tool(conn, request):
    op = str(request.get("op") or "")
    store = conn.store
    if op == "state":
        return _state(store, request.get("path"))
    if op == "check":
        return _check(conn, request.get("path"), request.get("checks"))
    if op == "commit":
        answer = _commit(store, request.get("path"), request["version"], list(request.get("lines") or []))
        conn.found, conn._logs = None, {}
        return answer
    if op == "list":
        return _folders(store, request.get("path"))
    if op == "find":
        return _find(store, request.get("path"), request.get("depth", 6), request.get("limit", 200))
    raise LakeError(f"A lake answers state, check, commit, list or find, not {op!r}.")
'''
)
