"""
Kazanç Hesaplayıcı — izlenme süresi × cihaz × tarife + ödeme toplamları.
Görev log'larından otomatik kazanç tahmini üretir.
"""
import json
from datetime import datetime, timedelta
from database.db import Database
import config.settings as cfg


class EarningsCalculator:
    """Görev logları ve seans ödemelerinden kazanç hesabı."""

    def __init__(self, db: Database = None):
        self.db = db
        self.rates = self._load_rates()

    def _load_rates(self) -> dict:
        rates = dict(cfg.EARNINGS_RATES)
        if self.db:
            stored = self.db.get_setting("earnings_rates", {})
            if isinstance(stored, dict):
                rates.update(stored)
        return rates

    def save_rates(self, rates: dict) -> dict:
        merged = dict(cfg.EARNINGS_RATES)
        merged.update({k: float(v) for k, v in rates.items() if v is not None})
        self.rates = merged
        if self.db:
            self.db.set_setting("earnings_rates", merged)
        return {"success": True, "rates": merged}

    def get_rates(self) -> dict:
        return self.rates

    # ─── Hesaplama ─────────────────────────────────────────────

    def compute(self, days: int = 30) -> dict:
        """Belirtilen süre içindeki toplam kazanç tahmini."""
        since = (datetime.now() - timedelta(days=days)).isoformat()
        rows = self.db.conn.execute(
            "SELECT action, serial, status, details, timestamp FROM task_log "
            "WHERE timestamp >= ? ORDER BY id", (since,)
        ).fetchall()

        per_action = {}
        per_device = {}
        total = 0.0

        for r in rows:
            d = dict(r)
            details = {}
            try:
                details = json.loads(d["details"] or "{}")
            except (json.JSONDecodeError, TypeError):
                pass

            amount = self._amount_for(d["action"], details)
            if amount is None:
                continue

            serial = d["serial"] or "unknown"
            device = per_device.setdefault(serial, {"device": serial, "earnings": 0.0, "tasks": 0})
            action = per_action.setdefault(d["action"], {"action": d["action"], "earnings": 0.0, "tasks": 0})

            device["earnings"] += amount
            device["tasks"] += 1
            action["earnings"] += amount
            action["tasks"] += 1
            total += amount

        return {
            "days": days,
            "total_earnings": round(total, 2),
            "by_action": sorted(per_action.values(), key=lambda x: x["earnings"], reverse=True),
            "by_device": sorted(per_device.values(), key=lambda x: x["earnings"], reverse=True),
        }

    def _amount_for(self, action: str, details: dict) -> float | None:
        """Görev tipine göre kazanç miktarı (TL)."""
        r = self.rates

        if action in ("yt_channel_watch", "yt_watch", "ig_profile_visit", "ig_visit"):
            watch = float(details.get("watch_seconds", 0) or 0) / 60
            amt = watch * r.get("watch_per_min", 0)
            if details.get("liked"):
                amt += r.get("like", 0)
            return amt

        if action == "yt_engage" or action.startswith("yt"):
            watch = float(details.get("watch_seconds", 0) or 0) / 60
            amt = watch * r.get("watch_per_min", 0)
            if details.get("liked"):
                amt += r.get("like", 0)
            return amt

        if action.startswith("ig"):
            watch = float(details.get("watch_seconds", 0) or 0) / 60
            amt = watch * r.get("watch_per_min", 0)
            if details.get("liked"):
                amt += r.get("like", 0)
            return amt

        if action == "apk_install":
            return r.get("apk_install", 0) if details.get("success", True) else 0

        if action == "screenshot":
            return 0

        return None

    def customer_earnings(self) -> list[dict]:
        """Müşteri bazında kazanç + ödeme durumu (SessionManager üzerinden)."""
        # SessionManager'dan gelen özet + log tabanlı tahmini birleştir
        return []

    def summary(self, days: int = 30) -> dict:
        """Özet: kazanç tahmini + müşteri ödemeleri."""
        earned = self.compute(days)
        return earned
