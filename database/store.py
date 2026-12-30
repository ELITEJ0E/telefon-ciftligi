"""SQLite storage for phone names, automations and the activity log."""
import json
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path


class Store:
    def __init__(self, path: Path):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock, self._db:
            self._db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS phone_names (id TEXT PRIMARY KEY, name TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS automations (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL,
                    steps TEXT NOT NULL,      -- JSON list
                    phones TEXT NOT NULL,     -- JSON list of phone IDs; empty = all connected
                    schedule TEXT NOT NULL,   -- JSON {type: manual|interval|daily, minutes, time}
                    enabled INTEGER NOT NULL DEFAULT 1,
                    next_run TEXT, last_run TEXT);
                CREATE TABLE IF NOT EXISTS activity (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL,
                    phone TEXT NOT NULL, action TEXT NOT NULL, ok INTEGER NOT NULL, message TEXT NOT NULL);
            """)
            columns = {r["name"] for r in self._db.execute("PRAGMA table_info(automations)")}
            if "channels" not in columns:       # added later: JSON list of channel links; empty = none
                self._db.execute("ALTER TABLE automations ADD COLUMN channels TEXT NOT NULL DEFAULT '[]'")

    def _write(self, sql: str, args=()) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, args).rowcount

    def _read(self, sql: str, args=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    # ─── Phone names ──────────────────────────────────────────

    def names(self) -> dict[str, str]:
        return {r["id"]: r["name"] for r in self._read("SELECT * FROM phone_names")}

    def rename(self, phone_id: str, name: str) -> None:
        if name:
            self._write("INSERT INTO phone_names VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET name=excluded.name",
                        (phone_id, name))
        else:
            self._write("DELETE FROM phone_names WHERE id=?", (phone_id,))

    # ─── Automations ──────────────────────────────────────────

    def automations(self) -> list[dict]:
        rows = self._read("SELECT * FROM automations ORDER BY name COLLATE NOCASE")
        for r in rows:
            for field in ("steps", "phones", "schedule", "channels"):
                r[field] = json.loads(r[field])
            r["enabled"] = bool(r["enabled"])
        return rows

    def automation(self, automation_id: str) -> dict | None:
        return next((a for a in self.automations() if a["id"] == automation_id), None)

    def save_automation(self, a: dict) -> str:
        automation_id = a.get("id") or uuid.uuid4().hex[:10]
        self._write("""INSERT INTO automations (id, name, steps, phones, schedule, enabled, next_run, channels)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET
                       name=excluded.name, steps=excluded.steps, phones=excluded.phones,
                       schedule=excluded.schedule, enabled=excluded.enabled, next_run=excluded.next_run,
                       channels=excluded.channels""",
                    (automation_id, a["name"], json.dumps(a["steps"]), json.dumps(a["phones"]),
                     json.dumps(a["schedule"]), int(a["enabled"]), a["next_run"], json.dumps(a.get("channels", []))))
        return automation_id

    def set_next_run(self, automation_id: str, next_run: str | None) -> None:
        self._write("UPDATE automations SET next_run=? WHERE id=?", (next_run, automation_id))

    def set_enabled(self, automation_id: str, enabled: bool, next_run: str | None) -> None:
        self._write("UPDATE automations SET enabled=?, next_run=? WHERE id=?", (int(enabled), next_run, automation_id))

    def mark_run(self, automation_id: str) -> None:
        self._write("UPDATE automations SET last_run=? WHERE id=?",
                    (datetime.now().isoformat(timespec="seconds"), automation_id))

    def delete_automation(self, automation_id: str) -> int:
        return self._write("DELETE FROM automations WHERE id=?", (automation_id,))

    # ─── Activity ─────────────────────────────────────────────

    def log(self, phone: str, action: str, ok: bool, message: str = "") -> None:
        self._write("INSERT INTO activity (time, phone, action, ok, message) VALUES (?, ?, ?, ?, ?)",
                    (datetime.now().isoformat(timespec="seconds"), phone, action, int(ok), message))

    def activity(self, limit: int = 200) -> list[dict]:
        return self._read("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (limit,))
