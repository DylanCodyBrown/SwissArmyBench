# ruff: noqa: E501 (the connection's code is text, written as it runs; its lines are its own)
"""A Databricks SQL warehouse as a connection (the owner, 2026-12-09, "1-4"): its sign-ins, its Unity Catalog
listing, its declared keys for the ERD and when a table last changed, as text. Pure: no I/O.

Four ways to sign in, the ones that run anywhere first (CLAUDE.md, "Connections scale beyond this
computer"):

- a Databricks service principal by OAuth machine-to-machine: POST https://<workspace>/oidc/v1/token with
  the client_credentials grant, the principal's client id and secret as Basic, scope all-apis;
- an Azure app registration through Microsoft Entra (domain/entra.py's APP), for the AzureDatabricks
  resource's scope;
- a managed identity (an Azure Function App, App Service or VM; domain/entra.py's MANAGED), the same scope;
- a person's personal access token: the starter's way before, kept word for word; it signs in as that
  person, so it is marked Local connection (domain/portability.py PERSONAL_TOKEN).

The first three hand databricks.sql a token (its access_token): kept in memory only and signed in again five
minutes before it runs out (entra's Token), the connection made again with the new one. The client secret
comes from where every secret comes from (a key vault, a variable, the keyring), never typed into the code.
SWISSARMYBENCH_DATABRICKS_URL moves the workspace's own sign-in elsewhere (the tests' stand-in on this
computer), as SWISSARMYBENCH_LOGIN_URL moves Microsoft's.
"""

from __future__ import annotations

from swissarmybench.domain import entra

TEMPLATE: str = "databricks"
DIALECT: str = "databricks"
# The AzureDatabricks first-party application's scope (Microsoft Learn, "Get Microsoft Entra ID tokens for
# service principals"): the same for every workspace.
SCOPE: str = "2ff814a6-3304-4ab8-85cb-cd0e6f879c1d/.default"

SERVICE_PRINCIPAL_MARK: str = "/oidc/v1/token"
PERSONAL_TOKEN_MARK: str = 'access_token=secret("token")'  # noqa: S105 (a mark in code, not a secret)

_HOST = """server_hostname = "adb-1234567890.12.azuredatabricks.net"
http_path = "/sql/1.0/warehouses/my_warehouse"
"""

# A person's personal access token: the starter's code before 2026-12-09, word for word (code, not a token).
PERSONAL_TOKEN: str = """from databricks import sql

conn = sql.connect(
    server_hostname="adb-1234567890.12.azuredatabricks.net",
    http_path="/sql/1.0/warehouses/my_warehouse",
    access_token=secret("token"),
)"""  # noqa: S105 (code, not a token)

_SERVICE_PRINCIPAL = '''
# Sign in as a Databricks service principal (OAuth machine-to-machine). Its OAuth secret is a key vault's
# secret or a variable, read by name: never typed here.
client_id = "my-service-principal-client-id"
client_secret = secret("client secret")


def sign_in(scope):
    """The workspace's own token (OAuth client credentials, scope all-apis), and when it runs out."""
    workspace = os.environ.get("SWISSARMYBENCH_DATABRICKS_URL") or f"https://{server_hostname}"
    pair = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    headers = {"Authorization": f"Basic {pair}", "Content-Type": "application/x-www-form-urlencoded"}
    form = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "all-apis"}).encode()
    answer = ask(f"{workspace}/oidc/v1/token", form, headers, "The Databricks sign-in")
    return answer["access_token"], time.time() + int(answer.get("expires_in", 3600))
'''

_CONNECTION = f'''

_SCOPE = "{SCOPE}"  # Azure Databricks, for a Microsoft Entra token


class Databricks:
    """The warehouse, shaped like databricks.sql's connection: each cursor on a connection whose token has
    time to run (made again with a new one, which databricks.sql takes only as it connects). Databricks runs
    a statement at a time: commit and rollback do nothing."""

    dbms = "databricks"  # the adapter and the Write starters know it by this

    def __init__(self, token):
        self.token, self.made, self.signed, self.before = token, None, "", None

    @property
    def raw(self):
        value = self.token()
        if self.made is None or value != self.signed:
            if self.before is not None:  # the one before the last: a query still running keeps the last
                self.before.close()
            self.before = self.made
            self.made = sql.connect(server_hostname=server_hostname, http_path=http_path, access_token=value)
            self.signed = value
        return self.made

    def cursor(self):
        return self.raw.cursor()

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        for made in (self.before, self.made):
            if made is not None:
                made.close()
        self.made = self.before = None


conn = Databricks(Token(sign_in, _SCOPE))'''

_IMPORTS = """import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from databricks import sql

"""


def _code(sign_in: str, imports: str = "") -> str:
    return imports + _IMPORTS + _HOST + sign_in + entra.COMMON + _CONNECTION


SERVICE_PRINCIPAL: str = _code(_SERVICE_PRINCIPAL, "import base64\n")
APP: str = _code(entra.APP)
MANAGED: str = _code(entra.MANAGED)

# The form's Sign in: (label, a text only that way's code holds, its code). The first is the starter's own.
SIGN_INS: tuple[tuple[str, str, str], ...] = (
    ("Service principal (OAuth machine-to-machine)", SERVICE_PRINCIPAL_MARK, SERVICE_PRINCIPAL),
    ("App registration (Microsoft Entra)", entra.APP_MARK, APP),
    ("Managed identity (in Azure: a Function App, App Service or VM)", entra.MANAGED_MARK, MANAGED),
    ("Personal access token", PERSONAL_TOKEN_MARK, PERSONAL_TOKEN),
)

# The starter's List the tables: Unity Catalog's information schema, every catalog the sign-in sees (catalog
# > schema > table), each table's and column's comment and tags as its description. The adapter's own
# listing word for word (adapter.py DIALECTS["databricks"]; tests/test_catalog_listing.py holds them the
# same), so the adapter lists a connection that keeps it, a schema at a time.
LISTING: str = """SELECT c.table_catalog, c.table_schema, c.table_name, t.table_type,
       c.column_name, c.full_data_type, c.is_nullable, c.ordinal_position,
       nullif(concat_ws(' · ', c.comment, g.tags), '') AS description
FROM system.information_schema.columns AS c
JOIN system.information_schema.tables AS t
  ON t.table_catalog = c.table_catalog AND t.table_schema = c.table_schema
 AND t.table_name = c.table_name
LEFT JOIN (SELECT catalog_name, schema_name, table_name, column_name, array_join(sort_array(collect_list(tag_name || coalesce('=' || tag_value, ''))), ', ') AS tags FROM system.information_schema.column_tags GROUP BY catalog_name, schema_name, table_name, column_name) AS g
  ON g.catalog_name = c.table_catalog AND g.schema_name = c.table_schema
 AND g.table_name = c.table_name
 AND g.column_name = c.column_name
WHERE c.table_schema <> 'information_schema' AND substr(c.table_catalog, 1, 12) <> '__databricks'
UNION ALL
SELECT t.table_catalog, t.table_schema, t.table_name, t.table_type, '', '', 'YES', 0,
       nullif(concat_ws(' · ', t.comment, g.tags), '')
FROM system.information_schema.tables AS t
LEFT JOIN (SELECT catalog_name, schema_name, table_name, array_join(sort_array(collect_list(tag_name || coalesce('=' || tag_value, ''))), ', ') AS tags FROM system.information_schema.table_tags GROUP BY catalog_name, schema_name, table_name) AS g
  ON g.catalog_name = t.table_catalog AND g.schema_name = t.table_schema
 AND g.table_name = t.table_name
WHERE t.table_schema <> 'information_schema' AND substr(t.table_catalog, 1, 12) <> '__databricks'
ORDER BY 2, 3, 1, 8"""

# ===== keys declared in Unity Catalog, into the ERD (as domain/sql_server.py's foreign keys) =====
# Informational constraints (Databricks Runtime 13.3 and later; not enforced): read in SQL Server's shapes so
# sql_server.relationships_model makes them the app's model, the referenced key's columns by position.

FOREIGN_KEYS: str = """SELECT r.constraint_name AS name, f.table_schema AS from_schema, f.table_name AS from_table,
       f.column_name AS from_column, p.table_schema AS to_schema, p.table_name AS to_table,
       p.column_name AS to_column, f.ordinal_position AS position, FALSE AS disabled
FROM system.information_schema.referential_constraints AS r
JOIN system.information_schema.key_column_usage AS f
  ON f.constraint_catalog = r.constraint_catalog AND f.constraint_schema = r.constraint_schema
 AND f.constraint_name = r.constraint_name
JOIN system.information_schema.key_column_usage AS p
  ON p.constraint_catalog = r.unique_constraint_catalog AND p.constraint_schema = r.unique_constraint_schema
 AND p.constraint_name = r.unique_constraint_name AND p.ordinal_position = f.ordinal_position
ORDER BY r.constraint_name, f.ordinal_position"""

UNIQUE_KEYS: str = """SELECT k.table_schema, k.table_name, k.constraint_name AS index_name, k.column_name
FROM system.information_schema.table_constraints AS t
JOIN system.information_schema.key_column_usage AS k
  ON k.constraint_catalog = t.constraint_catalog AND k.constraint_schema = t.constraint_schema
 AND k.constraint_name = t.constraint_name
WHERE t.constraint_type IN ('PRIMARY KEY', 'UNIQUE')
ORDER BY k.table_schema, k.table_name, k.constraint_name, k.ordinal_position"""

RELATIONSHIP_QUERIES: tuple[tuple[str, ...], ...] = ((FOREIGN_KEYS, UNIQUE_KEYS),)
