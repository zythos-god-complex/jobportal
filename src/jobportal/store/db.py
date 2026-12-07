"""SQLite connection handling and migrations.

Threading model: one process, a scheduler (asyncio) and a web server. Writes go through a single
shared connection guarded by a re-entrant lock (each write block is one BEGIN IMMEDIATE transaction).
Reads use one connection per thread; WAL mode lets them run while a write is in progress.
All connections are in autocommit mode (isolation_level=None) so transactions are always explicit.
"""
from __future__ import annotations

import re
import sqlite3
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_MIGRATION_NAME = re.compile(r"^(\d{4})_[A-Za-z0-9_\-]+\.sql$")
BUSY_TIMEOUT_MS = 30_000


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ts(value: datetime) -> str:
    """Canonical stored form of a datetime (UTC, whole seconds). Naive values are taken as UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ts_opt(value: datetime | None) -> str | None:
    return None if value is None else ts(value)


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def connect(path: str | Path, *, check_same_thread: bool = False) -> sqlite3.Connection:
    """Open a connection with WAL, foreign keys, busy timeout and Row results.

    check_same_thread defaults to False because Database shares its write connection across threads
    (serialised by its lock). Plain callers may pass True.
    """
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(db_path),
        timeout=BUSY_TIMEOUT_MS / 1000,
        isolation_level=None,
        check_same_thread=check_same_thread,
    )
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _migration_files(directory: Path) -> list[tuple[int, str, Path]]:
    found: list[tuple[int, str, Path]] = []
    for file in directory.iterdir():
        match = _MIGRATION_NAME.match(file.name)
        if match:
            found.append((int(match.group(1)), file.stem, file))
    found.sort()
    versions = [v for v, _, _ in found]
    if len(versions) != len(set(versions)):
        raise RuntimeError(f"duplicate migration version numbers in {directory}")
    return found


def apply_migrations(conn: sqlite3.Connection, directory: Path | None = None) -> list[int]:
    """Apply every numbered migration not yet recorded in schema_version. Returns versions applied now.

    Each file runs in its own transaction together with its schema_version row, so a failing
    migration leaves the database at the previous version.
    """
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    done = {row[0] for row in conn.execute("SELECT version FROM schema_version")}
    applied: list[int] = []
    for version, name, file in _migration_files(directory or MIGRATIONS_DIR):
        if version in done:
            continue
        sql = file.read_text(encoding="utf-8")
        safe_name = name.replace("'", "''")
        script = (
            "BEGIN IMMEDIATE;\n"
            f"{sql}\n;\n"
            f"INSERT INTO schema_version(version, name, applied_at) VALUES ({version}, '{safe_name}', '{ts(utcnow())}');\n"
            "COMMIT;"
        )
        try:
            conn.executescript(script)
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        applied.append(version)
    return applied


def schema_version(conn: sqlite3.Connection) -> int:
    try:
        row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
    except sqlite3.OperationalError:
        return 0
    return int(row[0] or 0)


class Database:
    """Thread-safe access to one SQLite file. See module docstring for the model."""

    def __init__(self, path: str | Path, *, migrate: bool = True):
        self.path = Path(path)
        self._local = threading.local()
        self._write_lock = threading.RLock()
        self._write_conn: sqlite3.Connection | None = None
        self._depth = 0
        self._readers: list[sqlite3.Connection] = []
        self._readers_lock = threading.Lock()
        if migrate:
            self.migrate()

    def _write_connection(self) -> sqlite3.Connection:
        if self._write_conn is None:
            self._write_conn = connect(self.path)
        return self._write_conn

    def read(self) -> sqlite3.Connection:
        """The calling thread's read connection. Use for SELECTs only; fetch all rows before returning."""
        conn: sqlite3.Connection | None = getattr(self._local, "conn", None)
        if conn is None:
            conn = connect(self.path, check_same_thread=True)
            self._local.conn = conn
            with self._readers_lock:
                self._readers.append(conn)
        return conn

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """Serialised write transaction. Re-entrant: a nested block joins the outer transaction."""
        with self._write_lock:
            conn = self._write_connection()
            if self._depth > 0:
                self._depth += 1
                try:
                    yield conn
                finally:
                    self._depth -= 1
                return
            conn.execute("BEGIN IMMEDIATE")
            self._depth = 1
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            finally:
                self._depth = 0

    def migrate(self) -> list[int]:
        with self._write_lock:
            return apply_migrations(self._write_connection())

    def close(self) -> None:
        """Close every connection. Reader connections of other threads are closed best-effort."""
        with self._write_lock:
            if self._write_conn is not None:
                self._write_conn.close()
                self._write_conn = None
        with self._readers_lock:
            for conn in self._readers:
                try:
                    conn.close()
                except sqlite3.ProgrammingError:
                    pass  # belongs to another thread; it is released when that thread ends
            self._readers.clear()
        self._local = threading.local()


def main(argv: list[str] | None = None) -> int:
    """`python -m jobportal.store.db [db_path]`: create or upgrade the database (used by update.bat)."""
    args = sys.argv[1:] if argv is None else argv
    path = Path(args[0]) if args else Path("data") / "jobportal.db"
    conn = connect(path, check_same_thread=True)
    try:
        applied = apply_migrations(conn)
        print(f"{path}: schema version {schema_version(conn)}" + (f" (applied {applied})" if applied else " (up to date)"))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
