"""Databricks stood in for on this computer, for the Databricks connection (domain/databricks.py) and the
adapter's Databricks section (adapters/adapter.py): no real workspace, warehouse or tenant is reached, and
every catalog, table, row, comment, tag and token is made up.

Two halves:

- `Workspace`: databricks-sql-connector at its seam. `module()` is a stand-in `databricks` package whose
  `sql.connect(server_hostname, http_path, access_token)` gives a connection over one DuckDB database that
  keeps the rows. Unity Catalog's catalogs are DuckDB's attached databases; each statement the adapter sends
  in Databricks SQL is made DuckDB's by sqlglot (`databricks` to `duckdb`), INSERT OVERWRITE as a delete and
  an insert in one DuckDB transaction. `system.information_schema` (tables, columns, table_tags,
  column_tags, table_constraints, key_column_usage, referential_constraints) is made again from DuckDB's own
  catalog before a query that names it, with the comments, tags and informational keys given here and each
  table's last_altered (moved by every write here: whether Databricks moves it on a data write is not known
  here, docs/verified.md). A connection has no transaction: commit does nothing and rollback is refused, as
  the connector's are. Only a token the sign-in stand-in gave (or the made-up personal access token) opens
  a connection. `fail` queues an error raised before a statement whose start matches.
- `SignIns`: one HTTP server on 127.0.0.1 for the three sign-ins the connection's code makes with the
  standard library: Databricks' own OAuth for a service principal (POST /oidc/v1/token, Basic client id and
  secret, client_credentials, scope all-apis), Microsoft Entra's client credentials for an app registration
  (POST /{tenant}/oauth2/v2.0/token, scope 2ff814a6-.../.default) and a managed identity's (GET /msi/token,
  X-IDENTITY-HEADER). Each token it gives is new (a counter), so a test sees a refresh.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import re
import threading
import time
import types
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

import duckdb
import sqlglot

HOST = "adb-1234567890123456.7.azuredatabricks.net"
HTTP_PATH = "/sql/1.0/warehouses/madeup0123456789"
PERSONAL_TOKEN = "dapi-made-up-personal-token-3001"
CLIENT = "made-up-service-principal-3002"
SECRET = "made-up-service-principal-secret-3003"
TENANT = "made-up-tenant-3004"
APP_CLIENT = "made-up-app-registration-3005"
APP_SECRET = "made-up-app-secret-3006"
IDENTITY_HEADER = "made-up-identity-header-3007"
DATABRICKS_SCOPE = "2ff814a6-3304-4ab8-85cb-cd0e6f879c1d/.default"
ALTERED = dt.datetime(2026, 11, 2, 9, 30, tzinfo=dt.UTC)  # every made-up table's last_altered at first
_INTERNAL = ("memory", "system", "temp", "uc")


class Error(Exception):
    """databricks.sql's error: its words."""


class NotSupportedError(Error):
    """What the connector raises for a rollback: Databricks has no transaction here."""


@dataclass(frozen=True)
class Key:
    """An informational key Unity Catalog keeps (never enforced): a primary key, or a foreign key naming
    the table and columns it references."""

    name: str
    table: tuple[str, str, str]
    columns: tuple[str, ...]
    references: tuple[str, str, str] | None = None
    referenced: tuple[str, ...] = ()


class Workspace:
    """One made-up Databricks workspace: its catalogs in DuckDB, Unity Catalog's metadata kept beside."""

    def __init__(self) -> None:
        self.db = duckdb.connect()
        self.db.execute("ATTACH ':memory:' AS uc")
        self.db.execute("CREATE SCHEMA uc.unity")
        self.db.execute(
            "CREATE MACRO substring_index(s, d, n) AS list_extract(string_split(s, d), n)"
        )  # Databricks' substring_index(text, '.', -1): the last part
        self.tokens = {PERSONAL_TOKEN}
        self.comments: dict[tuple[str, ...], str] = {}
        self.tags: dict[tuple[str, ...], dict[str, str | None]] = {}
        self.keys: list[Key] = []
        self.altered: dict[tuple[str, str, str], dt.datetime] = {}
        self.statements: list[str] = []
        self.opened: list[dict[str, Any]] = []  # each connect: its host, path and token
        self.fail: dict[str, str] = {}
        self._lock = threading.Lock()

    # ----- the made-up workspace -----

    def run(self, sql: str) -> None:
        """Databricks SQL run here as it is set up (a catalog, a table, rows)."""
        for one in sqlglot.transpile(sql, read="databricks", write="duckdb"):
            self.db.execute(one)

    def catalog(self, name: str, *schemas: str) -> None:
        self.db.execute(f"ATTACH ':memory:' AS {name}")
        for schema in schemas:
            self.db.execute(f"CREATE SCHEMA {name}.{schema}")

    def comment(self, *place: str, words: str) -> None:
        self.comments[tuple(place)] = words

    def tag(self, *place: str, **tags: str | None) -> None:
        self.tags.setdefault(tuple(place), {}).update(tags)

    def primary_key(self, name: str, table: str, *columns: str) -> None:
        self.keys.append(Key(name, _place(table), columns))

    def foreign_key(
        self, name: str, table: str, columns: Sequence[str], to: str, to_columns: Sequence[str]
    ) -> None:
        self.keys.append(Key(name, _place(table), tuple(columns), _place(to), tuple(to_columns)))

    def made_up(self) -> Workspace:
        """Two catalogs of a made-up retailer: sales (retail's orders and customers, keys between them,
        comments and tags) and finance (ledger), and one schema name both share (shared)."""
        self.catalog("sales", "retail", "shared")
        self.catalog("finance", "ledger", "shared")
        self.run(
            "CREATE TABLE sales.retail.customers (customer_id BIGINT, name STRING, region STRING);"
            "CREATE TABLE sales.retail.orders (order_id BIGINT, customer_id BIGINT, amount DECIMAL(10,2), "
            "placed DATE);"
            "CREATE TABLE sales.shared.notes (note_id INT, body STRING);"
            "CREATE TABLE finance.ledger.entries (entry_id BIGINT, account STRING, amount DOUBLE);"
            "CREATE TABLE finance.shared.rates (currency STRING, rate DOUBLE)"
        )
        self.run(
            "INSERT INTO sales.retail.customers VALUES (1, 'Avery Made-up', 'North'), "
            "(2, 'Blake Made-up', 'South'), (3, 'Casey Made-up', 'North');"
            "INSERT INTO sales.retail.orders VALUES (10, 1, 25.50, DATE'2026-10-01'), "
            "(11, 2, 12.00, DATE'2026-10-02'), (12, 1, 40.25, DATE'2026-10-03');"
            "INSERT INTO finance.ledger.entries VALUES (100, 'Made-up revenue', 77.75)"
        )
        self.comment("sales", "retail", "orders", words="One row an order (made up)")
        self.comment("sales", "retail", "orders", "amount", words="The order's total in euros")
        self.tag("sales", "retail", "orders", domain="sales", certified=None)
        self.tag("sales", "retail", "customers", "name", pii="name")
        self.primary_key("customers_pk", "sales.retail.customers", "customer_id")
        self.primary_key("orders_pk", "sales.retail.orders", "order_id")
        self.foreign_key(
            "orders_customer_fk",
            "sales.retail.orders",
            ["customer_id"],
            "sales.retail.customers",
            ["customer_id"],
        )
        return self

    # ----- databricks.sql -----

    def module(self) -> types.ModuleType:
        """The stand-in `databricks` package (its `sql` with connect, Error, NotSupportedError)."""
        package = types.ModuleType("databricks")
        sql = types.ModuleType("databricks.sql")
        workspace = self

        def connect(
            server_hostname: str, http_path: str, access_token: str = "", **options: Any
        ) -> Connection:
            return workspace.connect(server_hostname, http_path, access_token, options)

        sql.connect = connect  # type: ignore[attr-defined]
        sql.Error = Error  # type: ignore[attr-defined]
        sql.NotSupportedError = NotSupportedError  # type: ignore[attr-defined]
        package.sql = sql  # type: ignore[attr-defined]
        package.__path__ = []  # a package: `from databricks import sql` finds sql
        return package

    def install(self, monkeypatch: Any) -> Workspace:
        package = self.module()
        monkeypatch.setitem(__import__("sys").modules, "databricks", package)
        monkeypatch.setitem(__import__("sys").modules, "databricks.sql", package.sql)
        return self

    def connect(self, host: str, path: str, token: str, options: Mapping[str, Any]) -> Connection:
        self.opened.append({"host": host, "path": path, "token": token, "options": dict(options)})
        if host != HOST:
            raise Error(f"Could not reach {host}: no such workspace.")
        if token not in self.tokens:
            raise Error("Error during request to server: Invalid access token. (HTTP 401)")
        return Connection(self)

    def execute(self, sql: str, params: Any) -> tuple[list[tuple[str]] | None, list[Any], int]:
        """One statement: its description, rows and count."""
        with self._lock:
            self.statements.append(sql)
            for start, words in self.fail.items():
                if sql.startswith(start):
                    del self.fail[start]
                    raise Error(words)
            if "information_schema" in sql:
                self._information_schema()
            said = sqlglot.transpile(sql, read="databricks", write="duckdb")[0]
            said = said.replace("system.information_schema.", "uc.unity.")
            bound = params if params else None
            overwrite = re.match(r"INSERT OVERWRITE TABLE (\S+) ", said)
            if overwrite:
                self.db.execute("BEGIN")
                try:
                    self.db.execute(f"DELETE FROM {overwrite.group(1)}")  # noqa: S608 (a made-up table)
                    self.db.execute("INSERT INTO " + said[len("INSERT OVERWRITE TABLE ") :], bound)
                    self.db.execute("COMMIT")
                except BaseException:
                    self.db.execute("ROLLBACK")
                    raise
            else:
                self.db.execute(said, bound)
            description = [(d[0],) for d in self.db.description] if self.db.description else None
            rows = self.db.fetchall() if description else []
            if re.match(r"\s*(INSERT|MERGE|UPDATE|DELETE|TRUNCATE)\b", sql, re.IGNORECASE):
                target = sqlglot.parse_one(sql, read="databricks").find(sqlglot.exp.Table)
                if target is not None:
                    self.altered[(target.catalog, target.db, target.name)] = dt.datetime.now(dt.UTC)
            count = int(rows[0][0]) if description and len(rows) == 1 and isinstance(rows[0][0], int) else -1
            return description, rows, count

    # ----- system.information_schema, made again from DuckDB's catalog -----

    def _information_schema(self) -> None:
        listed = self.db.execute(
            "SELECT database_name, schema_name, table_name, 'MANAGED' FROM duckdb_tables() "
            "UNION ALL SELECT database_name, schema_name, view_name, 'VIEW' FROM duckdb_views() "
            "WHERE NOT internal"
        ).fetchall()
        tables = [t for t in listed if t[0] not in _INTERNAL]
        columns = [
            c
            for c in self.db.execute(
                "SELECT database_name, schema_name, table_name, column_name, data_type, is_nullable, "
                "column_index FROM duckdb_columns()"
            ).fetchall()
            if c[0] not in _INTERNAL
        ]
        made = {
            "tables": (
                "table_catalog VARCHAR, table_schema VARCHAR, table_name VARCHAR, table_type VARCHAR, "
                "comment VARCHAR, last_altered TIMESTAMPTZ",
                [(*t, self.comments.get(t[:3]), self.altered.get(t[:3], ALTERED)) for t in tables],
            ),
            "columns": (
                "table_catalog VARCHAR, table_schema VARCHAR, table_name VARCHAR, column_name VARCHAR, "
                "data_type VARCHAR, full_data_type VARCHAR, is_nullable VARCHAR, ordinal_position INTEGER, "
                "comment VARCHAR",
                [
                    (
                        *c[:4],
                        _short(c[4]),
                        _full(c[4]),
                        "YES" if c[5] else "NO",
                        c[6],
                        self.comments.get(c[:4]),
                    )
                    for c in columns
                ],
            ),
            "table_tags": (
                "catalog_name VARCHAR, schema_name VARCHAR, table_name VARCHAR, tag_name VARCHAR, "
                "tag_value VARCHAR",
                [(*p, n, v) for p, tags in self.tags.items() if len(p) == 3 for n, v in tags.items()],
            ),
            "column_tags": (
                "catalog_name VARCHAR, schema_name VARCHAR, table_name VARCHAR, column_name VARCHAR, "
                "tag_name VARCHAR, tag_value VARCHAR",
                [(*p, n, v) for p, tags in self.tags.items() if len(p) == 4 for n, v in tags.items()],
            ),
        }
        made |= self._constraints()
        for name, (shape, rows) in made.items():
            self.db.execute(f"CREATE OR REPLACE TABLE uc.unity.{name} ({shape})")
            if rows:
                marks = ", ".join("?" for _ in rows[0])
                self.db.executemany(f"INSERT INTO uc.unity.{name} VALUES ({marks})", rows)  # noqa: S608

    def _constraints(self) -> dict[str, tuple[str, list[tuple[Any, ...]]]]:
        constraint = "constraint_catalog VARCHAR, constraint_schema VARCHAR, constraint_name VARCHAR"
        return {
            "table_constraints": (
                f"{constraint}, table_catalog VARCHAR, table_schema VARCHAR, table_name VARCHAR, "
                "constraint_type VARCHAR",
                [
                    (*k.table[:2], k.name, *k.table, "FOREIGN KEY" if k.references else "PRIMARY KEY")
                    for k in self.keys
                ],
            ),
            "key_column_usage": (
                f"{constraint}, table_catalog VARCHAR, table_schema VARCHAR, table_name VARCHAR, "
                "column_name VARCHAR, ordinal_position INTEGER, position_in_unique_constraint INTEGER",
                [
                    (*k.table[:2], k.name, *k.table, column, at, at if k.references else None)
                    for k in self.keys
                    for at, column in enumerate(k.columns, 1)
                ],
            ),
            "referential_constraints": (
                f"{constraint}, unique_constraint_catalog VARCHAR, unique_constraint_schema VARCHAR, "
                "unique_constraint_name VARCHAR",
                [(*k.table[:2], k.name, *self._unique_of(k)) for k in self.keys if k.references],
            ),
        }

    def _unique_of(self, key: Key) -> tuple[str, str, str]:
        """The primary key a foreign key references: its catalog, schema and name."""
        found = next(k for k in self.keys if k.references is None and k.table == key.references)
        return (*found.table[:2], found.name)


class Connection:
    """databricks.sql's connection: cursors, no transaction (commit does nothing, rollback refused)."""

    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.closed = False

    def cursor(self) -> Cursor:
        if self.closed:
            raise Error("Cannot create cursor from closed connection")
        return Cursor(self.workspace)

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        raise NotSupportedError("Transactions are not supported on Databricks")

    def close(self) -> None:
        self.closed = True


class Cursor:
    def __init__(self, workspace: Workspace) -> None:
        self.workspace = workspace
        self.description: list[tuple[str]] | None = None
        self.rowcount = -1
        self._rows: list[Any] = []

    def execute(self, operation: str, parameters: Any = None) -> Cursor:
        self.description, self._rows, self.rowcount = self.workspace.execute(operation, parameters)
        return self

    def fetchall(self) -> list[Any]:
        rows, self._rows = self._rows, []
        return rows

    def fetchmany(self, size: int = 1) -> list[Any]:
        rows, self._rows = self._rows[:size], self._rows[size:]
        return rows

    def fetchone(self) -> Any:
        return self._rows.pop(0) if self._rows else None

    def close(self) -> None:
        self._rows = []


# Named as databricks-sql-connector's own: the adapter tells the driver by its module, as the real one's.
Connection.__module__ = Cursor.__module__ = "databricks.sql.client"


def _place(name: str) -> tuple[str, str, str]:
    catalog, schema, table = name.split(".")
    return catalog, schema, table


_SHORT = {"INTEGER": "INT", "VARCHAR": "STRING", "HUGEINT": "DECIMAL"}


def _short(duck: str) -> str:
    """A DuckDB type as Databricks' data_type says it (INT, BIGINT, STRING, DECIMAL, DATE...)."""
    base = duck.split("(")[0].upper()
    return _SHORT.get(base, base)


def _full(duck: str) -> str:
    """A DuckDB type as Databricks' full_data_type says it (int, string, decimal(10,2)...)."""
    return (_short(duck) + duck[len(duck.split("(")[0]) :]).lower().replace(" ", "")


# ===== the sign-ins =====


class SignIns:
    """Databricks' OAuth, Entra's and a managed identity's token requests on 127.0.0.1. `workspace`: each
    token it gives opens a connection there. `lifetime`: how long a token says it lasts."""

    def __init__(self, workspace: Workspace, lifetime: int = 3600) -> None:
        self.workspace, self.lifetime = workspace, lifetime
        self.requests: list[dict[str, Any]] = []
        self.given = 0
        signins = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send(self, status: int, body: Any) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _headers(self) -> dict[str, str]:
                return {k.lower(): v for k, v in self.headers.items()}

            def do_GET(self) -> None:
                self._send(*signins.managed(self.path, self._headers()))

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self._send(*signins.post(self.path, body, self._headers()))

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> SignIns:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def environment(self) -> dict[str, str]:
        """What moves the connection's sign-ins here (a child process gets them too)."""
        return {
            "SWISSARMYBENCH_DATABRICKS_URL": self.url,
            "SWISSARMYBENCH_LOGIN_URL": self.url,
            "IDENTITY_ENDPOINT": f"{self.url}/msi/token",
            "IDENTITY_HEADER": IDENTITY_HEADER,
        }

    def _token(self, what: str) -> str:
        with self.workspace._lock:
            self.given += 1
            token = f"made-up-{what}-token-{self.given}"
            self.workspace.tokens.add(token)
        return token

    def post(self, path: str, body: bytes, headers: dict[str, str]) -> tuple[int, Any]:
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        if path == "/oidc/v1/token":
            basic = headers.get("authorization", "")
            pair = (
                base64.b64decode(basic.removeprefix("Basic ")).decode() if basic.startswith("Basic ") else ""
            )
            self.requests.append({"what": "oidc", "client": pair.split(":")[0], "form": form})
            if pair != f"{CLIENT}:{SECRET}":
                return 401, {"error": "invalid_client", "error_description": "Client authentication failed"}
            if form.get("grant_type") != "client_credentials" or form.get("scope") != "all-apis":
                return 400, {"error": "invalid_request", "error_description": "Unsupported grant or scope"}
            return 200, {
                "access_token": self._token("oauth"),
                "token_type": "Bearer",
                "expires_in": self.lifetime,
            }
        tenant = path.split("/")[1]
        shown = {k: ("****" if k == "client_secret" else v) for k, v in form.items()}
        self.requests.append({"what": "entra", "tenant": tenant, "form": shown})
        if tenant != TENANT or form.get("client_id") != APP_CLIENT:
            return 400, {
                "error": "unauthorized_client",
                "error_description": "AADSTS700016: Application not found.",
            }
        if form.get("client_secret") != APP_SECRET:
            return 401, {
                "error": "invalid_client",
                "error_description": "AADSTS7000215: Invalid client secret.",
            }
        if form.get("scope") != DATABRICKS_SCOPE:
            return 400, {
                "error": "invalid_scope",
                "error_description": "AADSTS70011: The scope is not valid.",
            }
        return 200, {
            "token_type": "Bearer",
            "expires_in": self.lifetime,
            "access_token": self._token("entra"),
        }

    def managed(self, path: str, headers: dict[str, str]) -> tuple[int, Any]:
        parts = urlsplit(path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.requests.append({"what": "managed identity", "query": query})
        if parts.path != "/msi/token" or headers.get("x-identity-header") != IDENTITY_HEADER:
            return 400, {"error": "invalid_request"}
        if query.get("resource") != DATABRICKS_SCOPE.removesuffix("/.default"):
            return 400, {"error": "invalid_resource"}
        expires = str(int(time.time()) + self.lifetime)
        return 200, {"access_token": self._token("managed"), "expires_on": expires}
