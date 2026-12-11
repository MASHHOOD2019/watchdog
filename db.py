"""SQLite storage for Watchdog.

Two tables:
  sites  - the URLs being monitored and their settings
  checks - one row per HTTP check (status code, response time, ok flag)
  events - state-change log (site went DOWN or came back UP)
"""

import sqlite3

import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sites (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    url          TEXT NOT NULL UNIQUE,
    interval_sec INTEGER NOT NULL DEFAULT 60,
    timeout_sec  INTEGER NOT NULL DEFAULT 15,
    retries      INTEGER NOT NULL DEFAULT 2,
    enabled      INTEGER NOT NULL DEFAULT 1,
    created_at   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS checks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id     INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    ts          REAL NOT NULL,
    ok          INTEGER NOT NULL,
    status_code INTEGER,
    response_ms REAL,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS idx_checks_site_ts ON checks(site_id, ts);
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id    INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    ts         REAL NOT NULL,
    event_type TEXT NOT NULL,
    detail     TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
"""


class Database:

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self._lock = threading.Lock()


    # ---- sites ----


    def add_site(self, name: str, url: str, interval_sec: int = 60,
                 timeout_sec: int = 15, retries: int = 2) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO sites (name, url, interval_sec, timeout_sec, retries, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (name, url, interval_sec, timeout_sec, retries, time.time()),
            )
            self._conn.commit()
            return cur.lastrowid


    def list_sites(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM sites ORDER BY name").fetchall()
            return [dict(r) for r in rows]


    def get_site(self, site_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM sites WHERE id = ?", (site_id,)).fetchone()
            return dict(row) if row else None


    def update_site(self, site_id: int, **fields) -> bool:
        allowed = {"name", "url", "interval_sec", "timeout_sec", "retries", "enabled"}
        fields = {k: v for k, v in fields.items() if k in allowed}
        if not fields:
            return False
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self._lock:
            self._conn.execute(
                f"UPDATE sites SET {sets} WHERE id = ?", (*fields.values(), site_id)
            )
            self._conn.commit()
            return True


    def delete_site(self, site_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM checks WHERE site_id = ?", (site_id,))
            self._conn.execute("DELETE FROM events WHERE site_id = ?", (site_id,))
            self._conn.execute("DELETE FROM sites WHERE id = ?", (site_id,))
            self._conn.commit()


    # ---- checks ----


    def record_check(self, site_id: int, ok: bool, status_code: int | None,
                     response_ms: float | None, error: str | None = None) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO checks (site_id, ts, ok, status_code, response_ms, error)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (site_id, time.time(), int(ok), status_code, response_ms, error),
            )
            self._conn.commit()


    def latest_check(self, site_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM checks WHERE site_id = ? ORDER BY ts DESC LIMIT 1",
                (site_id,),
            ).fetchone()
            return dict(row) if row else None


    def recent_checks(self, site_id: int, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM checks WHERE site_id = ? ORDER BY ts DESC LIMIT ?",
                (site_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]


    def uptime(self, site_id: int, hours: float) -> dict:
        """Return uptime percentage and check counts over the last N hours."""
        since = time.time() - hours * 3600
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS total, SUM(ok) AS ok_count,"
                " AVG(response_ms) AS avg_ms, MAX(response_ms) AS max_ms"
                " FROM checks WHERE site_id = ? AND ts >= ?",
                (site_id, since),
            ).fetchone()
            total = row["total"] or 0
            ok_count = row["ok_count"] or 0
            return {
                "total": total,
                "ok": ok_count,
                "pct": round(100.0 * ok_count / total, 2) if total else None,
                "avg_ms": round(row["avg_ms"], 1) if row["avg_ms"] is not None else None,
                "max_ms": round(row["max_ms"], 1) if row["max_ms"] is not None else None,
            }


    # ---- events ----


    def record_event(self, site_id: int, event_type: str, detail: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO events (site_id, ts, event_type, detail) VALUES (?, ?, ?, ?)",
                (site_id, time.time(), event_type, detail),
            )
            self._conn.commit()


    def recent_events(self, limit: int = 30) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT e.*, s.name AS site_name, s.url AS site_url"
                " FROM events e JOIN sites s ON s.id = e.site_id"
                " ORDER BY e.ts DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]


    def close(self) -> None:
        with self._lock:
            self._conn.close()
