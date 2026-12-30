"""
Database — SQLite ile cihaz geçmişi ve görev logları.
Ders 10: Log sistemi, görev planlayıcı.
"""
import sqlite3
import json
import threading
from datetime import datetime
from pathlib import Path
import config.settings as cfg


class Database:
    """PhoneFarm veritabanı."""

    def __init__(self, db_path: str = None):
        self.db_path = str(db_path or cfg.DATABASE_PATH)
        self._local = threading.local()
        self._init_db()

    @property
    def conn(self):
        """Thread-local bağlantı."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
        return self._local.conn

    def _init_db(self):
        """Tabloları oluştur."""
        c = self.conn.cursor()
        c.executescript("""
            CREATE TABLE IF NOT EXISTS devices (
                serial TEXT PRIMARY KEY,
                model TEXT,
                manufacturer TEXT,
                android_version TEXT,
                screen_size TEXT,
                first_seen TEXT,
                last_seen TEXT
            );

            CREATE TABLE IF NOT EXISTS device_status (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                serial TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                battery_level INTEGER,
                battery_status TEXT,
                battery_temp TEXT,
                online INTEGER,
                FOREIGN KEY (serial) REFERENCES devices(serial)
            );

            CREATE TABLE IF NOT EXISTS task_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                action TEXT NOT NULL,       -- install, uninstall, screenshot, shell, reboot
                serial TEXT,
                status TEXT NOT NULL,       -- success, failed, running
                details TEXT,               -- JSON
                duration_ms INTEGER
            );

            CREATE TABLE IF NOT EXISTS installed_apps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                serial TEXT NOT NULL,
                package TEXT NOT NULL,
                first_seen TEXT,
                last_seen TEXT,
                UNIQUE(serial, package)
            );

            CREATE TABLE IF NOT EXISTS batch_tasks (
                id TEXT PRIMARY KEY,
                task_type TEXT NOT NULL,
                name TEXT,
                config TEXT,
                mode TEXT DEFAULT 'interval',
                interval_minutes INTEGER DEFAULT 1,
                schedule_times TEXT,
                enabled INTEGER DEFAULT 1,
                last_run TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );

            CREATE TABLE IF NOT EXISTS device_groups (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                serials TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                username TEXT NOT NULL,
                password TEXT,
                serial TEXT,
                status TEXT DEFAULT 'active',
                notes TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS proxies (
                id TEXT PRIMARY KEY,
                name TEXT,
                ip TEXT NOT NULL,
                port INTEGER NOT NULL,
                username TEXT,
                password TEXT,
                protocol TEXT DEFAULT 'http',
                assigned_serial TEXT,
                status TEXT DEFAULT 'active',
                created_at TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_status_serial ON device_status(serial);
            CREATE INDEX IF NOT EXISTS idx_status_ts ON device_status(timestamp);
            CREATE INDEX IF NOT EXISTS idx_task_ts ON task_log(timestamp);
        """)
        self.conn.commit()

    # ─── Cihaz ────────────────────────────────────────────────────

    def upsert_device(self, info: dict):
        """Cihazı ekle/güncelle."""
        self.conn.execute("""
            INSERT INTO devices (serial, model, manufacturer, android_version,
                                 screen_size, first_seen, last_seen)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(serial) DO UPDATE SET
                model=excluded.model,
                manufacturer=excluded.manufacturer,
                android_version=excluded.android_version,
                screen_size=excluded.screen_size,
                last_seen=excluded.last_seen
        """, (
            info["serial"],
            info.get("model", ""),
            info.get("manufacturer", ""),
            info.get("android_version", ""),
            info.get("screen_size", ""),
            info.get("first_seen", datetime.now().isoformat()),
            info.get("last_seen", datetime.now().isoformat()),
        ))
        self.conn.commit()

    def log_status(self, serial: str, battery_level: int = None,
                   battery_status: str = None, battery_temp: str = None,
                   online: bool = True):
        """Cihaz durumunu logla."""
        self.conn.execute("""
            INSERT INTO device_status (serial, timestamp, battery_level,
                                       battery_status, battery_temp, online)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (serial, datetime.now().isoformat(), battery_level,
              battery_status, battery_temp, 1 if online else 0))
        self.conn.commit()

    # ─── Görev Log ────────────────────────────────────────────────

    def log_task(self, action: str, serial: str, status: str,
                 details: dict = None, duration_ms: int = None):
        """Görevi logla."""
        self.conn.execute("""
            INSERT INTO task_log (timestamp, action, serial, status, details, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            datetime.now().isoformat(), action, serial, status,
            json.dumps(details or {}), duration_ms
        ))
        self.conn.commit()

    def get_recent_tasks(self, limit: int = 50) -> list[dict]:
        """Son görevleri getir."""
        rows = self.conn.execute(
            "SELECT * FROM task_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def get_device_history(self, serial: str, limit: int = 20) -> list[dict]:
        """Cihazın durum geçmişini getir."""
        rows = self.conn.execute(
            "SELECT * FROM device_status WHERE serial=? ORDER BY id DESC LIMIT ?",
            (serial, limit)
        ).fetchall()
        return [dict(r) for r in rows]

    # ─── İstatistik ───────────────────────────────────────────────

    def stats(self) -> dict:
        """Genel istatistikler."""
        c = self.conn.cursor()
        c.execute("SELECT COUNT(*) FROM devices")
        total_devices = c.fetchone()[0]

        c.execute("SELECT COUNT(*) FROM task_log")
        total_tasks = c.fetchone()[0]

        c.execute("SELECT COUNT(*) FROM task_log WHERE status='success'")
        success_tasks = c.fetchone()[0]

        c.execute("""
            SELECT action, COUNT(*) as cnt FROM task_log
            GROUP BY action ORDER BY cnt DESC LIMIT 10
        """)
        top_actions = [{"action": r["action"], "count": r["cnt"]}
                       for r in c.fetchall()]

        return {
            "total_devices": total_devices,
            "total_tasks": total_tasks,
            "successful_tasks": success_tasks,
            "top_actions": top_actions,
        }

    # ─── Uygulama Kaydı ───────────────────────────────────────────

    def log_installed_app(self, serial: str, package: str):
        """Yüklenen uygulamayı kaydet."""
        now = datetime.now().isoformat()
        self.conn.execute("""
            INSERT INTO installed_apps (serial, package, first_seen, last_seen)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(serial, package) DO UPDATE SET last_seen=?
        """, (serial, package, now, now, now))
        self.conn.commit()

    def log_uninstalled_app(self, serial: str, package: str):
        """Kaldırılan uygulamayı sil."""
        self.conn.execute(
            "DELETE FROM installed_apps WHERE serial=? AND package=?",
            (serial, package)
        )
        self.conn.commit()

    def get_device_apps(self, serial: str) -> list[dict]:
        """Cihazın yüklü uygulama kaydı."""
        rows = self.conn.execute(
            "SELECT * FROM installed_apps WHERE serial=?", (serial,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ─── Otonom Görevler ──────────────────────────────────────

    def upsert_batch_task(self, task: dict):
        """Otonom görevi ekle/güncelle."""
        self.conn.execute("""
            INSERT INTO batch_tasks (id, task_type, name, config, mode,
                                     interval_minutes, schedule_times, enabled,
                                     last_run, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                task_type=excluded.task_type,
                name=excluded.name,
                config=excluded.config,
                mode=excluded.mode,
                interval_minutes=excluded.interval_minutes,
                schedule_times=excluded.schedule_times,
                enabled=excluded.enabled,
                last_run=excluded.last_run
        """, (
            task["id"],
            task.get("task_type", ""),
            task.get("name", ""),
            json.dumps(task.get("config", {})),
            task.get("mode", "interval"),
            task.get("interval_minutes", 1),
            json.dumps(task.get("schedule_times", [])),
            1 if task.get("enabled") else 0,
            task.get("last_run"),
            task.get("created_at", datetime.now().isoformat()),
        ))
        self.conn.commit()

    def get_all_batch_tasks(self) -> list[dict]:
        """Tüm otonom görevleri getir."""
        rows = self.conn.execute("SELECT * FROM batch_tasks").fetchall()
        tasks = []
        for r in rows:
            d = dict(r)
            try:
                d["config"] = json.loads(d.get("config") or "{}")
            except json.JSONDecodeError:
                d["config"] = {}
            try:
                d["schedule_times"] = json.loads(d.get("schedule_times") or "[]")
            except json.JSONDecodeError:
                d["schedule_times"] = []
            d["enabled"] = bool(d.get("enabled"))
            tasks.append(d)
        return tasks

    def delete_batch_task(self, task_id: str):
        """Otonom görevi sil."""
        self.conn.execute("DELETE FROM batch_tasks WHERE id=?", (task_id,))
        self.conn.commit()

    # ─── Ayarlar (KV) ─────────────────────────────────────────

    def get_setting(self, key: str, default=None):
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        return json.loads(row["value"])

    def set_setting(self, key: str, value):
        self.conn.execute("""
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """, (key, json.dumps(value)))
        self.conn.commit()

    def get_all_settings(self) -> dict:
        rows = self.conn.execute("SELECT * FROM settings").fetchall()
        result = {}
        for r in rows:
            try:
                result[r["key"]] = json.loads(r["value"])
            except json.JSONDecodeError:
                result[r["key"]] = r["value"]
        return result

    # ─── Cihaz Grupları ───────────────────────────────────────

    def upsert_device_group(self, group: dict):
        self.conn.execute("""
            INSERT INTO device_groups (id, name, serials, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name, serials=excluded.serials
        """, (
            group["id"], group.get("name", ""),
            json.dumps(group.get("serials", [])),
            group.get("created_at", datetime.now().isoformat())
        ))
        self.conn.commit()

    def get_all_device_groups(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM device_groups").fetchall()
        groups = []
        for r in rows:
            d = dict(r)
            try:
                d["serials"] = json.loads(d.get("serials") or "[]")
            except json.JSONDecodeError:
                d["serials"] = []
            groups.append(d)
        return groups

    def delete_device_group(self, group_id: str):
        self.conn.execute("DELETE FROM device_groups WHERE id=?", (group_id,))
        self.conn.commit()

    # ─── Çoklu Hesap Yönetimi ─────────────────────────────────

    def upsert_account(self, acc: dict):
        self.conn.execute("""
            INSERT INTO accounts (id, platform, username, password, serial, status, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                platform=excluded.platform,
                username=excluded.username,
                password=excluded.password,
                serial=excluded.serial,
                status=excluded.status,
                notes=excluded.notes
        """, (
            acc["id"], acc.get("platform", ""), acc.get("username", ""),
            acc.get("password", ""), acc.get("serial", ""),
            acc.get("status", "active"), acc.get("notes", ""),
            acc.get("created_at", datetime.now().isoformat())
        ))
        self.conn.commit()

    def get_all_accounts(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM accounts ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]

    def delete_account(self, account_id: str):
        self.conn.execute("DELETE FROM accounts WHERE id=?", (account_id,))
        self.conn.commit()

    # ─── Proxy Yönetimi ───────────────────────────────────────

    def upsert_proxy(self, proxy: dict):
        self.conn.execute("""
            INSERT INTO proxies (id, name, ip, port, username, password, protocol, assigned_serial, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=excluded.name,
                ip=excluded.ip,
                port=excluded.port,
                username=excluded.username,
                password=excluded.password,
                protocol=excluded.protocol,
                assigned_serial=excluded.assigned_serial,
                status=excluded.status
        """, (
            proxy["id"], proxy.get("name", ""), proxy.get("ip", ""),
            proxy.get("port", 0), proxy.get("username", ""),
            proxy.get("password", ""), proxy.get("protocol", "http"),
            proxy.get("assigned_serial", ""), proxy.get("status", "active"),
            proxy.get("created_at", datetime.now().isoformat())
        ))
        self.conn.commit()

    def get_all_proxies(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM proxies ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]

    def delete_proxy(self, proxy_id: str):
        self.conn.execute("DELETE FROM proxies WHERE id=?", (proxy_id,))
        self.conn.commit()

    # ─── Görev İstatistikleri ─────────────────────────────────

    def task_stats(self, days: int = 14) -> dict:
        """Günlük görev aktivitesi + başarı oranı."""
        from datetime import timedelta
        since = (datetime.now() - timedelta(days=days)).isoformat()

        rows = self.conn.execute(
            "SELECT date(timestamp) as day, status, COUNT(*) as cnt "
            "FROM task_log WHERE timestamp >= ? GROUP BY day, status ORDER BY day",
            (since,)
        ).fetchall()

        by_day = {}
        for r in rows:
            d = by_day.setdefault(r["day"], {"success": 0, "failed": 0, "total": 0})
            d[r["status"]] = r["cnt"]
            d["total"] += r["cnt"]

        # Başarı oranı
        total = sum(d["total"] for d in by_day.values())
        success = sum(d.get("success", 0) for d in by_day.values())
        success_rate = round(success / total * 100, 1) if total else 0

        # Action bazında dağılım
        action_rows = self.conn.execute(
            "SELECT action, COUNT(*) as cnt, SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) as ok "
            "FROM task_log WHERE timestamp >= ? GROUP BY action ORDER BY cnt DESC",
            (since,)
        ).fetchall()

        return {
            "days": days,
            "daily": by_day,
            "total": total,
            "success": success,
            "failed": total - success,
            "success_rate": success_rate,
            "by_action": [
                {"action": r["action"], "count": r["cnt"], "success": r["ok"] or 0}
                for r in action_rows
            ]
        }

    # ─── Rapor Export Sorguları ───────────────────────────────

    def export_sessions(self) -> list[dict]:
        """Seans/ödeme raporu için satırlar."""
        rows = self.conn.execute(
            "SELECT * FROM task_log WHERE action LIKE 'session%' OR action='payment_update' "
            "ORDER BY id DESC LIMIT 500"
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            try:
                d["details"] = json.loads(d["details"] or "{}")
            except json.JSONDecodeError:
                d["details"] = {}
            result.append(d)
        return result

    def export_task_log(self, limit: int = 1000) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM task_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            try:
                d["details"] = json.loads(d["details"] or "{}")
            except json.JSONDecodeError:
                d["details"] = {}
            result.append(d)
        return result
