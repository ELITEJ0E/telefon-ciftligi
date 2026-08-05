"""
Cihaz Sağlık Monitörü — sıcaklık/şarj takibi, eşik aşılınca bildirim.
"""
import threading
import time
import logging
from datetime import datetime
from adb.adb_manager import ADBManager
from database.db import Database
import config.settings as cfg

logger = logging.getLogger(__name__)


class HealthMonitor:
    """Cihaz sağlığını izler ve uyarı üretir."""

    def __init__(self, adb: ADBManager, db: Database = None, notifier=None):
        self.adb = adb
        self.db = db
        self.notifier = notifier  # Telegram notifier (opsiyonel)
        self.alerts: dict[str, dict] = {}  # serial -> alert state
        self._running = False
        self._thread: threading.Thread = None
        self._lock = threading.Lock()
        self.temp_limit = cfg.HEALTH_TEMP_LIMIT_C
        self.battery_low = cfg.HEALTH_BATTERY_LOW
        self._load_settings()

    def _load_settings(self):
        if self.db:
            stored = self.db.get_setting("health", None)
            if isinstance(stored, dict):
                self.temp_limit = stored.get("temp_limit", self.temp_limit)
                self.battery_low = stored.get("battery_low", self.battery_low)

    def save_settings(self, temp_limit: float, battery_low: int) -> dict:
        self.temp_limit = float(temp_limit)
        self.battery_low = int(battery_low)
        if self.db:
            self.db.set_setting("health", {
                "temp_limit": self.temp_limit, "battery_low": self.battery_low
            })
        return {"success": True, "temp_limit": self.temp_limit, "battery_low": self.battery_low}

    def get_settings(self) -> dict:
        return {"temp_limit": self.temp_limit, "battery_low": self.battery_low}

    # ─── İzleme Döngüsü ───────────────────────────────────────

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("Cihaz sağlık monitörü başlatıldı")

    def stop(self):
        self._running = False

    def _loop(self):
        while self._running:
            try:
                alerts = self.check_all()
                for a in alerts:
                    self.log_alert(a)
            except Exception as e:
                logger.error(f"Sağlık kontrolü hatası: {e}")
            time.sleep(cfg.HEALTH_CHECK_INTERVAL)

    def check_all(self) -> list[dict]:
        """Tüm cihazları kontrol et, yeni uyarıları döndür."""
        from phones.phone_manager import PhoneManager
        pm = PhoneManager(self.adb)
        phones = pm.get_online_phones()
        new_alerts = []

        for p in phones:
            serial = p["serial"]
            temp = self._parse_temp(p.get("battery_temp"))
            battery = p.get("battery_level")

            alert = self._check_device(serial, temp, battery)
            if alert:
                new_alerts.append(alert)
                if self.notifier:
                    try:
                        self.notifier.send_message(f"⚠️ {alert['message']}")
                    except Exception as e:
                        logger.error(f"Bildirim hatası: {e}")

        return new_alerts

    @staticmethod
    def _parse_temp(temp_str) -> float | None:
        if not temp_str:
            return None
        try:
            return float(str(temp_str).replace("°C", "").strip())
        except (ValueError, TypeError):
            return None

    def _check_device(self, serial: str, temp: float, battery: int) -> dict | None:
        prev = self.alerts.get(serial, {})
        messages = []

        if temp is not None and temp >= self.temp_limit and not prev.get("temp_alert"):
            messages.append(f"🌡 {serial} sıcaklık uyarısı: {temp}°C (limit {self.temp_limit}°C)")
            self.alerts.setdefault(serial, {})["temp_alert"] = True
        elif temp is not None and temp < self.temp_limit - 5:
            self.alerts.get(serial, {}).pop("temp_alert", None)

        if battery is not None and battery <= self.battery_low and not prev.get("batt_alert"):
            messages.append(f"🔋 {serial} düşük pil: %{battery} (limit %{self.battery_low})")
            self.alerts.setdefault(serial, {})["batt_alert"] = True
        elif battery is not None and battery > self.battery_low + 5:
            self.alerts.get(serial, {}).pop("batt_alert", None)

        if not messages:
            return None

        return {
            "serial": serial,
            "temp": temp,
            "battery": battery,
            "message": " | ".join(messages),
            "timestamp": datetime.now().isoformat(),
        }

    def get_alerts(self, limit: int = 50) -> list[dict]:
        """Son uyarıları getir."""
        if not self.db:
            return []
        rows = self.db.conn.execute(
            "SELECT * FROM task_log WHERE action='health_alert' "
            "ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            try:
                import json
                d["details"] = json.loads(d["details"] or "{}")
            except Exception:
                d["details"] = {}
            result.append(d)
        return result

    def log_alert(self, alert: dict):
        if self.db:
            self.db.log_task("health_alert", alert["serial"], "warning",
                             {"message": alert["message"], "temp": alert["temp"],
                              "battery": alert["battery"]})
