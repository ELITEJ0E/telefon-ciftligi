"""
Instagram Otonom Modülü — profil ziyareti, gönderi izleme, beğeni.
ADB ile Instagram otomasyonu.
"""
import time
import logging
from adb.adb_manager import ADBManager

logger = logging.getLogger(__name__)

IG_PACKAGE = "com.instagram.android"


class InstagramBot:
    """Telefon başına Instagram botu."""

    def __init__(self, serial: str, adb: ADBManager):
        self.serial = serial
        self.adb = adb

    # ─── Temel ───────────────────────────────────────────────

    def open(self) -> dict:
        """Instagram'ı aç."""
        return self.adb.open_instagram(self.serial)

    def close(self) -> dict:
        """Instagram'ı kapat."""
        return self.adb.stop_app(IG_PACKAGE, self.serial)

    def open_profile(self, profile_url: str) -> dict:
        """Profil URL'sini aç (https://www.instagram.com/kullanici/)."""
        self.adb.open_url(profile_url, self.serial)
        time.sleep(4)
        return {"success": True, "url": profile_url}

    # ─── Etkileşim ───────────────────────────────────────────

    def like(self) -> dict:
        """Gönderiyi beğen (like butonu ~ sağ alt)."""
        self.adb.tap(920, 1480, self.serial)
        time.sleep(1)
        return {"success": True}

    def scroll(self, count: int = 2) -> dict:
        """Gönderiler arasında kaydır."""
        for _ in range(count):
            self.adb.swipe(540, 1800, 540, 600, 300, self.serial)
            time.sleep(2)
        return {"success": True, "count": count}

    # ─── Tam Akış ────────────────────────────────────────────

    def visit_and_like(self, profile_url: str, watch_seconds: int = 20,
                       like: bool = True) -> dict:
        """Profili ziyaret et, gönderileri izle, beğen."""
        steps = []
        self.open()
        time.sleep(3)
        self.open_profile(profile_url)
        steps.append("profile_opened")
        time.sleep(4)
        # İlk gönderiye tıkla
        self.adb.tap(540, 600, self.serial)
        time.sleep(3)
        if like:
            self.like()
            steps.append("liked_first")
        # İzle ve kaydır
        time.sleep(watch_seconds)
        self.scroll(2)
        steps.append(f"watched_{watch_seconds}s")
        return {"success": True, "steps": steps, "profile": profile_url}


class InstagramFarm:
    """Çoklu cihaz Instagram çiftliği."""

    def __init__(self, adb: ADBManager):
        self.adb = adb
        self.bots: dict[str, InstagramBot] = {}

    def get_bot(self, serial: str) -> InstagramBot:
        if serial not in self.bots:
            self.bots[serial] = InstagramBot(serial, self.adb)
        return self.bots[serial]

    def batch_visit(self, serials: list[str], profile_url: str,
                    watch_seconds: int = 20, like: bool = True,
                    anti_ban=None) -> dict[str, dict]:
        """Tüm cihazlarda profili ziyaret et ve beğen."""
        results = {}
        for s in serials:
            if anti_ban:
                anti_ban.wait()
            bot = self.get_bot(s)
            results[s] = bot.visit_and_like(profile_url, watch_seconds, like)
        return results
