"""A minimal PostgreSQL client (wire protocol v3, trust authentication, Unix
socket), used only so the service tests can run where no driver is installed.
It implements the same Db / TxFactory interface as app/db/sqlalchemy_db.py,
with server-side parameter binding as psycopg does. Not for production use."""

from __future__ import annotations

import datetime as dt
import decimal
import json
import os
import socket
import struct
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

from app.db.base import Context, DbError, translate
from app.db.queries import BIND, SQL, params_of


def _parse_array(text: str) -> list[str | None]:
    inner = text[1:-1]
    if not inner:
        return []
    out, cur, quoted, i = [], [], False, 0
    was_quoted = False
    while i < len(inner):
        ch = inner[i]
        if quoted:
            if ch == "\\":
                i += 1
                cur.append(inner[i])
            elif ch == '"':
                quoted = False
            else:
                cur.append(ch)
        elif ch == '"':
            quoted = was_quoted = True
        elif ch == ",":
            value = "".join(cur)
            out.append(None if (value == "NULL" and not was_quoted) else value)
            cur, was_quoted = [], False
        else:
            cur.append(ch)
        i += 1
    value = "".join(cur)
    out.append(None if (value == "NULL" and not was_quoted) else value)
    return out


def _from_text(oid: int, raw: bytes | None) -> Any:
    if raw is None:
        return None
    s = raw.decode("utf-8")
    if oid == 16:
        return s == "t"
    if oid in (20, 21, 23, 26):
        return int(s)
    if oid == 1700:
        return decimal.Decimal(s)
    if oid in (700, 701):
        return float(s)
    if oid == 2950:
        return uuid.UUID(s)
    if oid in (114, 3802):
        return json.loads(s)
    if oid == 1184:
        return dt.datetime.fromisoformat(s if len(s.split("+")[-1]) != 2 else s + ":00")
    if oid == 1114:
        return dt.datetime.fromisoformat(s)
    if oid == 1082:
        return dt.date.fromisoformat(s)
    if oid in (1009, 1015, 1016, 1007, 1005, 1231, 2951):
        items = _parse_array(s)
        if oid in (1016, 1007, 1005):
            return [int(x) if x is not None else None for x in items]
        if oid == 1231:
            return [decimal.Decimal(v) for v in items]
        if oid == 2951:
            return [uuid.UUID(x) if x is not None else None for x in items]
        return items
    return s


def _to_text(value: Any) -> bytes | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return b"t" if value else b"f"
    if isinstance(value, (list, tuple)):
        parts = []
        for v in value:
            if v is None:
                parts.append("NULL")
            else:
                parts.append('"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"')
        return ("{" + ",".join(parts) + "}").encode()
    if isinstance(value, dict):
        return json.dumps(value).encode()
    if isinstance(value, (dt.datetime, dt.date)):
        return value.isoformat().encode()
    return str(value).encode()


class Connection:
    def __init__(self, dbname: str, user: str | None = None, socket_dir: str | None = None, port: int | None = None):
        user = user or os.environ.get("PGUSER", "postgres")
        host = socket_dir or os.environ.get("PGHOST", "/tmp")
        port = port or int(os.environ.get("PGPORT", "5432"))
        if host.startswith("/"):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.connect(f"{host}/.s.PGSQL.{port}")
        else:  # TCP, e.g. the CI service container (trust authentication)
            self.sock = socket.create_connection((host, port), timeout=30)
            self.sock.settimeout(None)  # the limit is for connecting; a large load is one long statement
            self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # else every query waits about 40 ms for an ACK
        body = struct.pack(">I", 196608) + b"user\0" + user.encode() + b"\0database\0" + dbname.encode() + b"\0\0"
        self.sock.sendall(struct.pack(">I", len(body) + 4) + body)
        self._until_ready()

    def _recv(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("server closed the connection")
            buf += chunk
        return buf

    def _message(self) -> tuple[bytes, bytes]:
        kind = self._recv(1)
        length = struct.unpack(">I", self._recv(4))[0]
        return kind, self._recv(length - 4)

    @staticmethod
    def _error(body: bytes) -> DbError:
        fields = {}
        for part in body.split(b"\0"):
            if part:
                fields[chr(part[0])] = part[1:].decode("utf-8", "replace")
        return DbError(fields.get("C"), fields.get("M", "error"), fields.get("H"))

    def _until_ready(self) -> None:
        error = None
        while True:
            kind, body = self._message()
            if kind == b"R" and struct.unpack(">I", body[:4])[0] != 0:
                raise ConnectionError("only trust authentication is supported by the test client")
            if kind == b"E":
                error = self._error(body)
            if kind == b"Z":
                if error:
                    raise error
                return

    def _send(self, kind: bytes, body: bytes) -> None:
        self.sock.sendall(kind + struct.pack(">I", len(body) + 4) + body)

    def execute(self, sql: str, params: list[Any] | None = None) -> tuple[list[dict], int]:
        params = params or []
        self._send(b"P", b"\0" + sql.encode() + b"\0" + struct.pack(">H", 0))
        bind = b"\0\0" + struct.pack(">H", 0) + struct.pack(">H", len(params))
        for p in params:
            raw = _to_text(p)
            bind += struct.pack(">i", -1) if raw is None else struct.pack(">i", len(raw)) + raw
        bind += struct.pack(">H", 0)
        self._send(b"B", bind)
        self._send(b"D", b"P\0")
        self._send(b"E", b"\0" + struct.pack(">I", 0))
        self._send(b"S", b"")
        columns: list[tuple[str, int]] = []
        rows: list[dict] = []
        count = 0
        error = None
        while True:
            kind, body = self._message()
            if kind == b"T":
                n = struct.unpack(">H", body[:2])[0]
                pos, columns = 2, []
                for _ in range(n):
                    end = body.index(b"\0", pos)
                    name = body[pos:end].decode()
                    oid = struct.unpack(">I", body[end + 7:end + 11])[0]
                    columns.append((name, oid))
                    pos = end + 19
            elif kind == b"D":
                n = struct.unpack(">H", body[:2])[0]
                pos, row = 2, {}
                for i in range(n):
                    length = struct.unpack(">i", body[pos:pos + 4])[0]
                    pos += 4
                    raw = None if length == -1 else body[pos:pos + length]
                    pos += max(length, 0)
                    row[columns[i][0]] = _from_text(columns[i][1], raw)
                rows.append(row)
            elif kind == b"C":
                tag = body.rstrip(b"\0").split()
                count = int(tag[-1]) if tag and tag[-1].isdigit() else 0
            elif kind == b"E":
                error = self._error(body)
            elif kind == b"Z":
                if error:
                    raise error
                return rows, count

    def close(self) -> None:
        try:
            self._send(b"X", b"")
        finally:
            self.sock.close()


class WireDb:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def _run(self, query: str, params: dict[str, Any]) -> tuple[list[dict], int]:
        sql = SQL[query]
        names = params_of(sql)
        numbered = BIND.sub(lambda m: f"${names.index(m.group(1)) + 1}", sql)
        missing = [n for n in names if n not in params]
        if missing:
            raise KeyError(f"{query}: missing parameters {missing}")
        return self.conn.execute(numbered, [params[n] for n in names])

    def one(self, query: str, **params: Any) -> dict | None:
        rows, _ = self._run(query, params)
        return rows[0] if rows else None

    def must(self, query: str, **params: Any) -> dict:
        """One row that must exist; a missing row is a NotFound error."""
        row = self.one(query, **params)
        if row is None:
            from app.domain.errors import NotFound
            raise NotFound("The record was not found.")
        return row

    def all(self, query: str, **params: Any) -> list[dict]:
        return self._run(query, params)[0]

    def scalar(self, query: str, **params: Any) -> Any:
        rows, _ = self._run(query, params)
        return next(iter(rows[0].values())) if rows else None

    def run(self, query: str, **params: Any) -> int:
        return self._run(query, params)[1]

    def set_actor(self, *, user_id, actor) -> None:
        self.conn.execute("SELECT set_config('app.user_id', coalesce($1, ''), true), "
                          "set_config('app.actor', coalesce($2, ''), true)",
                          [str(user_id) if user_id else None, actor])

    def set_reason(self, reason) -> None:
        self.run("set_reason", reason=reason.strip() if reason else None)

    def sql(self, statement: str, *params: Any) -> list[dict]:
        return self.conn.execute(statement, list(params))[0]


class WireTxFactory:
    """One connection per transaction, connected as the given role."""

    def __init__(self, dbname: str, role: str) -> None:
        self.dbname = dbname
        self.role = role

    @contextmanager
    def __call__(self, context: Context) -> Iterator[WireDb]:
        conn = Connection(self.dbname)
        try:
            conn.execute("BEGIN")
            conn.execute(f"SET LOCAL ROLE {self.role}")
            conn.execute("SELECT set_config('app.tenant_id', coalesce($1, ''), true), "
                         "set_config('app.user_id', coalesce($2, ''), true), "
                         "set_config('app.actor', coalesce($3, ''), true), "
                         "set_config('app.reason', coalesce($4, ''), true)",
                         [str(context.tenant_id) if context.tenant_id else None,
                          str(context.user_id) if context.user_id else None, context.actor, context.reason])
            try:
                yield WireDb(conn)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        except DbError as exc:
            raise translate(exc) from exc
        finally:
            conn.close()
