"""Postgres access: reused connections, and the schema migrations."""

import os
import queue
import threading
import time
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from .schema import MIGRATIONS

# Any fixed number works: it stops two instances migrating at once.
SCHEMA_LOCK = 5488928
MAX_IDLE = 8
# An idle connection may have been dropped by the server, so check older ones.
TRUST_SECONDS = 15

_idle = queue.LifoQueue(MAX_IDLE)
_schema_ready = False
_schema_guard = threading.Lock()


def _connect():
    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USERNAME"],
        password=os.environ["DB_PASSWORD"],
        # Wasmer's certificate comes from a private CA, so "require" (encrypted,
        # chain not verified) is the strictest mode that works there.
        sslmode=os.environ.get("DB_SSLMODE", "require"),
        connect_timeout=10,
        row_factory=dict_row,
    )


def _checkout():
    while True:
        try:
            conn, idle_since = _idle.get_nowait()
        except queue.Empty:
            return _connect()
        if time.monotonic() - idle_since < TRUST_SECONDS:
            return conn
        try:
            conn.execute("SELECT 1")
            conn.rollback()
            return conn
        except psycopg.Error:
            conn.close()


def _checkin(conn):
    if conn.closed:
        return
    try:
        _idle.put_nowait((conn, time.monotonic()))
    except queue.Full:
        conn.close()


def close_idle():
    while True:
        try:
            _idle.get_nowait()[0].close()
        except queue.Empty:
            return


def migrate(conn):
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (SCHEMA_LOCK,))
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version integer NOT NULL)")
    row = conn.execute("SELECT max(version) AS version FROM schema_version").fetchone()
    done = row["version"] or 0
    for version, sql in enumerate(MIGRATIONS, start=1):
        if version > done:
            conn.execute(sql)
            conn.execute("INSERT INTO schema_version VALUES (%s)", (version,))
    conn.commit()


@contextmanager
def db():
    """A connection for one transaction: commits on success, else rolls back."""
    global _schema_ready
    conn = _checkout()
    try:
        if not _schema_ready:
            with _schema_guard:
                if not _schema_ready:
                    migrate(conn)
                    _schema_ready = True
        yield conn
        conn.commit()
    except BaseException:
        try:
            conn.rollback()
        except psycopg.Error:
            conn.close()
        raise
    finally:
        _checkin(conn)
