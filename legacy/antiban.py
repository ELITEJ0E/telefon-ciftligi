"""
Anti-Ban Modülü — görevler arası rastgele gecikme, insan benzeri davranış.
"""
import time
import random
import logging
from typing import Callable
from database.db import Database
import config.settings as cfg

logger = logging.getLogger(__name__)


class AntiBan:
    """Rastgele gecikmelerle insan benzeri davranış simülasyonu."""

    def __init__(self, db: Database = None, min_delay: float = None, max_delay: float = None):
        self.db = db
        self.min_delay = min_delay if min_delay is not None else cfg.ANTIBAN_MIN_DELAY
        self.max_delay = max_delay if max_delay is not None else cfg.ANTIBAN_MAX_DELAY
        self._load_settings()

    def _load_settings(self):
        if self.db:
            stored = self.db.get_setting("antiban", None)
            if isinstance(stored, dict):
                self.min_delay = stored.get("min_delay", self.min_delay)
                self.max_delay = stored.get("max_delay", self.max_delay)

    def save_settings(self, min_delay: float, max_delay: float) -> dict:
        self.min_delay = max(float(min_delay), 0)
        self.max_delay = max(float(max_delay), self.min_delay)
        if self.db:
            self.db.set_setting("antiban", {"min_delay": self.min_delay, "max_delay": self.max_delay})
        return {"success": True, "min_delay": self.min_delay, "max_delay": self.max_delay}

    def get_settings(self) -> dict:
        return {"min_delay": self.min_delay, "max_delay": self.max_delay}

    def wait(self):
        """Görev öncesi rastgele bekle."""
        if self.max_delay <= 0:
            return
        delay = random.uniform(self.min_delay, self.max_delay)
        time.sleep(delay)
        return delay

    def run(self, task_fn: Callable, **kwargs):
        """Rastgele bekleme + görevi çalıştır."""
        delay = self.wait()
        result = task_fn(**kwargs)
        return {"antiban_delay": round(delay, 1) if delay else 0, "result": result}
