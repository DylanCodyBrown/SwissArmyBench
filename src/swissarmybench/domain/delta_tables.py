# ruff: noqa: E501 (the plan's sentences are whole, one to a line)
"""Delta tables modeled (the owner, 2027-01-01: "Create and change Delta tables from the ERD: columns, types,
partitions, constraints, schema changes shown as a dry run first").

A design is what the table should be: its columns (a name, a type in DuckDB's words or Delta's, whether it may
be empty, a comment, and `was`, its name before a rename), its partition columns and its CHECK constraints. The
plan compares it with the table as its Delta log says it is now (none: a new table) and gives, in plain words,
each change, each refusal, the rows the lake must check first, and the one commit that makes it: the Delta log's
JSON actions (commitInfo, protocol when it must rise, metaData), written by the connection's own code as the
next version, only if no other writer got there first (domain/lake_tools.py).

What the Delta protocol lets a metadata-only commit do, and so what this allows (PROTOCOL.md, the type-widening
RFC; nothing is rewritten, no data file is touched):

  create          columns, partition columns (not every column), NOT NULL, CHECK constraints, column mapping
  add a column    it may be empty (Delta cannot fill one that may not be)
  widen a type    byte -> short -> integer -> long; float -> double; byte, short or integer -> double; date ->
                  timestamp without time zone; a decimal's precision and scale up by k1 >= k2 >= 0, an integer
                  into a decimal wide enough: only with Delta's type widening turned on (reader 3, writer 7)
  rename, drop    only with column mapping (name or id mode), turned on here when asked (reader 2, writer 5)
  NOT NULL        dropped freely; set on a column that had none only when the lake counts no empty value in it
  CHECK           added once the lake counts no row breaking it; dropped freely
  refused         a narrowing or other type change, a change of partition columns, a column added NOT NULL,
                  a rename or drop without column mapping, a table using a writer feature this app does not know

Pure: standard library and sqlglot only; no I/O, no clock (the caller gives the time and the new table's id).
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import sqlglot
from sqlglot import exp

ENGINE = "Swiss Army Bench"
MAX_COLUMNS = 1_000
NAMESPACE = uuid.UUID("6f1c9a52-3e1d-4b8e-9d55-5a2b0c7e9d10")  # column mapping's physical names, made here

# A DuckDB type's words (and their other spellings) -> Delta's primitive type.
_FROM_DUCKDB: dict[str, str] = {
    "BIGINT": "long", "INT8": "long", "LONG": "long",
    "INTEGER": "integer", "INT": "integer", "INT4": "integer",
    "SMALLINT": "short", "INT2": "short", "SHORT": "short",
    "TINYINT": "byte", "INT1": "byte", "BYTE": "byte",
    "DOUBLE": "double", "FLOAT8": "double",
    "FLOAT": "float", "REAL": "float", "FLOAT4": "float",
    "BOOLEAN": "boolean", "BOOL": "boolean",
    "VARCHAR": "string", "TEXT": "string", "STRING": "string", "CHAR": "string",
    "BLOB": "binary", "BYTEA": "binary", "BINARY": "binary",
    "DATE": "date",
    "TIMESTAMP": "timestamp_ntz", "DATETIME": "timestamp_ntz", "TIMESTAMP_NTZ": "timestamp_ntz",
    "TIMESTAMP WITH TIME ZONE": "timestamp", "TIMESTAMPTZ": "timestamp",
}  # fmt: skip
_TO_DUCKDB: dict[str, str] = {
    "long": "BIGINT", "integer": "INTEGER", "short": "SMALLINT", "byte": "TINYINT", "double": "DOUBLE",
    "float": "FLOAT", "boolean": "BOOLEAN", "string": "VARCHAR", "binary": "BLOB", "date": "DATE",
    "timestamp_ntz": "TIMESTAMP", "timestamp": "TIMESTAMP WITH TIME ZONE",
}  # fmt: skip
_DECIMAL = re.compile(r"(?:decimal|numeric)\s*\(\s*(\d+)\s*(?:,\s*(\d+)\s*)?\)", re.IGNORECASE)
_INTEGERS = ("byte", "short", "integer", "long")
_DIGITS = {"byte": 10, "short": 10, "integer": 10, "long": 20}  # digits before the point it widens into
# Features a metadata-only commit honours (it writes no data file, so a data writer's duties do not arise).
KNOWN_FEATURES = frozenset({
    "appendOnly", "invariants", "checkConstraints", "changeDataFeed", "generatedColumns", "columnMapping",
    "identityColumns", "deletionVectors", "timestampNtz", "typeWidening", "typeWidening-preview",
    "domainMetadata", "v2Checkpoint", "vacuumProtocolCheck", "rowTracking", "clustering",
})  # fmt: skip
# What a legacy writer version implies, as table features (PROTOCOL.md's table).
_LEGACY_WRITER = {
    2: ("appendOnly", "invariants"),
    3: ("checkConstraints",),
    4: ("changeDataFeed", "generatedColumns"),
    5: ("columnMapping",),
    6: ("identityColumns",),
}


class DesignError(ValueError):
    """A design that cannot be read: one sentence naming what to change."""


# ===== types =====


def delta_type(text: Any) -> str:
    """A type in DuckDB's words or Delta's as Delta's: BIGINT -> long, DECIMAL(18,2) -> decimal(18,2)."""
    said = " ".join(str(text or "").split())
    if not said:
        raise DesignError("Give each column a type (BIGINT, VARCHAR, DECIMAL(18,2), DATE...).")
    found = _DECIMAL.fullmatch(said)
    if found:
        precision, scale = int(found.group(1)), int(found.group(2) or 0)
        if not 1 <= precision <= 38 or scale > precision:
            raise DesignError(f"{said}: a decimal has a precision of 1 to 38 and a scale no larger.")
        return f"decimal({precision},{scale})"
    if said.lower() in _TO_DUCKDB:
        return said.lower()
    if said.upper() in _FROM_DUCKDB:
        return _FROM_DUCKDB[said.upper()]
    raise DesignError(
        f"{said} is not a type a Delta table holds: use a number, text, true or false, a date, a time, a "
        "decimal or bytes (BIGINT, INTEGER, DOUBLE, DECIMAL(18,2), VARCHAR, BOOLEAN, DATE, TIMESTAMP, BLOB)."
    )


def duckdb_type(delta: Any) -> str:
    """A Delta type in DuckDB's words (a struct, list or map by its own name)."""
    if isinstance(delta, dict):
        return str(delta.get("type", "struct")).upper()
    text = str(delta)
    found = _DECIMAL.fullmatch(text)
    if found:
        return f"DECIMAL({found.group(1)},{found.group(2) or 0})"
    return _TO_DUCKDB.get(text, text.upper())


def _decimal(kind: str) -> tuple[int, int] | None:
    found = _DECIMAL.fullmatch(kind)
    return (int(found.group(1)), int(found.group(2) or 0)) if found else None


def widens(before: str, after: str) -> bool:
    """Whether Delta's type widening takes `before` to `after` (the type-widening RFC's list)."""
    if before == after:
        return False
    if before in _INTEGERS and after in _INTEGERS:
        return _INTEGERS.index(after) > _INTEGERS.index(before)
    if after == "double" and before in ("float", "byte", "short", "integer"):
        return True
    if (before, after) == ("date", "timestamp_ntz"):
        return True
    wide = _decimal(after)
    if wide is None:
        return False
    narrow = _decimal(before)
    if narrow is not None:
        grow, scale = wide[0] - narrow[0], wide[1] - narrow[1]
        return grow >= scale >= 0 and (grow, scale) != (0, 0)
    if before in _DIGITS:  # an integer into a decimal with room for its digits
        return wide[0] - wide[1] >= _DIGITS[before]
    return False


# ===== the design =====


@dataclass(frozen=True)
class Column:
    name: str
    type: str  # Delta's: long, string, decimal(18,2)...
    nullable: bool = True
    comment: str = ""
    was: str = ""  # its name before, for a rename


@dataclass(frozen=True)
class Design:
    columns: tuple[Column, ...]
    partitions: tuple[str, ...] = ()
    constraints: tuple[tuple[str, str], ...] = ()  # (name, a SQL condition)
    column_mapping: bool = False  # turn column mapping on (rename and drop without rewriting)
    type_widening: bool = False  # turn Delta's type widening on (needed to widen a type)

    def to_json(self) -> dict[str, Any]:
        return {
            "columns": [
                {"name": c.name, "type": duckdb_type(c.type), "nullable": c.nullable, "comment": c.comment}
                | ({"was": c.was} if c.was else {})
                for c in self.columns
            ],
            "partitions": list(self.partitions),
            "constraints": [{"name": n, "check": e} for n, e in self.constraints],
            "column_mapping": self.column_mapping,
            "type_widening": self.type_widening,
        }


def _text(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DesignError(f"Give {what} a name.")
    return value.strip()


def design_from(body: Any) -> Design:
    """A design from its JSON ({"columns": [{"name", "type", "nullable"?, "comment"?, "was"?}], "partitions"?,
    "constraints"?: [{"name", "check"}], "column_mapping"?, "type_widening"?}), checked."""
    if not isinstance(body, Mapping):
        raise DesignError('Send the design: {"columns": [{"name": "order_id", "type": "BIGINT"}], ...}.')
    raw = body.get("columns")
    if not isinstance(raw, list) or not raw:
        raise DesignError("A Delta table needs at least one column.")
    if len(raw) > MAX_COLUMNS:
        raise DesignError(f"A design holds at most {MAX_COLUMNS:,} columns.")
    columns: list[Column] = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise DesignError('Each column is {"name", "type"}.')
        name = _text(item.get("name"), "each column")
        columns.append(
            Column(
                name,
                delta_type(item.get("type")),
                item.get("nullable", True) is not False,
                str(item.get("comment") or "").strip(),
                str(item.get("was") or "").strip(),
            )
        )
    _unique([c.name for c in columns], "column")
    by_name = {c.name.casefold(): c.name for c in columns}
    partitions = tuple(by_name.get(str(p).casefold(), str(p)) for p in body.get("partitions") or [])
    for p in partitions:
        if p.casefold() not in by_name:
            raise DesignError(f"{p} is a partition column but not a column of the table.")
    _unique(list(partitions), "partition column")
    if partitions and len(partitions) == len(columns):
        raise DesignError("Every column cannot be a partition column: leave at least one to hold the data.")
    constraints: list[tuple[str, str]] = []
    for item in body.get("constraints") or []:
        if not isinstance(item, Mapping):
            raise DesignError('Each constraint is {"name", "check"}.')
        name = _text(item.get("name"), "each constraint")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise DesignError(f"{name}: a constraint's name is letters, digits and underscores.")
        constraints.append((name, check_expression(str(item.get("check") or ""), [c.name for c in columns])))
    _unique([n for n, _ in constraints], "constraint")
    return Design(
        tuple(columns),
        partitions,
        tuple(constraints),
        body.get("column_mapping") is True,
        body.get("type_widening") is True,
    )


def _unique(names: Sequence[str], what: str) -> None:
    seen: set[str] = set()
    for n in names:
        if n.casefold() in seen:
            raise DesignError(f"Two {what}s are named {n} (Delta does not tell letters' case apart).")
        seen.add(n.casefold())


def check_expression(text: str, columns: Sequence[str]) -> str:
    """A CHECK constraint's condition, read as Spark SQL (Delta's own): one expression, its columns the
    table's, no query inside."""
    said = " ".join(text.split())
    if not said:
        raise DesignError("Give each constraint its condition (amount >= 0).")
    try:
        tree = sqlglot.parse_one(said, read="spark")
    except sqlglot.errors.ParseError:
        raise DesignError(f"{said} is not a condition Delta can read.") from None
    if isinstance(tree, exp.Query) or tree.find(exp.Select) is not None:
        raise DesignError(f"{said}: a constraint is a condition on a row, not a query.")
    known = {c.casefold() for c in columns}
    for column in tree.find_all(exp.Column):
        if column.name.casefold() not in known:
            raise DesignError(f"{said} names {column.name}, which is not a column of the table.")
    return said


def as_duckdb(condition: str) -> str:
    """A constraint's Spark SQL condition as DuckDB's, for the lake's count of rows breaking it."""
    return sqlglot.transpile(condition, read="spark", write="duckdb")[0]


# ===== the table as it is =====


@dataclass(frozen=True)
class Table:
    """A Delta table as its log says it is (the lake's `state`)."""

    version: int
    protocol: dict[str, Any]
    metadata: dict[str, Any]

    @property
    def schema(self) -> dict[str, Any]:
        return dict(json.loads(self.metadata.get("schemaString") or '{"type": "struct", "fields": []}'))

    @property
    def fields(self) -> list[dict[str, Any]]:
        return [dict(f) for f in self.schema.get("fields") or []]

    @property
    def configuration(self) -> dict[str, str]:
        return {str(k): str(v) for k, v in (self.metadata.get("configuration") or {}).items()}

    @property
    def mapping(self) -> str:
        return self.configuration.get("delta.columnMapping.mode", "none")

    @property
    def partitions(self) -> list[str]:
        return [str(p) for p in self.metadata.get("partitionColumns") or []]

    def features(self) -> tuple[set[str], set[str]]:
        """The table's reader and writer features, a legacy protocol's read as the features it implies."""
        reader = int(self.protocol.get("minReaderVersion") or 1)
        writer = int(self.protocol.get("minWriterVersion") or 1)
        readers = set(self.protocol.get("readerFeatures") or []) if reader >= 3 else set()
        if reader == 2:
            readers.add("columnMapping")
        writers = set(self.protocol.get("writerFeatures") or []) if writer >= 7 else set()
        if writer < 7:
            for version, implied in _LEGACY_WRITER.items():
                if writer >= version:
                    writers.update(implied)
        return readers, writers


def table_from(answer: Any) -> Table | None:
    """The lake's `state` answer as a Table (None: no Delta table at the path)."""
    if not isinstance(answer, Mapping) or not answer.get("exists"):
        return None
    return Table(
        int(answer["version"]), dict(answer.get("protocol") or {}), dict(answer.get("metadata") or {})
    )


def design_of(table: Table) -> Design:
    """The table as it is, as a design (the form starts from it)."""
    columns = tuple(
        Column(
            str(f["name"]),
            f["type"] if isinstance(f["type"], str) else json.dumps(f["type"]),
            bool(f.get("nullable", True)),
            str((f.get("metadata") or {}).get("comment") or ""),
        )
        for f in table.fields
    )
    checks = tuple(
        (k.removeprefix("delta.constraints."), v)
        for k, v in sorted(table.configuration.items())
        if k.startswith("delta.constraints.")
    )
    return Design(
        columns,
        tuple(table.partitions),
        checks,
        table.mapping != "none",
        table.configuration.get("delta.enableTypeWidening") == "true",
    )


# ===== the plan =====


@dataclass
class Plan:
    """What a design would do to the table at `path`: each change and refusal in words, the rows the lake must
    count first (`checks`: a name and the DuckDB condition a row breaks it by), the commit's version and its
    actions (none when nothing changes or something is refused)."""

    path: str
    creating: bool
    version: int
    changes: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    checks: list[dict[str, str]] = field(default_factory=list)
    actions: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.refused and bool(self.actions)

    def to_json(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "creating": self.creating,
            "version": self.version,
            "changes": list(self.changes),
            "refused": list(self.refused),
            "notes": list(self.notes),
            "checks": [{"name": c["name"], "words": c["words"]} for c in self.checks],
            "ready": self.ready,
            "summary": summary(self),
        }


def summary(plan: Plan) -> str:
    """The plan in one sentence."""
    if plan.refused:
        n = len(plan.refused)
        return f"Nothing will be written: {n} change{'' if n == 1 else 's'} cannot be made (see why)."
    if not plan.actions:
        return f"Nothing to change: {plan.path} already is this design."
    if plan.creating:
        return f"A new Delta table at {plan.path}, version 0: {len(plan.changes)} things set."
    n = len(plan.changes)
    return (
        f"{plan.path} goes to version {plan.version}: {n} change{'' if n == 1 else 's'}, no data rewritten."
    )


def _field(column: Column, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    meta = dict(metadata or {})
    if column.comment:
        meta["comment"] = column.comment
    else:
        meta.pop("comment", None)
    kind: Any = json.loads(column.type) if column.type.startswith("{") else column.type
    return {"name": column.name, "type": kind, "nullable": column.nullable, "metadata": meta}


def _physical(table_id: str, name: str, number: int) -> str:
    return f"col-{uuid.uuid5(NAMESPACE, f'{table_id}/{number}/{name}')}"


def _schema(fields: list[dict[str, Any]]) -> str:
    return json.dumps({"type": "struct", "fields": fields}, separators=(",", ":"))


def _protocol(reader: int, writer: int, readers: set[str], writers: set[str]) -> dict[str, Any]:
    found: dict[str, Any] = {"minReaderVersion": reader, "minWriterVersion": writer}
    if reader >= 3:
        found["readerFeatures"] = sorted(readers)
    if writer >= 7:
        found["writerFeatures"] = sorted(writers)
    return found


def _commit(operation: str, now_ms: int, parameters: dict[str, Any]) -> dict[str, Any]:
    return {
        "commitInfo": {
            "timestamp": now_ms,
            "operation": operation,
            "operationParameters": {
                k: json.dumps(v) if not isinstance(v, str) else v for k, v in parameters.items()
            },
            "engineInfo": ENGINE,
            "isBlindAppend": True,
        }
    }


def plan(
    path: str, table: Table | None, design: Design, *, now_ms: int, table_id: str, has_files: bool = False
) -> Plan:
    """The plan for `design` at `path`: a new table when `table` is None (refused over files that are not a
    Delta table, `has_files`), else the changes a metadata-only commit makes."""
    if table is None:
        return _create(path, design, now_ms, table_id, has_files)
    return _change(path, table, design, now_ms)


def _create(path: str, design: Design, now_ms: int, table_id: str, has_files: bool) -> Plan:
    made = Plan(path, True, 0)
    if has_files:
        made.refused.append(
            f"{path} already holds files that are not a Delta table: choose an empty folder or a new path."
        )
        return made
    for c in design.columns:
        if c.was:
            made.refused.append(f"{c.name} says it was {c.was}, but there is no table yet to rename it in.")
    mapping = design.column_mapping
    fields = []
    for number, c in enumerate(design.columns, start=1):
        meta: dict[str, Any] = {}
        if mapping:
            meta = {
                "delta.columnMapping.id": number,
                "delta.columnMapping.physicalName": _physical(table_id, c.name, number),
            }
        fields.append(_field(c, meta))
        empty = "may be empty" if c.nullable else "may not be empty"
        made.changes.append(
            f"Column {c.name}: {duckdb_type(c.type)}, {empty}" + (f" ({c.comment})" if c.comment else "")
        )
    if design.partitions:
        made.changes.append("Partitioned by " + ", ".join(design.partitions) + ": one folder per value")
    configuration: dict[str, str] = {}
    for name, condition in design.constraints:
        configuration[f"delta.constraints.{name}"] = condition
        made.changes.append(f"Constraint {name}: every row must have {condition}")
    reader, writer = 1, 2
    if design.constraints:
        writer = 3
    if mapping:
        configuration |= {
            "delta.columnMapping.mode": "name",
            "delta.columnMapping.maxColumnId": str(len(fields)),
        }
        reader, writer = 2, max(writer, 5)
        made.changes.append("Column mapping on (by name): columns can be renamed and dropped later")
    readers: set[str] = set()
    writers: set[str] = set()
    if design.type_widening:
        reader, writer = 3, 7
        readers = {"typeWidening"} | ({"columnMapping"} if mapping else set())
        writers = {"appendOnly", "invariants", "typeWidening"} | (
            {"checkConstraints"} if design.constraints else set()
        )
        writers |= {"columnMapping"} if mapping else set()
        configuration["delta.enableTypeWidening"] = "true"
        made.changes.append("Type widening on: a column's type can be widened later without rewriting")
    made.notes.append(_protocol_words(1, 1, reader, writer, readers | writers, created=True))
    if not design.columns:
        made.refused.append("A Delta table needs at least one column.")
    if made.refused:
        return made
    made.actions = [
        _commit("CREATE TABLE", now_ms, {"partitionBy": list(design.partitions), "description": None}),
        {"protocol": _protocol(reader, writer, readers, writers)},
        {
            "metaData": {
                "id": table_id,
                "format": {"provider": "parquet", "options": {}},
                "schemaString": _schema(fields),
                "partitionColumns": list(design.partitions),
                "configuration": configuration,
                "createdTime": now_ms,
            }
        },
    ]
    return made


def _protocol_words(
    reader0: int,
    writer0: int,
    reader: int,
    writer: int,
    features: set[str],
    created: bool = False,
    added: frozenset[str] | set[str] = frozenset(),
) -> str:
    who = {
        (1, 2): "every Delta reader and writer",
        (1, 3): "every Delta reader; writers that enforce CHECK constraints (Delta writer version 3)",
    }
    if created:
        base = who.get((reader, writer))
        if base:
            return f"Delta reader version {reader}, writer version {writer}: {base} can use it."
    if (reader, writer) == (reader0, writer0) and not created and added:
        return (
            f"The table stays at reader version {reader}, writer version {writer} and adds the features "
            f"{', '.join(sorted(added))}: readers and writers that do not know them cannot use it afterwards."
        )
    if (reader, writer) == (reader0, writer0) and not created:
        return f"The table's protocol stays at reader version {reader}, writer version {writer}."
    named = f" (features: {', '.join(sorted(features))})" if writer >= 7 and features else ""
    start = "It is made" if created else f"The protocol goes from reader {reader0}, writer {writer0} to"
    tail = (
        "readers and writers older than that (this app's own log reader too, for column mapping and type "
        "widening) cannot use it afterwards"
        if reader >= 2
        else "writers older than that cannot write it afterwards"
    )
    return f"{start} reader version {reader}, writer version {writer}{named}: {tail}."


def _matched(table: Table, design: Design) -> tuple[dict[int, int], list[str]]:
    """Each wanted column's place in the table's fields (by `was`, else by name), and what cannot be matched."""
    by_name = {str(f["name"]).casefold(): i for i, f in enumerate(table.fields)}
    found: dict[int, int] = {}
    problems: list[str] = []
    for i, c in enumerate(design.columns):
        key = (c.was or c.name).casefold()
        if key in by_name:
            if by_name[key] in found.values():
                problems.append(f"Two columns of the design are {c.was or c.name} of the table.")
            found[i] = by_name[key]
        elif c.was:
            problems.append(f"{c.name} says it was {c.was}, but the table has no column {c.was}.")
    return found, problems


@dataclass
class _Walk:
    """One change's walk through the table's columns: what it needs and the fields it makes."""

    table: Table
    design: Design
    made: Plan
    mapped: bool
    turn_mapping: bool
    max_id: int
    in_checks: set[str]
    fields: list[dict[str, Any]] = field(default_factory=list)
    widening: bool = False


def _change(path: str, table: Table, design: Design, now_ms: int) -> Plan:
    made = Plan(path, False, table.version + 1)
    readers, writers = table.features()
    unknown = sorted((readers | writers) - KNOWN_FEATURES)
    if unknown:
        made.refused.append(
            f"{path} uses {', '.join(unknown)}, which this app does not write: change it with Spark or Databricks."
        )
        return made
    matched, problems = _matched(table, design)
    made.refused += problems
    turn_mapping = design.column_mapping and table.mapping == "none"
    conditions = _conditions(table)
    walk = _Walk(
        table,
        design,
        made,
        table.mapping != "none" or turn_mapping,
        turn_mapping,
        len(table.fields)
        if turn_mapping
        else int(table.configuration.get("delta.columnMapping.maxColumnId") or len(table.fields)),
        {col.name.casefold() for v in conditions.values() for col in _columns_in(v)},
    )
    if turn_mapping:
        made.changes.append(
            "Column mapping on (by name): each column keeps its files' names; renames and drops become possible"
        )
    for i, c in enumerate(design.columns):
        if i in matched:
            _kept(walk, c, table.fields[matched[i]], matched[i])
        else:
            _added(walk, c)
    _dropped(walk, set(matched.values()))
    _partitions_and_order(walk, matched)
    configuration, adds_check = _constraints(walk, conditions)
    enabled = table.configuration.get("delta.enableTypeWidening") == "true"
    if walk.widening and not design.type_widening and not enabled:
        made.refused.append(
            "Widening a type needs Delta's type widening: tick Type widening (readers older than Delta 3.2 and this app's own log reader then cannot read the table)."
        )
    turn_widening = walk.widening or design.type_widening
    if turn_widening and not enabled:
        configuration["delta.enableTypeWidening"] = "true"
        made.changes.append("Type widening on")
    if turn_mapping:
        configuration["delta.columnMapping.mode"] = "name"
    if walk.mapped:
        configuration["delta.columnMapping.maxColumnId"] = str(walk.max_id)
    protocol, words = _raised(table, adds_check, turn_mapping, turn_widening)
    if words:
        made.notes.append(words)
    if made.refused or not made.changes:
        return made
    meta = dict(table.metadata) | {"schemaString": _schema(walk.fields), "configuration": configuration}
    made.actions = [_commit("CHANGE COLUMN", now_ms, {"changes": len(made.changes)})]
    if protocol is not None:
        made.actions.append({"protocol": protocol})
    made.actions.append({"metaData": meta})
    return made


def _conditions(table: Table) -> dict[str, str]:
    return {
        k.removeprefix("delta.constraints."): v
        for k, v in table.configuration.items()
        if k.startswith("delta.constraints.")
    }


def _added(walk: _Walk, c: Column) -> None:
    """A column the table does not have: it may be empty, and gets its own id and physical name when mapped."""
    if not c.nullable:
        walk.made.refused.append(
            f"{c.name} cannot be added as NOT NULL: a column added to a Delta table may be empty (it is, in every row there already)."
        )
    meta: dict[str, Any] = {}
    if walk.mapped:
        walk.max_id += 1
        physical = _physical(str(walk.table.metadata.get("id", "")), c.name, walk.max_id)
        meta = {"delta.columnMapping.id": walk.max_id, "delta.columnMapping.physicalName": physical}
    walk.fields.append(_field(c, meta))
    walk.made.changes.append(
        f"Add column {c.name}: {duckdb_type(c.type)}, may be empty (empty in every row there now)"
    )


def _kept(walk: _Walk, c: Column, before: dict[str, Any], place: int) -> None:
    """A column the table has: its rename, type, NOT NULL and comment compared."""
    made, old_name = walk.made, str(before["name"])
    meta = dict(before.get("metadata") or {})
    if walk.turn_mapping:
        meta |= {"delta.columnMapping.id": place + 1, "delta.columnMapping.physicalName": old_name}
    if c.name != old_name:
        if not walk.mapped:
            made.refused.append(
                f"Renaming {old_name} to {c.name} needs column mapping: tick Column mapping (readers older than Delta reader version 2 then cannot read the table)."
            )
        elif old_name.casefold() in walk.in_checks:
            made.refused.append(
                f"{old_name} is named by a CHECK constraint: drop the constraint first, then rename it."
            )
        else:
            made.changes.append(f"Rename {old_name} to {c.name} (its files are not touched)")
    kind_before = before["type"] if isinstance(before["type"], str) else json.dumps(before["type"])
    if c.type != kind_before:
        if old_name in walk.table.partitions:
            made.refused.append(f"{old_name} is a partition column: its type cannot change.")
        elif widens(kind_before, c.type):
            walk.widening = True
            meta["delta.typeChanges"] = [
                *meta.get("delta.typeChanges", []),
                {"fromType": kind_before, "toType": c.type},
            ]
            made.changes.append(
                f"Widen {c.name} from {duckdb_type(kind_before)} to {duckdb_type(c.type)} (old files are read as the wider type)"
            )
        else:
            why = "narrower" if widens(c.type, kind_before) else "not a widening Delta allows"
            made.refused.append(
                f"{c.name} cannot go from {duckdb_type(kind_before)} to {duckdb_type(c.type)}: it is {why}, and it would rewrite every file."
            )
    was_nullable = bool(before.get("nullable", True))
    if was_nullable and not c.nullable:
        made.checks.append(
            {
                "name": f"{c.name} not null",
                "where": f'"{_quote(old_name)}" IS NULL',
                "words": f"rows where {old_name} is empty",
            }
        )
        made.changes.append(
            f"{c.name} may not be empty from now on (once the lake counts no empty {old_name})"
        )
    elif not was_nullable and c.nullable:
        made.changes.append(f"{c.name} may be empty from now on")
    if c.comment != str((before.get("metadata") or {}).get("comment") or ""):
        made.changes.append(f"{c.name}'s comment: {c.comment or 'none'}")
    walk.fields.append(_field(c, meta))


def _dropped(walk: _Walk, kept: set[int]) -> None:
    for j, f in enumerate(walk.table.fields):
        if j in kept:
            continue
        name = str(f["name"])
        if name in walk.table.partitions:
            walk.made.refused.append(f"{name} is a partition column: it cannot be dropped.")
        elif not walk.mapped:
            walk.made.refused.append(
                f"Dropping {name} needs column mapping: tick Column mapping, or keep the column."
            )
        elif name.casefold() in walk.in_checks:
            walk.made.refused.append(f"{name} is named by a CHECK constraint: drop the constraint first.")
        else:
            walk.made.changes.append(f"Drop column {name} (its data stays in the files, unread)")


def _partitions_and_order(walk: _Walk, matched: dict[int, int]) -> None:
    fields, partitions = walk.table.fields, walk.table.partitions
    kept = [
        c.name
        for i, c in enumerate(walk.design.columns)
        if i in matched and str(fields[matched[i]]["name"]) in partitions
    ]
    if [p.casefold() for p in walk.design.partitions] != [p.casefold() for p in kept]:
        walk.made.refused.append(
            f"The partition columns stay {', '.join(partitions) or 'none'}: changing them rewrites every file (make a new table instead)."
        )
    order = [str(fields[matched[i]]["name"]) for i in sorted(matched)]
    if order != [str(f["name"]) for f in fields if str(f["name"]) in order]:
        walk.made.changes.append("Columns in a new order: " + ", ".join(c.name for c in walk.design.columns))


def _constraints(walk: _Walk, conditions: dict[str, str]) -> tuple[dict[str, str], bool]:
    """The configuration with the design's CHECK constraints, and whether one is added (the lake counts first)."""
    configuration = dict(walk.table.configuration)
    wanted = dict(walk.design.constraints)
    for name, condition in conditions.items():
        if name not in wanted:
            configuration.pop(f"delta.constraints.{name}", None)
            walk.made.changes.append(f"Drop constraint {name} ({condition})")
    adds = False
    for name, condition in walk.design.constraints:
        if conditions.get(name) == condition:
            continue
        adds = True
        configuration[f"delta.constraints.{name}"] = condition
        walk.made.checks.append(
            {
                "name": name,
                "where": f"NOT coalesce(({as_duckdb(condition)}), false)",
                "words": f"rows breaking {name} ({condition})",
            }
        )
        verb = "Change" if name in conditions else "Add"
        walk.made.changes.append(
            f"{verb} constraint {name}: every row must have {condition} (once the lake counts no row breaking it)"
        )
    return configuration, adds


def _raised(table: Table, checks: bool, mapping: bool, widening: bool) -> tuple[dict[str, Any] | None, str]:
    """The protocol the change needs (None: it stays) and its words. Legacy versions rise as far as needed;
    type widening needs table features (reader 3, writer 7), the legacy versions' features then listed."""
    reader0 = int(table.protocol.get("minReaderVersion") or 1)
    writer0 = int(table.protocol.get("minWriterVersion") or 1)
    readers, writers = table.features()
    if not widening and writer0 < 7:
        reader = max(reader0, 2 if mapping else 1)
        writer = max(writer0, 5 if mapping else 3 if checks else writer0)
        if (reader, writer) == (reader0, writer0):
            return None, _protocol_words(reader0, writer0, reader, writer, set())
        return _protocol(reader, writer, set(), set()), _protocol_words(
            reader0, writer0, reader, writer, set()
        )
    need_readers = ({"typeWidening"} if widening else set()) | ({"columnMapping"} if mapping else set())
    need_writers = need_readers | ({"checkConstraints"} if checks else set())
    new_writers = writers | need_writers
    if reader0 >= 3 or widening:
        reader, new_readers = 3, readers | need_readers
    else:
        reader, new_readers = max(reader0, 2 if mapping else 1), set()
    if (reader, new_readers, new_writers) == (
        reader0,
        readers if reader0 >= 3 else set(),
        writers,
    ) and writer0 >= 7:
        return None, _protocol_words(reader0, writer0, reader0, writer0, set())
    features = new_readers | new_writers
    added = features - (readers | writers)
    words = _protocol_words(reader0, writer0, reader, 7, features, added=added)
    return _protocol(reader, 7, new_readers, new_writers), words


def _columns_in(condition: str) -> list[exp.Column]:
    try:
        return list(sqlglot.parse_one(condition, read="spark").find_all(exp.Column))
    except sqlglot.errors.ParseError:
        return []


def _quote(name: str) -> str:
    return name.replace('"', '""')


def lines_of(actions: Sequence[Mapping[str, Any]]) -> list[str]:
    """A commit's actions as the Delta log's lines: one JSON object a line."""
    return [json.dumps(a, separators=(",", ":"), ensure_ascii=True) for a in actions]
