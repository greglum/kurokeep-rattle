"""The rules of the earlier gateway, written again for SQLite and Python.

This is a translation by hand and not the earlier code itself. That gateway asks PostgreSQL and makes some of its checks
in Rust. Each rule below names the lines it was taken from, at revision bc347fc9, with paths below that gateway's
`crates/`. Nothing here was taken from the Rattle sources.

What the translation changes in the SQL:
- `$1` is `?1`, and `now()` is a parameter, so that a run is always the same.
- The columns that only label a decision are gone, and so are the page and the pin on the connection of a tool.
- A definition is stored as its sizes: `*_text` is the length of `jsonb::text`, which the statement for tools asks for
  itself. Depth, nodes and full size are what the Rust checks count, as in `measure.py`. A full size of NULL is one that
  could not be counted. A value without a text is not there at all.
- The clock of the program is the parameter `program`, and `now()` in a statement is `store`.
"""

import sqlite3

SCHEMA = """
    CREATE TABLE apps (id, enabled);
    CREATE TABLE principals (id, disabled_at);
    CREATE TABLE api_keys (id, key_prefix, secret_hash, app_id, principal_id, revoked_at, expires_at);
    CREATE TABLE resources (id, enabled, kind);
    CREATE TABLE app_resource_grants (app_id, resource_id, operation);
    CREATE TABLE user_app_access (principal_id, app_id);
    CREATE TABLE group_members (group_id, principal_id);
    CREATE TABLE group_app_access (group_id, app_id);
    CREATE TABLE user_resource_grants (principal_id, resource_id, operation);
    CREATE TABLE group_resource_grants (group_id, resource_id, operation);
    CREATE TABLE mcp_upstreams (id, enabled);
    CREATE TABLE mcp_upstream_tools (upstream_id, tool_name, schema_text, schema_depth, schema_nodes, schema_full,
                                     notes_text, notes_depth, notes_nodes, notes_full, definition_sha256, approved,
                                     approved_sha256, removed_upstream);
    CREATE TABLE app_mcp_tool_grants (app_id, upstream_id, tool_name);
    CREATE TABLE user_mcp_tool_grants (principal_id, upstream_id, tool_name);
    CREATE TABLE group_mcp_tool_grants (group_id, upstream_id, tool_name);
"""

# access/src/api_key_auth.rs 223 to 231. The two joins drop a key whose principal or app has no row.
KEY_ROW = """
    SELECT k.secret_hash, k.revoked_at, k.expires_at, p.disabled_at IS NOT NULL, a.enabled, k.app_id
      FROM api_keys k
      JOIN principals p ON p.id = k.principal_id
      JOIN apps a ON a.id = k.app_id
     WHERE k.key_prefix = ?1
"""

# kernel/src/authz.rs 92 to 107.
AUTHORIZE = """
    SELECT 1
      FROM resources r
      JOIN apps a ON a.id = ?2 AND a.enabled
      JOIN app_resource_grants ag ON ag.app_id = a.id AND ag.resource_id = r.id AND ag.operation = ?4
     WHERE r.id = ?3 AND r.enabled AND r.kind = ?5
       AND (EXISTS (SELECT 1 FROM user_app_access ua WHERE ua.app_id = a.id AND ua.principal_id = ?1)
            OR EXISTS (SELECT 1 FROM group_members gm
                         JOIN group_app_access ga ON ga.group_id = gm.group_id
                        WHERE gm.principal_id = ?1 AND ga.app_id = a.id))
       AND (EXISTS (SELECT 1 FROM user_resource_grants ug
                     WHERE ug.principal_id = ?1 AND ug.resource_id = r.id AND ug.operation = ?4)
            OR EXISTS (SELECT 1 FROM group_members gm
                         JOIN group_resource_grants gg ON gg.group_id = gm.group_id
                        WHERE gm.principal_id = ?1 AND gg.resource_id = r.id AND gg.operation = ?4))
"""

# kernel/src/authz.rs 141 to 153.
MISSING_GRANT = """
    SELECT EXISTS (SELECT 1 FROM app_resource_grants WHERE app_id = ?2 AND resource_id = ?3 AND operation = ?4),
           (EXISTS (SELECT 1 FROM user_resource_grants WHERE principal_id = ?1 AND resource_id = ?3 AND operation = ?4)
            OR EXISTS (SELECT 1 FROM group_members gm
                         JOIN group_resource_grants gg ON gg.group_id = gm.group_id
                        WHERE gm.principal_id = ?1 AND gg.resource_id = ?3 AND gg.operation = ?4)),
           EXISTS (SELECT 1 FROM resources WHERE id = ?3 AND enabled AND kind = ?5)
      FROM apps a
     WHERE a.id = ?2 AND a.enabled
       AND (EXISTS (SELECT 1 FROM user_app_access ua WHERE ua.app_id = a.id AND ua.principal_id = ?1)
            OR EXISTS (SELECT 1 FROM group_members gm
                         JOIN group_app_access ga ON ga.group_id = gm.group_id
                        WHERE gm.principal_id = ?1 AND ga.app_id = a.id))
       AND EXISTS (SELECT 1 FROM app_resource_grants WHERE app_id = ?2 AND resource_id = ?3)
"""

# kernel/src/authz.rs 186 to 193.
APP_ACCESS = """
    SELECT EXISTS (
        SELECT 1 FROM apps a
         WHERE a.id = ?2 AND a.enabled
           AND (EXISTS (SELECT 1 FROM user_app_access ua WHERE ua.principal_id = ?1 AND ua.app_id = a.id)
                OR EXISTS (SELECT 1 FROM group_members gm
                             JOIN group_app_access ga ON ga.group_id = gm.group_id
                            WHERE gm.principal_id = ?1 AND ga.app_id = a.id)))
"""

# resources/src/mcp/upstream_tools.rs 77 to 104.
TOOL = """
    SELECT t.schema_depth, t.schema_nodes, t.schema_full, t.notes_text, t.notes_depth, t.notes_nodes, t.notes_full
      FROM mcp_upstream_tools t
      JOIN mcp_upstreams u ON u.id = t.upstream_id AND u.enabled
      JOIN principals p ON p.id = ?1 AND p.disabled_at IS NULL
      JOIN apps a ON a.id = ?2 AND a.enabled
      JOIN api_keys k ON k.id = ?4 AND k.app_id = a.id AND k.principal_id = ?1 AND k.revoked_at IS NULL
                     AND (k.expires_at IS NULL OR k.expires_at > ?5)
      JOIN app_mcp_tool_grants ag
        ON ag.app_id = a.id AND ag.upstream_id = t.upstream_id AND ag.tool_name = t.tool_name
     WHERE t.approved AND NOT t.removed_upstream AND t.approved_sha256 = t.definition_sha256
       AND t.schema_text <= 131072
       AND (t.notes_text IS NULL OR t.notes_text <= 16384)
       AND (EXISTS (SELECT 1 FROM user_app_access ua WHERE ua.app_id = a.id AND ua.principal_id = ?1)
            OR EXISTS (SELECT 1 FROM group_members gm
                         JOIN group_app_access ga ON ga.group_id = gm.group_id
                        WHERE gm.principal_id = ?1 AND ga.app_id = a.id))
       AND (EXISTS (SELECT 1 FROM user_mcp_tool_grants ug
                     WHERE ug.principal_id = ?1 AND ug.upstream_id = t.upstream_id AND ug.tool_name = t.tool_name)
            OR EXISTS (SELECT 1 FROM group_members gm
                         JOIN group_mcp_tool_grants gg ON gg.group_id = gm.group_id
                        WHERE gm.principal_id = ?1 AND gg.upstream_id = t.upstream_id
                          AND gg.tool_name = t.tool_name))
       AND 'upstream__' || t.upstream_id || '__' || t.tool_name = ?3
"""

# kernel/src/authz.rs 60 to 67.
KIND_OF = {
    "mcp.call": "mcp_upstream", "sql.query": "sql", "vector.search": "vector", "search.query": "vector",
    "model.generate": "model", "model.embed": "model", "model.decide": "model",
}  # fmt: skip

# The refusals of the key: status, code and message. access/src/api_key_auth.rs, at the lines beside them.
KEY_REFUSALS = {
    "NotFound": (404, "not_found", "Not found."),  # 192 to 199
    "InvalidApiKey": (401, "invalid_api_key", "Invalid API key."),  # 252 to 258, 267 to 273
    "ApiKeyRevoked": (401, "api_key_revoked", "This API key has been revoked."),  # 277 to 285
    "ApiKeyExpired": (401, "api_key_expired", "This API key has expired."),  # 289 to 297
    "PrincipalDisabled": (403, "principal_disabled", "The person this API key belongs to is disabled."),  # 301 to 311
    "AppDisabled": (403, "app_disabled", "The application bound to this API key is disabled."),  # 315 to 325
    "OriginMismatch": (403, "origin_mismatch", "This API key cannot be used on this application origin."),  # 329 to 339
}

db = sqlite3.connect(":memory:", isolation_level=None)
db.executescript(SCHEMA)
TABLES = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]


def empty():
    for table in TABLES:
        db.execute(f"DELETE FROM {table}")


def put(table, *rows):
    for row in rows:
        db.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", row)


# ---- The decisions. Each gives the name of the answer, or `Allow`.


def key_layer(origin, prefix, secret_hash, program):
    """access/src/api_key_auth.rs 192 to 339. `origin` is `management`, `preview`, or a pair of `app` and its id."""
    if origin == "preview":  # 192
        return "NotFound"
    row = db.execute(KEY_ROW, (prefix,)).fetchone()
    if row is None:  # 252
        return "InvalidApiKey"
    stored, revoked_at, expires_at, principal_disabled, app_enabled, app_id = row
    if secret_hash != stored:  # 267
        return "InvalidApiKey"
    if revoked_at is not None:  # 277
        return "ApiKeyRevoked"
    if expires_at is not None and expires_at <= program:  # 289
        return "ApiKeyExpired"
    if principal_disabled:  # 301
        return "PrincipalDisabled"
    if not app_enabled:  # 315
        return "AppDisabled"
    if origin != "management" and origin[1] != app_id:  # 329
        return "OriginMismatch"
    return None


def resource_decision(principal, app, resource, operation):
    """kernel/src/authz.rs 83 to 177: the name of the answer with its hint, as the app session API shows it."""
    args = (principal, app, resource, operation, KIND_OF[operation])
    if db.execute(AUTHORIZE, args).fetchone():
        return "Allow"
    why = db.execute(MISSING_GRANT, args).fetchone()
    if why is None:  # 174
        return "Forbidden"
    if not why[0]:  # 165
        return "ForbiddenAppGrant"
    if not why[1]:  # 168
        return "ForbiddenUserGrant"
    if not why[2]:  # 171
        return "ForbiddenResource"
    raise AssertionError("both statements disagree")


def app_access(principal, app):
    """kernel/src/authz.rs 180 to 199."""
    return bool(db.execute(APP_ACCESS, (principal, app)).fetchone()[0])


def signed_in(principal):
    """access/src/session.rs 138 to 143: a session counts only while its principal is enabled."""
    return bool(db.execute("SELECT 1 FROM principals WHERE id = ?1 AND disabled_at IS NULL", (principal,)).fetchone())


def fits(depth, nodes, full, max_bytes):
    """resources/src/mcp/schema_check/validate.rs 73 to 98, and schema_check.rs 21 and 22 for the two limits."""
    return full is not None and depth <= 32 and nodes <= 20_000 and full <= max_bytes


def tool_found(principal, app, upstream, tool, key, store):
    """resources/src/mcp/upstream_tools.rs 77 to 104, and the exact caps: 50 to 57, 170, and schema_check.rs 24, 26."""
    rows = db.execute(TOOL, (principal, app, f"upstream__{upstream}__{tool}", key, store)).fetchall()
    if len(rows) != 1:
        return False
    *schema, notes_text, notes_depth, notes_nodes, notes_full = rows[0]
    return fits(*schema, 64 << 10) and (notes_text is None or fits(notes_depth, notes_nodes, notes_full, 8 << 10))


# The last word of a decision on each surface, after the checks on the key.


def for_keys(operation):
    """A key never decides: access/src/api_keys.rs 147 to 168 stores no such scope, and resources/src/decide/mod.rs
    71 and 76 take sessions only. No interface for keys asks for it, so this rule has no line of its own."""
    return operation != "model.decide"


def gateway_use(scoped, operation, decision):
    """The scope, then the decision without its hint. resources/src/openai_gateway/chat.rs 51, mod.rs 239 and 374;
    resources/src/anthropic_gateway/mod.rs 113 and 122; the hint is dropped in openai_gateway/mod.rs 35 to 92."""
    if not scoped or not for_keys(operation):
        return "ForbiddenScope"
    return "Allow" if decision == "Allow" else "Forbidden"


def mcp_use(may_open, scoped, operation, decision):
    """Access to the app, the scope, then the decision without its hint. resources/src/mcp/mod.rs 202 to 210;
    resources/src/mcp/tools.rs 296 and model_tool.rs 30; the hint is dropped in mod.rs 96 and tools.rs 103."""
    if not may_open:
        return "AppRefused"
    if not scoped or not for_keys(operation):
        return "ForbiddenScope"
    return "Allow" if decision == "Allow" else "Forbidden"


def mcp_tool(may_open, scoped, found):
    """Access to the app, then one answer. resources/src/mcp/mod.rs 202 to 210; upstream_call.rs 66, 81 and 87."""
    if not may_open:
        return "AppRefused"
    return "Allow" if scoped and found else "UnknownTool"


# ---- What goes over the wire


def gateway_wire(answer, operation):
    """Status, code and message. resources/src/openai_gateway/mod.rs 35 to 92, and chat.rs 52 for the scope."""
    if answer in KEY_REFUSALS:
        return KEY_REFUSALS[answer]
    if answer == "ForbiddenScope":
        return 403, "forbidden", f"This API key lacks the {operation} scope."
    assert answer == "Forbidden"
    return 403, "forbidden", "This API key does not have access to the requested resource."


def mcp_wire(modern, answer, operation):
    """Status, code of the JSON-RPC error, its `data.code` if it has one, and message. `None` is an empty body."""
    if answer in KEY_REFUSALS:  # kernel/src/api_key.rs 76 to 78 and 110 to 124
        status, code, message = KEY_REFUSALS[answer]
        if modern and status == 403:
            return status, None, None, None
        return status, {401: -32001, 403: -32002, 404: -32601}[status], code, message
    # resources/src/mcp/wire.rs 304 to 312, with the messages of mod.rs 99 and 206, tools.rs 106 and 297,
    # model_tool.rs 31, and upstream_call.rs 66.
    if answer == "UnknownTool":
        return 200, -32602, None, "Unknown MCP tool."
    message = {
        "AppRefused": "You do not have access to this application.",
        "ForbiddenScope": f"This API key lacks the {operation} scope.",
        "Forbidden": "Access denied.",
    }[answer]
    return 200, -32602 if modern else -32002, None, message


def session_wire(answer):
    """Status, code, and which hint: none, or one of the three of kernel/src/authz.rs 165 to 173. The statuses and codes
    are in kernel/src/error.rs 59, 60, 84 and 85, and access/src/session.rs 143 for a person without a session."""
    if answer == "Unauthenticated":
        return 401, "unauthenticated", 0
    hints = {"Forbidden": 0, "ForbiddenAppGrant": 1, "ForbiddenUserGrant": 2, "ForbiddenResource": 3}
    return 403, "forbidden", hints[answer]
