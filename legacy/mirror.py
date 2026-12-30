"""
Ayna Modu — tek tıkla tüm cihazlara aynı dokunuşu yansıtır.
Master cihazdaki her hareket slave'lere kopyalanır.
"""
import threading
import time
import logging
import concurrent.futures
from adb.adb_manager import ADBManager

logger = logging.getLogger(__name__)


class MirrorMode:
    """Tek fare → N telefon kontrolü."""

    def __init__(self, adb: ADBManager):
        self.adb = adb
        self.active = False
        self.master = None       # master cihaz serial
        self.slaves: list[str] = []  # slave cihaz serial'ları
        self._lock = threading.Lock()

    def start(self, master_serial: str, slave_serials: list[str] = None) -> dict:
        """Ayna modunu başlat — master'daki dokunuşlar slave'lere yansır."""
        with self._lock:
            if self.active:
                return {"success": False, "error": "Ayna modu zaten aktif"}

            online = self.adb.get_online_serials()
            if master_serial not in online:
                return {"success": False, "error": f"Master cihaz offline: {master_serial}"}

            if slave_serials is None:
                slave_serials = [s for s in online if s != master_serial]
            else:
                slave_serials = [s for s in slave_serials if s in online]

            if not slave_serials:
                return {"success": False, "error": "Slave cihaz bulunamadı"}

            self.master = master_serial
            self.slaves = slave_serials
            self.active = True

            return {
                "success": True,
                "master": master_serial,
                "slaves": slave_serials,
                "slave_count": len(slave_serials),
                "message": f"Ayna modu AKTİF: {master_serial} → {len(slave_serials)} cihaz"
            }

    def stop(self) -> dict:
        """Ayna modunu durdur."""
        with self._lock:
            was_active = self.active
            self.active = False
            self.master = None
            self.slaves = []
        return {
            "success": True,
            "was_active": was_active,
            "message": "Ayna modu durduruldu"
        }

    def status(self) -> dict:
        """Ayna modu durumu."""
        return {
            "active": self.active,
            "master": self.master,
            "slaves": self.slaves,
            "slave_count": len(self.slaves)
        }

    def _run_parallel(self, fn, action_name: str, **kwargs) -> dict:
        """Tüm slave'lere bir işlevi paralel çalıştır."""
        if not self.active:
            return {"error": "Ayna modu aktif değil"}

        results = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.slaves)) as ex:
            futures = {ex.submit(fn, s, **kwargs): s for s in self.slaves}
            for f in concurrent.futures.as_completed(futures):
                s = futures[f]
                try:
                    r = f.result()
                    results[s] = r.get("success", False)
                except Exception as e:
                    results[s] = str(e)
        return {"action": action_name, "results": results}

    def tap(self, x: int, y: int) -> dict:
        """Tüm slave'lere aynı koordinata tıkla."""
        return self._run_parallel(
            lambda s, **kw: self.adb.tap(kw["x"], kw["y"], s),
            "tap", x=x, y=y
        )

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int = 300) -> dict:
        """Tüm slave'lere aynı kaydırmayı yap."""
        return self._run_parallel(
            lambda s, **kw: self.adb.swipe(kw["x1"], kw["y1"], kw["x2"], kw["y2"], kw["duration"], s),
            "swipe", x1=x1, y1=y1, x2=x2, y2=y2, duration=duration
        )

    def type_text(self, text: str) -> dict:
        """Tüm slave'lere aynı metni yaz."""
        return self._run_parallel(
            lambda s, **kw: self.adb.type_text(kw["text"], s),
            "type", text=text
        )

    def key(self, keycode: int) -> dict:
        """Tüm slave'lere aynı tuşu gönder."""
        return self._run_parallel(
            lambda s, **kw: self.adb.press_key(kw["keycode"], s),
            "key", keycode=keycode
        )

    def home(self) -> dict:
        return self.key(3)

    def back(self) -> dict:
        return self.key(4)

    def recent(self) -> dict:
        return self.key(187)
