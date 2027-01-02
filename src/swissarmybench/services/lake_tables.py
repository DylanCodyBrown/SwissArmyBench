"""Delta tables modeled and lakes browsed (the owner, 2027-01-01: "build in support to help with managing
... s3 deltalakes and azure gen2 lakes"), on a lake connection (Delta Lake, Data Lake, OneLake), with its own
sign-in in its own child process (BladeService.lake: the connection's slots, the Connections page's count):

  state     the Delta table at a path as its log says it is, as a design the form starts from
  plan      the dry run: a design against the table as it is now (domain/delta_tables.py), the rows the
            lake counts first (a new NOT NULL, a CHECK constraint), every change and refusal in words;
            nothing is written
  apply     the same plan made again and, when it is ready, its one commit written as the next version of
            the log, only if no other writer wrote it first; the agent's on the user's Allow
  browse    list: the folders under a path; find: every Delta table under it, to a depth (off the loop in the
            child; Cancel stops it)
  add       the chosen Delta tables written into the connection's code (domain/lake_browse.py): it lists them
            from then on

Nothing is kept: every look asks the lake again. The audit says what was done, by path and count only.
"""

from __future__ import annotations

import asyncio
import datetime
import time
import uuid
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol

from swissarmybench.domain import delta_tables as rules
from swissarmybench.domain import lake_browse, lake_tools
from swissarmybench.domain.blades import Blade
from swissarmybench.services.background import keep
from swissarmybench.services.ports import Approvals
from swissarmybench.services.workspace import Conflict, NotFound, Refused, Workspace

CANCELLED = "Cancelled: the look stopped, and nothing was added."


class LakeBlades(Protocol):
    """The saved connections and their runs (services/blades.py BladeService)."""

    def get(self, name: str) -> Blade: ...

    def code(self, name: str) -> dict[str, Any]: ...

    async def update(self, name: str, body: Any, who: str = "user") -> dict[str, Any]: ...

    async def lake(self, blade: Blade, tools: str, request: Mapping[str, Any]) -> dict[str, Any]: ...


class LakeTables:
    def __init__(
        self,
        ws: Workspace,
        blades: LakeBlades,
        approvals: Approvals,
        forget: Callable[[str], Awaitable[None]] | None = None,
        reload: Callable[[str], Any] | None = None,
        clock: Callable[[], float] = time.time,
        new_id: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        self.ws = ws
        self._blades = blades
        self._approvals = approvals
        self._forget = forget  # a connection's warm worker and kept listing dropped (its tables changed)
        self._reload = reload  # its tables read again in the background (services/catalog_loading.py load)
        self._clock = clock
        self._new_id = new_id
        self._looks: dict[str, asyncio.Task[dict[str, Any]]] = {}
        self._stopped: set[str] = set()

    async def _changed(self, name: str) -> None:
        """Its tables changed: its warm worker closed, its tables read again behind the answer."""
        if self._forget is not None:
            await self._forget(name)
        if self._reload is not None:
            try:
                self._reload(name)
            except Exception:  # noqa: S110 (a courtesy: Refresh still reads them)
                pass

    # ===== the connection and its lake =====

    def _lake(self, name: Any) -> Blade:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Name the lake connection.")
        try:
            blade = self._blades.get(name)
        except KeyError:
            raise NotFound(f"There is no connection named {name}.") from None
        if not lake_browse.browsable(blade.dialect):
            raise Refused(
                f"{blade.name} is not a lake connection: Delta tables are made and browsed on a Delta Lake, "
                "Data Lake or OneLake connection.",
                where=blade.name,
            )
        return blade

    async def _ask(self, blade: Blade, request: dict[str, Any]) -> dict[str, Any]:
        try:
            return await self._blades.lake(blade, lake_tools.TOOLS, request)
        except (asyncio.CancelledError, NotFound, Refused, Conflict):
            raise
        except Exception as error:  # the lake's own refusal, or its sign-in's: its sentence
            said = str(error)
            if "another writer" in said.lower():
                raise Conflict(said, where=blade.name) from None
            raise Refused(said, where=blade.name) from None

    @staticmethod
    def _path(body: Any) -> str:
        path = lake_browse.clean((body or {}).get("path") if isinstance(body, Mapping) else "")
        if not path:
            raise ValueError("Name the table's folder below the connection's place (sales/orders).")
        return path

    # ===== model the tables =====

    async def state(self, name: str, body: Any, who: str = "user") -> dict[str, Any]:
        """The Delta table at `path` as it is, as a design ({"exists": false} where there is none yet: with
        `from_table`, that open table's columns as the design to start from)."""
        blade, path = self._lake(name), self._path(body)
        start = self._from_table((body or {}).get("from_table") if isinstance(body, Mapping) else None)
        found = await self._ask(blade, {"op": "state", "path": path})
        table = rules.table_from(found)
        if table is None:
            more = {"design": start} if start else {}
            return {"path": path, "exists": False, "has_files": bool(found.get("has_files"))} | more
        readers, writers = table.features()
        return {
            "path": path,
            "exists": True,
            "version": table.version,
            "design": rules.design_of(table).to_json(),
            "protocol": {
                "reader": int(table.protocol.get("minReaderVersion") or 1),
                "writer": int(table.protocol.get("minWriterVersion") or 1),
                "features": sorted(readers | writers),
            },
        }

    def _from_table(self, table: Any) -> dict[str, Any] | None:
        """An open table's columns as a design to start a new Delta table from (its types in DuckDB's words;
        one Delta does not hold is said by the dry run)."""
        if not isinstance(table, str) or not table.strip():
            return None
        info = self.ws.store.get(table.strip())
        if info is None:
            raise NotFound(f"There is no open table named {table}.")
        columns = [{"name": c.name, "type": c.type, "nullable": True} for c in info.columns]
        return {"columns": columns, "partitions": [], "constraints": [], "from_table": info.name}

    async def _planned(self, blade: Blade, path: str, body: Any) -> tuple[rules.Plan, dict[str, Any]]:
        design = rules.design_from((body or {}).get("design") if isinstance(body, Mapping) else None)
        found = await self._ask(blade, {"op": "state", "path": path})
        table = rules.table_from(found)
        made = rules.plan(
            path,
            table,
            design,
            now_ms=int(self._clock() * 1000),
            table_id=self._new_id(),
            has_files=bool(found.get("has_files")),
        )
        counted: dict[str, Any] = {}
        if made.checks and not made.refused and table is not None:
            asked = [{"name": c["name"], "where": c["where"]} for c in made.checks]
            try:
                counted = await self._ask(blade, {"op": "check", "path": path, "checks": asked})
            except Refused as error:
                made.refused.append(f"The lake could not check the rows first: {error}")
            for check in made.checks:
                n = int((counted.get("counts") or {}).get(check["name"], 0))
                if n:
                    rows = f"{n:,} row{'' if n == 1 else 's'} of {counted.get('rows', 0):,}"
                    made.refused.append(
                        f"{rows} are {check['words']}: change those rows first, or leave it out of the design"
                    )
        return made, counted

    async def plan(self, name: str, body: Any, who: str = "user") -> dict[str, Any]:
        """The dry run: what the design would change at `path`, in words. Nothing is written."""
        blade, path = self._lake(name), self._path(body)
        made, counted = await self._planned(blade, path, body)
        self.ws.audit.write(who, "delta_plan", blade.name, path=path, ready=made.ready)
        return made.to_json() | ({"rows": counted["rows"]} if "rows" in counted else {})

    async def apply(self, name: str, body: Any, who: str = "user") -> dict[str, Any]:
        """The plan made again and, when ready, written as the log's next version (the agent's on Allow)."""
        blade, path = self._lake(name), self._path(body)
        made, _ = await self._planned(blade, path, body)
        if made.refused:
            raise Refused(rules.summary(made) + " " + " ".join(made.refused), where=blade.name)
        if not made.actions:
            return made.to_json() | {"applied": False}
        await self._approvals.allowed(
            who,
            subject=blade.name,
            action="change_delta_table",
            detail=f"{rules.summary(made)} ({blade.name}): " + "; ".join(made.changes),
            otherwise=f"nothing was written to {path}",
        )
        written = await self._ask(
            blade,
            {"op": "commit", "path": path, "version": made.version, "lines": rules.lines_of(made.actions)},
        )
        self.ws.audit.write(
            who, "delta_apply", blade.name, path=path, version=made.version, changes=len(made.changes)
        )
        await self._changed(blade.name)
        await self.ws.live.broadcast({"type": "lake_changed", "connection": blade.name, "path": path})
        return made.to_json() | {"applied": True, "how": written.get("how", "")}

    # ===== browse the lake =====

    async def browse(self, name: str, body: Any, who: str = "user") -> dict[str, Any]:
        """`action` list (the folders under `path`) or find (every Delta table under it, to `depth`, at most
        `limit`), each found table saying whether the connection lists it already."""
        blade = self._lake(name)
        asked = body if isinstance(body, Mapping) else {}
        action = str(asked.get("action") or "find")
        path = lake_browse.clean(asked.get("path"))
        if action == "list":
            return await self._ask(blade, {"op": "list", "path": path})
        if action != "find":
            raise ValueError("Browse lakes lists a path's folders (list) or finds its Delta tables (find).")
        depth = _number(asked.get("depth"), 6, 0, lake_tools.MAX_DEPTH)
        limit = _number(asked.get("limit"), 200, 1, lake_tools.MAX_FOUND)
        key = blade.name.casefold()
        if key in self._looks:
            raise Conflict(f"A look through {blade.name} is running already: wait for it, or Cancel it.")
        self._stopped.discard(key)
        request = {"op": "find", "path": path, "depth": depth, "limit": limit}
        task = keep(self._ask(blade, request), f"Browse lakes: {blade.name}")
        self._looks[key] = task
        try:
            found = await task
        except asyncio.CancelledError:
            if key not in self._stopped:
                raise
            return {"path": path, "cancelled": True, "tables": [], "words": CANCELLED}
        finally:
            self._looks.pop(key, None)
        added = lake_browse.added_in(self._blades.code(blade.name).get("code") or "")
        now = datetime.datetime.fromtimestamp(self._clock(), datetime.UTC)
        rows = lake_browse.rows(found, added, [], now)
        self.ws.audit.write(who, "lake_browse", blade.name, path=path, found=len(rows))
        return {
            "path": path,
            "depth": depth,
            "tables": rows,
            "truncated": bool(found.get("truncated")),
            "words": lake_browse.found_words(found, len(rows)),
        }

    def cancel(self, name: str) -> dict[str, Any]:
        """The running look through a connection stopped (its child process ends)."""
        key = str(name or "").casefold()
        task = self._looks.get(key)
        if task is None:
            return {"cancelled": False, "words": "No look is running."}
        self._stopped.add(key)
        task.cancel()
        return {"cancelled": True, "words": CANCELLED}

    async def add(self, name: str, body: Any, who: str = "user") -> dict[str, Any]:
        """The chosen Delta tables (`paths`) written into the connection's code, with the ones it had."""
        blade = self._lake(name)
        paths = (body or {}).get("paths") if isinstance(body, Mapping) else None
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
            raise ValueError('Send the Delta tables to add: {"paths": ["sales/orders", ...]}.')
        looked = self._blades.code(blade.name)
        try:
            code, new = lake_browse.with_added(str(looked.get("code") or ""), paths)
        except lake_browse.BrowseError as error:
            raise ValueError(str(error)) from None
        if not new:
            return {
                "added": [],
                "tables": lake_browse.added_in(code),
                "words": f"{blade.name} lists them already.",
            }
        await self._blades.update(blade.name, {"code": code, "stamp": looked.get("stamp")}, who)
        await self._changed(blade.name)
        self.ws.audit.write(who, "lake_add_tables", blade.name, added=len(new))
        n = len(new)
        return {
            "added": new,
            "tables": lake_browse.added_in(code),
            "words": f"{n} Delta table{'' if n == 1 else 's'} added to {blade.name}: its tables read again.",
        }


def _number(value: Any, default: int, low: int, high: int) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise ValueError("A depth or a limit is a whole number.")
    try:
        number = int(value)
    except ValueError:
        raise ValueError("A depth or a limit is a whole number.") from None
    return max(low, min(high, number))
