"""
Play Store Test Modülü — davet kabul, mağazadan indirme, crash tespiti.
UIAutomator2 + ADB ile Play Store otomasyonu.
"""
import time
import re
import logging
from typing import Optional
from adb.adb_manager import ADBManager

logger = logging.getLogger(__name__)

PLAY_STORE = "com.android.vending"


class PlayStoreBot:
    """Telefon başına Play Store otomasyonu."""

    def __init__(self, serial: str, adb: ADBManager):
        self.serial = serial
        self.adb = adb
        self._u2_device = None  # lazy load

    @property
    def d(self):
        """Lazy UIAutomator2 cihazı."""
        if self._u2_device is None:
            try:
                import uiautomator2 as u2
                self._u2_device = u2.connect(self.serial)
            except Exception:
                self._u2_device = None
        return self._u2_device

    # ─── Play Store Temel ─────────────────────────────────────

    def open_store(self) -> dict:
        """Play Store'u aç."""
        return self.adb.start_app(PLAY_STORE, serial=self.serial)

    def close_store(self) -> dict:
        """Play Store'u kapat."""
        return self.adb.stop_app(PLAY_STORE, self.serial)

    def search_app(self, query: str) -> dict:
        """Play Store'da uygulama ara."""
        self.open_store()
        time.sleep(2)

        # Arama butonu (sağ alt, genelde büyüteç)
        self.adb.tap(980, 180, self.serial)
        time.sleep(1)

        # Arama kutusu
        self.adb.tap(540, 300, self.serial)
        time.sleep(0.5)

        # Yaz
        self.adb.type_text(query, self.serial)
        time.sleep(0.5)
        self.adb.press_key(66, self.serial)  # Enter
        time.sleep(2)

        return {"success": True, "query": query}

    def accept_test_invite(self, invite_url: str) -> dict:
        """
        Play Store internal test davetini kabul et.
        Geliştiricinin verdiği linki açar (ör: https://play.google.com/apps/test/...)
        """
        # Tarayıcıda aç
        self.adb.open_url(invite_url, self.serial)
        time.sleep(4)

        # "KATIL" / "ACCEPT INVITATION" butonu
        # Genelde ekranda bir "Accept invitation" veya "Download it on Google Play" butonu olur
        self.adb.tap(540, 900, self.serial)
        time.sleep(2)

        # Play Store'a yönlendirir
        # "Install" butonu görünür olmalı
        self.adb.tap(540, 1200, self.serial)
        time.sleep(3)

        return {"success": True, "invite_url": invite_url}

    def install_from_store(self, package_or_url: str) -> dict:
        """
        Play Store'dan uygulama indir.
        package_or_url: paket adı (market://details?id=...) veya URL
        """
        if package_or_url.startswith("http"):
            self.adb.open_url(package_or_url, self.serial)
        elif package_or_url.startswith("market://"):
            self.adb.shell(f"am start -a android.intent.action.VIEW -d '{package_or_url}'", self.serial)
        else:
            self.adb.shell(
                f"am start -a android.intent.action.VIEW -d 'market://details?id={package_or_url}'",
                self.serial
            )
        time.sleep(3)

        # "Install" butonu
        self.adb.tap(540, 700, self.serial)
        time.sleep(5)  # indirme süresi

        # "Open" butonu varsa
        self.adb.tap(540, 700, self.serial)
        time.sleep(2)

        return {"success": True, "package_or_url": package_or_url}

    def install_test_app(self, invite_url: str) -> dict:
        """
        Tam test akışı: davet linki → kabul → mağazadan kur → aç.
        """
        steps = []

        # 1. Davet kabul
        r = self.accept_test_invite(invite_url)
        steps.append("invite_accepted")
        time.sleep(2)

        # 2. Mağazada sayfayı aç ve kur
        r2 = self.install_from_store(invite_url)
        steps.append("installed")
        time.sleep(2)

        return {"success": True, "steps": steps}

    # ─── App Test ─────────────────────────────────────────────

    def launch_app(self, package: str, activity: str = None) -> dict:
        """Test edilen uygulamayı başlat."""
        return self.adb.start_app(package, activity, self.serial)

    def check_crash(self, package: str) -> dict:
        """
        Uygulamayı başlat, ardından crash kontrolü yap.
        """
        # Logcat buffer'ını temizle
        self.adb.shell("logcat -c", self.serial)
        time.sleep(1)

        # Uygulamayı başlat
        self.launch_app(package)
        time.sleep(5)

        # Crash log'larını al
        return self.get_crash_log(package)

    def get_crash_log(self, package: str, since_seconds: int = 60) -> dict:
        """
        Son N saniyedeki crash log'larını al.
        """
        # AndroidRuntime FATAL EXCEPTION'ları + package filter
        out = self.adb.shell(
            f'logcat -d -v threadtime -t "{(since_seconds + 5) * 1000}" AndroidRuntime:E *:F',
            self.serial, timeout=10
        )
        crashes = []
        if out.get("output"):
            # Sadece bu pakete ait olanları filtrele
            for line in out["output"].split("\n"):
                if package in line or "FATAL EXCEPTION" in line:
                    crashes.append(line)

        return {
            "has_crash": len(crashes) > 0,
            "crash_count": len(crashes),
            "crashes": crashes[-50:],  # son 50 satır
            "package": package
        }

    def get_full_log(self, package: str, duration: int = 10) -> str:
        """
        Uygulamayı başlat, N saniye log topla, log'u döndür.
        """
        # Log buffer'ı temizle
        self.adb.shell("logcat -c", self.serial)

        # Uygulamayı başlat
        self.launch_app(package)

        # Bekle
        time.sleep(duration)

        # Log'u al
        out = self.adb.shell("logcat -d", self.serial, timeout=10)
        return out.get("output", "")

    def take_screenshot(self, save_dir: str = None) -> dict:
        """Test anında ekran görüntüsü."""
        return self.adb.screenshot(self.serial, save_dir)

    def record_test(self, duration: int = 15) -> dict:
        """Test oturumunu kaydet."""
        return self.adb.start_recording(self.serial, duration)


class PlayStoreFarm:
    """Çoklu cihaz Play Store test çiftliği."""

    def __init__(self, adb: ADBManager):
        self.adb = adb
        self.bots: dict[str, PlayStoreBot] = {}

    def get_bot(self, serial: str) -> PlayStoreBot:
        if serial not in self.bots:
            self.bots[serial] = PlayStoreBot(serial, self.adb)
        return self.bots[serial]

    def batch_accept_invite(self, serials: list[str], invite_url: str) -> dict[str, dict]:
        """Tüm cihazlarda davet kabul et + kur."""
        import concurrent.futures

        def _accept_one(serial):
            return self.get_bot(serial).install_test_app(invite_url)

        results = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(serials)) as ex:
            futures = {ex.submit(_accept_one, s): s for s in serials}
            for f in concurrent.futures.as_completed(futures):
                s = futures[f]
                try:
                    results[s] = f.result()
                except Exception as e:
                    results[s] = {"success": False, "error": str(e)}
        return results

    def batch_check_crashes(self, serials: list[str], package: str) -> dict[str, dict]:
        """Tüm cihazlarda crash kontrolü."""
        return {s: self.get_bot(s).get_crash_log(package) for s in serials}

    def batch_start_test(self, serials: list[str], package: str) -> dict[str, dict]:
        """Tüm cihazlarda test başlat ve log toplamaya başla."""
        results = {}
        for s in serials:
            bot = self.get_bot(s)
            bot.launch_app(package)
            bot.check_crash(package)
            results[s] = {"status": "testing", "package": package}
        return results
