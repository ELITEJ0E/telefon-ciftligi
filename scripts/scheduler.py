"""
Otonom Görev Zamanlayıcı — belirlenen aralıklarla/saatlerde toplu işlemler.
Interval (her N dk) ve daily (belirlenen saatler) modları.
"""
import json
import threading
import time
import uuid
from datetime import datetime
from typing import Optional
from database.db import Database


class Scheduler:
    """Zamanlanmış toplu görevleri yönetir."""

    def __init__(self, db: Database = None):
        self.db = db
        self._lock = threading.Lock()
        self._tasks: dict[str, dict] = {}
        self._executor = None  # görev tipine göre işi çalıştıran fonksiyon
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._load_persisted()

    # ─── Görev Yönetimi ───────────────────────────────────────

    def add_task(self, task_type: str, name: str, config: dict,
                 mode: str = "interval", interval_minutes: int = 1,
                 schedule_times: list[str] = None) -> dict:
        """Yeni görev ekle."""
        task_id = uuid.uuid4().hex[:8]
        task = {
            "id": task_id,
            "task_type": task_type,
            "name": name,
            "config": config,
            "mode": mode,
            "interval_minutes": interval_minutes,
            "schedule_times": schedule_times or [],
            "enabled": True,
            "last_run": None,
            "last_trigger_key": None,
            "created_at": datetime.now().isoformat(),
        }
        with self._lock:
            self._tasks[task_id] = task
        self._persist(task)
        return {"success": True, "task": task}

    def remove_task(self, task_id: str) -> dict:
        with self._lock:
            task = self._tasks.pop(task_id, None)
        if task and self.db:
            self.db.delete_batch_task(task_id)
        return {"success": True} if task else {"success": False, "error": "Görev bulunamadı"}

    def set_enabled(self, task_id: str, enabled: bool) -> dict:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return {"success": False, "error": "Görev bulunamadı"}
            task["enabled"] = enabled
            self._persist(task)
        return {"success": True, "task": task}

    def list_tasks(self) -> list[dict]:
        with self._lock:
            return list(self._tasks.values())

    def get_task(self, task_id: str) -> Optional[dict]:
        with self._lock:
            return self._tasks.get(task_id)

    def run_now(self, task_id: str) -> dict:
        """Görevi hemen çalıştır."""
        task = self.get_task(task_id)
        if not task:
            return {"success": False, "error": "Görev bulunamadı"}
        threading.Thread(target=self._execute_task, args=(task,), daemon=True).start()
        return {"success": True, "message": f"{task['name']} başlatıldı"}

    # ─── Zamanlama Mantığı ────────────────────────────────────

    def _is_due(self, task: dict, now: datetime) -> bool:
        if not task.get("enabled"):
            return False

        if task["mode"] == "interval":
            interval = max(int(task.get("interval_minutes", 1)), 1) * 60
            if task.get("last_run"):
                try:
                    last = datetime.fromisoformat(task["last_run"])
                    return (now - last).total_seconds() >= interval
                except ValueError:
                    return True
            return True
        else:  # daily — belirlenen saatler
            current = now.strftime("%H:%M")
            for t in task.get("schedule_times", []):
                if current == t and task.get("last_trigger_key") != f"{now.date()}_{t}":
                    task["last_trigger_key"] = f"{now.date()}_{t}"
                    return True
            return False

    def _run_loop(self):
        while self._running:
            now = datetime.now()
            tasks_to_run = []
            with self._lock:
                for task in self._tasks.values():
                    if self._is_due(task, now):
                        task["last_run"] = now.isoformat()
                        tasks_to_run.append(task)
                        self._persist(task)
            for task in tasks_to_run:
                threading.Thread(target=self._execute_task, args=(task,), daemon=True).start()
            time.sleep(15)

    def _execute_task(self, task: dict):
        """Görevi çalıştır — dışarıdan atanan executor ile."""
        if not self._executor:
            return
        try:
            self._executor(task)
            if self.db:
                self.db.log_task("scheduler_run", task["id"], "success",
                                 {"type": task["task_type"], "name": task["name"]})
        except Exception as e:
            if self.db:
                self.db.log_task("scheduler_run", task["id"], "failed",
                                 {"error": str(e)})

    # ─── Kalıcılık ────────────────────────────────────────────

    def _persist(self, task: dict):
        if self.db:
            self.db.upsert_batch_task(task)

    def _load_persisted(self):
        if not self.db:
            return
        for task in self.db.get_all_batch_tasks():
            self._tasks[task["id"]] = task

    # ─── Başlat / Durdur ──────────────────────────────────────

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
