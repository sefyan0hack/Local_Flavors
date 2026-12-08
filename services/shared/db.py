import os
import sqlite3
import threading
import time
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR") or Path(__file__).resolve().parents[1] / "data")
DATABASE_PATH = DATA_DIR / os.getenv("SQLITE_FILE", "saveurs.db")
RETRIES = 5
LOCAL = threading.local()


def _connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout=30000")
    connection.execute("PRAGMA synchronous=NORMAL")
    mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
    if str(mode).lower() != "wal":
        connection.execute("PRAGMA journal_mode=WAL")
    return connection


def _connection() -> sqlite3.Connection:
    connection = getattr(LOCAL, "connection", None)
    if connection is None:
        connection = _connect()
        LOCAL.connection = connection
    return connection


def _discard() -> None:
    connection = getattr(LOCAL, "connection", None)
    LOCAL.connection = None
    if connection is not None:
        try:
            connection.close()
        except Exception:
            pass


def _retryable(exc: Exception) -> bool:
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    message = str(exc).lower()
    return "locked" in message or "busy" in message


def _run(action, write=True):
    last_error = None
    for attempt in range(RETRIES):
        try:
            connection = _connection()
            result = action(connection)
            if write:
                connection.commit()
            return result
        except Exception as exc:
            last_error = exc
            if write:
                try:
                    _connection().rollback()
                except Exception:
                    pass
            if not _retryable(exc) or attempt == RETRIES - 1:
                _discard()
                raise
            _discard()
            time.sleep(0.2 * (attempt + 1))
    raise last_error


def execute(store: str, sql: str, params=()) -> int:
    def action(connection):
        cursor = connection.execute(sql, params)
        return cursor.lastrowid

    return _run(action)


def executemany(store: str, sql: str, rows) -> None:
    def action(connection):
        connection.executemany(sql, rows)

    _run(action)


def query(store: str, sql: str, params=()) -> list[dict]:
    def action(connection):
        return [dict(row) for row in connection.execute(sql, params).fetchall()]

    return _run(action, write=False)


def script(store: str, sql: str) -> None:
    def action(connection):
        connection.executescript(sql)

    _run(action)
