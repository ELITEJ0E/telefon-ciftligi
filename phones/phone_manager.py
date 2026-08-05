"""
Phone Manager — bağlı cihazların kaydını ve durum takibini yönetir.
Ders 7-8: Cihaz kaydı, durum bilgisi, çoklu cihaz yönetimi.
"""
import threading
import time
import logging
from datetime import datetime
from typing import Callable
from adb.adb_manager import ADBManager

logger = logging.getLogger(__name__)


class PhoneManager:
    """Cihaz havuzunu yönetir — ekle, sil, durum güncelle, canlı izle."""

    def __init__(self, adb: ADBManager = None):
        self.adb = adb or ADBManager()
        self._phones: dict[str, dict] = {}  # serial -> full info
        self._lock = threading.Lock()
        self._callbacks: list[Callable] = []  # durum değişikliği callback'leri
        self._monitoring = False
        self._monitor_thread = None

    # ─── Cihaz Keşfi ──────────────────────────────────────────────

    def scan(self) -> list[dict]:
        """ADB ile tüm cihazları tara, bilgilerini al."""
        adb_devices = self.adb.list_devices()
        result = []
        with self._lock:
            for adb_dev in adb_devices:
                if adb_dev["state"] != "device":
                    continue
                serial = adb_dev["serial"]
                # Detaylı bilgiyi al (biraz yavaş — sadece yeni cihazlarda)
                if serial not in self._phones or not self._phones[serial].get("detailed"):
                    info = self.adb.get_device_info(serial)
                    info["first_seen"] = self._phones.get(serial, {}).get(
                        "first_seen", datetime.now().isoformat())
                    info["last_seen"] = datetime.now().isoformat()
                    info["detailed"] = True
                    self._phones[serial] = info
                else:
                    # Sadece hızlı güncelleme
                    self._phones[serial]["online"] = True
                    self._phones[serial]["last_seen"] = datetime.now().isoformat()
                    # Pil seviyesini güncelle
                    bat = self.adb.shell("dumpsys battery", serial)["output"]
                    for line in bat.split("\n"):
                        if "level:" in line:
                            self._phones[serial]["battery_level"] = int(
                                line.split(":")[1].strip())
                            break
                result.append(self._phones[serial])

        # Offline olanları işaretle
        online_serials = {d["serial"] for d in adb_devices if d["state"] == "device"}
        with self._lock:
            for serial in list(self._phones):
                if serial not in online_serials:
                    self._phones[serial]["online"] = False

        return result

    def refresh_all(self) -> list[dict]:
        """Tüm cihazları detaylı tarat."""
        with self._lock:
            self._phones.clear()
        return self.scan()

    # ─── Kayıt Yönetimi ───────────────────────────────────────────

    def add_phone(self, serial: str) -> dict:
        """Manuel olarak cihaz ekle (TCP/IP bağlantısı sonrası)."""
        info = self.adb.get_device_info(serial)
        info["first_seen"] = datetime.now().isoformat()
        info["last_seen"] = datetime.now().isoformat()
        info["detailed"] = True
        with self._lock:
            self._phones[serial] = info
        return info

    def remove_phone(self, serial: str):
        """Cihazı havuzdan çıkar."""
        with self._lock:
            self._phones.pop(serial, None)

    def get_phone(self, serial: str) -> dict:
        """Tek cihaz bilgisi."""
        with self._lock:
            return self._phones.get(serial, {})

    def get_all_phones(self) -> list[dict]:
        """Tüm cihaz listesi."""
        with self._lock:
            return list(self._phones.values())

    def get_online_phones(self) -> list[dict]:
        """Sadece online cihazlar."""
        return [p for p in self.get_all_phones() if p.get("online")]

    def get_online_serials(self) -> list[str]:
        """Online cihazların seri numaraları."""
        return [p["serial"] for p in self.get_online_phones()]

    # ─── Canlı İzleme (Ders 10) ────────────────────────────────────

    def on_change(self, callback: Callable):
        """Durum değişikliğinde çağrılacak callback ekle."""
        self._callbacks.append(callback)

    def _notify_change(self):
        """Tüm callback'leri çağır."""
        phones = self.get_all_phones()
        for cb in self._callbacks:
            try:
                cb(phones)
            except Exception as e:
                logger.error(f"Callback hatası: {e}")

    def start_monitoring(self, interval: int = 3):
        """Arkaplanda cihazları sürekli izle."""
        if self._monitoring:
            return
        self._monitoring = True

        def _monitor_loop():
            while self._monitoring:
                try:
                    self.scan()
                    self._notify_change()
                except Exception as e:
                    logger.error(f"Monitor hatası: {e}")
                time.sleep(interval)

        self._monitor_thread = threading.Thread(target=_monitor_loop, daemon=True)
        self._monitor_thread.start()
        logger.info("Canlı izleme başlatıldı")

    def stop_monitoring(self):
        """Canlı izlemeyi durdur."""
        self._monitoring = False
        logger.info("Canlı izleme durduruldu")

    # ─── Özet Rapor ────────────────────────────────────────────────

    def summary(self) -> dict:
        """Hızlı durum özeti."""
        phones = self.get_all_phones()
        online = [p for p in phones if p.get("online")]
        offline = [p for p in phones if not p.get("online")]
        return {
            "total": len(phones),
            "online": len(online),
            "offline": len(offline),
            "devices": [{
                "serial": p["serial"],
                "model": p.get("model", "?"),
                "battery": p.get("battery_level", "?"),
                "android": p.get("android_version", "?"),
                "online": p.get("online", False),
                "screen": p.get("screen_size", "?"),
            } for p in phones]
        }
