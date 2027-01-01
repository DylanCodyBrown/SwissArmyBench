# ruff: noqa: E501 (the connection's code is text, written as it runs; its lines are its own)
"""A DuckLake as a connection (the owner, 2026-12-29: "add connection support for ducklakes" / "I have a
ducklake in azure gen v2 storage" / "I have used the community add on to set up the catalog in azure sql" /
"I need the ducklake connector to understand how to use both"): its sign-ins and the SQL that says when a
table last changed, as text. Pure: no I/O.

A DuckLake keeps two things apart: its catalog (which tables there are, their columns and every snapshot) in
a database, and its data as Parquet files in a folder. The first-class case is the owner's: the catalog in
Azure SQL Database, reached by DuckDB's community `mssql` extension (its own TDS client: no ODBC driver, so it
runs on a Linux Function App), and the files in Azure Data Lake Storage Gen2 (abfss://), reached by DuckDB's
`azure` extension. A lake on this computer (a DuckDB catalog file and a folder) is offered too, marked a Local
connection.

The connection's code makes a DuckDB connection with the extensions loaded, the catalog's and the files'
sign-ins as DuckDB secrets (each value from `secret("...")`: a key vault, a variable or the keyring, never
typed into the code), the lake attached as `lake` and USE'd. `conn` is a small DuckLake object that hands out
cursors already in the lake (a plain DuckDB cursor starts in the in-memory database), and says it is DuckDB
(its `sab_source`, adapter 1.13.0): the adapter reads it with DuckDB's own SQL, the whole plan folded, and
writes it in one transaction (DuckLake has them).

The ways to sign in, the ones that run anywhere first (CLAUDE.md, "Connections scale beyond this computer"):

- an app registration (service principal) for both: two DuckDB `azure` secrets of the same principal, the
  catalog's named by the `mssql` secret (AZURE_SECRET), the files' scoped to the lake's abfss:// folder; the
  mssql extension asks Microsoft for its token and asks again before it runs out;
- a managed identity (an Azure Function App, App Service or VM): the files by the azure extension's own
  managed_identity provider; the catalog's token asked here in Python (mssql 0.3.0 has no managed identity:
  "Managed identity not yet implemented"), handed to the catalog as its ACCESS_TOKEN. A fixed token cannot be
  refreshed by the extension, so the lake is attached again on a new DuckDB connection once the token is
  signed in again (five minutes before it runs out), as Databricks' connection is made again;
- a SQL login for the catalog (its password from `secret("password")`), the files by an app registration;
- as you, by the Azure command line (`az login`) for both: a Local connection;
- a lake on this computer: a Local connection.
"""

from __future__ import annotations

from swissarmybench.domain import entra

TEMPLATE: str = "ducklake"
DIALECT: str = "duckdb"  # the adapter reads it with DuckDB's own SQL
LAKE: str = "lake"  # the name the lake is attached as, inside the connection: a query names its tables alone
# Azure SQL Database's scope, for the managed identity's token (the audience the mssql extension checks).
SQL_SCOPE: str = "https://database.windows.net/.default"

APP_MARK: str = "# Both signed in as one app registration"
SQL_LOGIN_MARK: str = 'secret("password")'
AZURE_CLI_MARK: str = "CHAIN 'cli'"
LOCAL_MARK: str = "# A folder on this computer"  # domain/portability.py LOCAL_FOLDER reads it

# ===== the lake's place: its catalog in Azure SQL Database, its files in Azure Data Lake Storage Gen2 =====

_AZURE_PLACE = """# The lake's catalog: a database in Azure SQL Database (DuckDB's community mssql extension).
server = "myserver.database.windows.net"
database = "my_lake_catalog"
# The lake's files: a folder in Azure Data Lake Storage Gen2 (abfss://).
storage_account = "mystorageaccount"
container = "lake"
folder = "data"
"""

_AZURE_COMMON = '''

data_path = f"abfss://{container}@{storage_account}.dfs.core.windows.net/{folder.strip('/')}/"


def text(value):
    """A value as DuckDB SQL's quoted text."""
    return "'" + str(value).replace("'", "''") + "'"


def catalog_sign_in(signed_in):
    """The mssql extension's secret for the catalog's database, signed in as `signed_in` says."""
    return (
        f"CREATE OR REPLACE SECRET sab_catalog (TYPE mssql, HOST {text(server)}, PORT 1433, "
        f"DATABASE {text(database)}, {signed_in})"
    )


def files_sign_in(provider):
    """The azure extension's secret for the lake's files, scoped to their folder only."""
    return (
        f"CREATE OR REPLACE SECRET sab_files (TYPE azure, {provider}, ACCOUNT_NAME {text(storage_account)}, "
        f"SCOPE {text(data_path)})"
    )


def attached(token):
    """A DuckDB connection with the lake attached and in use: the extensions, the sign-ins, the lake."""
    con = duckdb.connect()
    # DuckDB's own ducklake cannot save its catalog in SQL Server: the community mssql_ducklake takes its place
    # (it embeds DuckLake), so nothing may load the plain one by itself as a query names its functions.
    con.execute("SET autoload_known_extensions = false")
    con.execute("INSTALL azure")  # the lake's files: Azure Data Lake Storage Gen2
    con.execute("LOAD azure")
    con.execute("INSTALL mssql FROM community")  # Azure SQL's own client (TDS): no ODBC driver
    con.execute("LOAD mssql")
    con.execute("INSTALL mssql_ducklake FROM community")  # DuckLake with its catalog in SQL Server
    con.execute("LOAD mssql_ducklake")
    for statement in secrets(token):
        con.execute(statement)
    con.execute(
        f"ATTACH 'ducklake:mssql:' AS lake (DATA_PATH {text(data_path)}, "
        "METADATA_PARAMETERS MAP {'SECRET': 'sab_catalog'})"
    )
    con.execute("USE lake")
    return con
'''

_LAKE_CLASS = '''

class DuckLake:
    """The lake, shaped like DuckDB's connection: each cursor in the lake (USE lake), on a connection whose
    sign-in has time to run (attached again with a new token, which the catalog takes only as it is
    attached). The adapter reads it as DuckDB (sab_source), the whole plan folded, its writes one transaction."""

    sab_source = "duckdb"

    def __init__(self, token=None):
        self.token, self.made, self.signed, self.before = token, None, None, None

    @property
    def raw(self):
        value = self.token() if self.token is not None else ""
        if self.made is None or value != self.signed:
            if self.before is not None:  # the one before the last: a query still running keeps the last
                self.before.close()
            self.before, self.made, self.signed = self.made, attached(value), value
        return self.made

    def cursor(self):
        made = self.raw.cursor()
        made.execute("USE lake")
        return made

    def sql(self, query, params=None):
        return self.cursor().sql(query, params=params)

    def execute(self, query, params=None):
        return self.cursor().execute(query, params)

    def close(self):
        for made in (self.before, self.made):
            if made is not None:
                made.close()
        self.made = self.before = None
'''

_IMPORTS = "import duckdb\n\n"
_IMPORTS_FOR_SIGN_IN = """import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import duckdb

"""

# ===== the ways to sign in =====

_APP = f'''
{APP_MARK} (service principal): the catalog's database and the files'
# storage account. Its client secret is a key vault's secret or a variable, read by name: never typed here.
tenant_id = "my-tenant-id"
client_id = "my-client-id"
client_secret = secret("client secret")


def secrets(token):
    """The app registration's azure secret for the catalog (mssql asks Microsoft for its token, and again
    before it runs out), the same principal's for the files."""
    principal = (
        f"PROVIDER service_principal, TENANT_ID {{text(tenant_id)}}, CLIENT_ID {{text(client_id)}}, "
        f"CLIENT_SECRET {{text(client_secret)}}"
    )
    return [
        f"CREATE OR REPLACE SECRET sab_entra (TYPE azure, {{principal}}, SCOPE 'azure-sql://catalog')",
        catalog_sign_in("AZURE_SECRET 'sab_entra'"),
        files_sign_in(principal),
    ]
'''

_MANAGED = f'''
def secrets(token):
    """The catalog signed in with the managed identity's token for Azure SQL (asked here: the mssql
    extension has no managed identity), the files by the azure extension's own managed identity."""
    identity = "PROVIDER managed_identity" + (f", CLIENT_ID {{text(managed_client_id)}}" if managed_client_id else "")
    return [catalog_sign_in(f"ACCESS_TOKEN {{text(token)}}"), files_sign_in(identity)]


_SCOPE = "{SQL_SCOPE}"  # Azure SQL Database, for a Microsoft Entra token
'''

_SQL_LOGIN = '''
# The catalog signed in with a SQL login; its password is a key vault's secret or a variable, read by name.
user = "my_user"
password = secret("password")
# The files signed in as an app registration (service principal), its client secret read by name too.
tenant_id = "my-tenant-id"
client_id = "my-client-id"
client_secret = secret("client secret")


def secrets(token):
    """The SQL login for the catalog; the app registration's azure secret for the files."""
    principal = (
        f"PROVIDER service_principal, TENANT_ID {text(tenant_id)}, CLIENT_ID {text(client_id)}, "
        f"CLIENT_SECRET {text(client_secret)}"
    )
    return [catalog_sign_in(f"USER {text(user)}, PASSWORD {text(password)}"), files_sign_in(principal)]
'''

_AZURE_CLI = f'''
# Signed in as you, by the Azure command line (az login) on this computer: the catalog and the files.
def secrets(token):
    """Your Azure command line's sign-in, for the catalog (mssql) and the files (azure)."""
    return [
        "CREATE OR REPLACE SECRET sab_entra (TYPE azure, PROVIDER credential_chain, {AZURE_CLI_MARK}, "
        "SCOPE 'azure-sql://catalog')",
        catalog_sign_in("AZURE_SECRET 'sab_entra'"),
        files_sign_in("PROVIDER credential_chain, {AZURE_CLI_MARK}"),
    ]
'''


def _azure(sign_in: str, connection: str, imports: str = _IMPORTS) -> str:
    return imports + _AZURE_PLACE + sign_in + _AZURE_COMMON + _LAKE_CLASS + connection


APP: str = _azure(_APP, "\n\nconn = DuckLake()")
MANAGED: str = _azure(
    entra.MANAGED + _MANAGED,
    entra.COMMON + "\n\nconn = DuckLake(Token(sign_in, _SCOPE))",
    _IMPORTS_FOR_SIGN_IN,
)
SQL_LOGIN: str = _azure(_SQL_LOGIN, "\n\nconn = DuckLake()")
AZURE_CLI: str = _azure(_AZURE_CLI, "\n\nconn = DuckLake()")

# ===== a lake on this computer: a DuckDB catalog file and a folder of Parquet files =====

LOCAL: str = (
    _IMPORTS
    + f'''{LOCAL_MARK}: the lake's catalog file and the folder its files are written in.
# A DuckDB catalog file is opened by one program at a time; for several at once, write "sqlite:" and a
# SQLite file's path instead (DuckLake's SQLite catalog).
catalog_file = r"C:\\data\\my_lake.ducklake"
data_folder = r"C:\\data\\my_lake_files"


def text(value):
    """A value as DuckDB SQL's quoted text."""
    return "'" + str(value).replace("'", "''") + "'"


def attached(token):
    """A DuckDB connection with the lake attached and in use."""
    con = duckdb.connect()
    con.execute("INSTALL ducklake")
    con.execute("LOAD ducklake")
    folder = data_folder.replace("\\\\", "/").rstrip("/") + "/"
    con.execute(f"ATTACH {{text('ducklake:' + catalog_file)}} AS lake (DATA_PATH {{text(folder)}})")
    con.execute("USE lake")
    return con
'''
    + _LAKE_CLASS
    + "\n\nconn = DuckLake()"
)

# The form's Sign in: (label, a text only that way's code holds, its code). The first is the starter's own.
SIGN_INS: tuple[tuple[str, str, str], ...] = (
    ("App registration (service principal), its secret from a key vault", APP_MARK, APP),
    ("Managed identity (in Azure: a Function App, App Service or VM)", entra.MANAGED_MARK, MANAGED),
    ("SQL login for the catalog, an app registration for the files", SQL_LOGIN_MARK, SQL_LOGIN),
    ("As you (the Azure command line, az login)", AZURE_CLI_MARK, AZURE_CLI),
    ("A lake on this computer (a catalog file and a folder)", LOCAL_MARK, LOCAL),
)

# ===== when a table last changed (the query history's staleness) =====
# DuckLake keeps a snapshot for every change, each with what it changed: tables by their id (inserted into,
# deleted from, inlined rows, altered...) and a new table by its schema.name. A table's last change is the
# latest snapshot naming it: its id from ducklake_table_info, its schema's name from the catalog's own
# ducklake_schema table (the metadata catalog DuckLake attaches as __ducklake_metadata_<lake>, its default
# schema). `{table}` as a query wrote it: the table alone in main, else schema.table, in any case.
CHANGED_SQL: str = (  # connection_kinds.py keeps the same text (it imports none of the app)
    "SELECT max(s.snapshot_time) AS changed "
    "FROM ducklake_table_info(current_database()) AS i "
    "JOIN query('SELECT schema_id, schema_name FROM __ducklake_metadata_' || current_database() || "
    "'.ducklake_schema WHERE end_snapshot IS NULL') AS m ON m.schema_id = i.schema_id "
    "JOIN ducklake_snapshots(current_database()) AS s "
    "ON list_contains(flatten(map_values(s.changes)), CAST(i.table_id AS VARCHAR)) "
    "OR list_contains(flatten(map_values(s.changes)), m.schema_name || '.' || i.table_name) "
    "WHERE lower({table}) = lower(CASE WHEN m.schema_name = 'main' THEN i.table_name "
    "ELSE m.schema_name || '.' || i.table_name END)"
)
