"""
YouTube Otonom Modülü — kanal yönetimi, video yükleme, otomatik etkileşim.
UI Automator2 + ADB ile tam otomatik YouTube kontrolü.
"""
import time
import logging
from typing import Optional
from adb.adb_manager import ADBManager

logger = logging.getLogger(__name__)

# YouTube paket ismi
YT_PACKAGE = "com.google.android.youtube"


class YouTubeBot:
    """Telefon başına bir YouTube bot instance'ı."""

    def __init__(self, serial: str, adb: ADBManager):
        self.serial = serial
        self.adb = adb

    # ─── Navigasyon ───────────────────────────────────────────

    def open(self) -> dict:
        """YouTube'u aç."""
        return self.adb.open_youtube(self.serial)

    def close(self) -> dict:
        """YouTube'u kapat."""
        return self.adb.stop_app(YT_PACKAGE, self.serial)

    def go_home(self) -> dict:
        """YouTube ana sayfaya dön."""
        self.adb.tap(540, 150, self.serial)  # YouTube logosu bölgesi
        time.sleep(1)
        return {"success": True}

    def search(self, query: str) -> dict:
        """YouTube'da arama yap."""
        # Arama butonu (sağ üst, ~980, 150)
        self.adb.tap(980, 150, self.serial)
        time.sleep(1)
        # Arama kutusuna yaz
        self.adb.type_text(query, self.serial)
        time.sleep(0.5)
        self.adb.press_key(66, self.serial)  # Enter
        time.sleep(2)
        return {"success": True, "query": query}

    def open_video(self, position: int = 1) -> dict:
        """Arama sonuçlarından pozisyona göre video aç (1=ilk)."""
        # İlk video yaklaşık (540, 500), her video ~300px aşağıda
        y = 450 + (position - 1) * 280
        self.adb.tap(540, y, self.serial)
        time.sleep(3)
        return {"success": True, "position": position}

    def open_channel(self, channel_name: str) -> dict:
        """Kanalı aç."""
        self.search(channel_name)
        time.sleep(2)
        # Filtreler kısmında "Kanallar" sekmesi
        self.adb.swipe(900, 400, 200, 400, 200, self.serial)
        time.sleep(1)
        # İlk kanal sonucu
        self.adb.tap(540, 500, self.serial)
        time.sleep(2)
        return {"success": True, "channel": channel_name}

    # ─── Video Kontrolü ───────────────────────────────────────

    def play(self) -> dict:
        """Oynat/Duraklat (ekran ortasına tıkla)."""
        self.adb.tap(540, 960, self.serial)
        return {"success": True}

    def seek_forward(self, seconds: int = 10) -> dict:
        """İleri sar (her 10sn = 1 sağ ok)."""
        for _ in range(seconds // 10):
            # Çift tık sağ taraf (ileri sar)
            self.adb.tap(900, 960, self.serial)
            time.sleep(0.1)
        return {"success": True, "seconds": seconds}

    def like(self) -> dict:
        """Beğen (like butonu ~sağ alt)."""
        self.adb.tap(850, 1600, self.serial)
        time.sleep(0.5)
        return {"success": True}

    def subscribe(self) -> dict:
        """Abone ol (video altındaki abone butonu)."""
        # Abone butonu video altında ~540, 1700
        self.adb.tap(540, 1750, self.serial)
        time.sleep(1)
        return {"success": True}

    def comment(self, text: str) -> dict:
        """Yorum yap."""
        # Yorumlar kısmına scroll
        self.adb.swipe(540, 1400, 540, 800, 300, self.serial)
        time.sleep(1)
        # Yorum kutusu
        self.adb.tap(300, 1800, self.serial)
        time.sleep(0.5)
        self.adb.type_text(text, self.serial)
        time.sleep(0.3)
        self.adb.press_key(66, self.serial)  # Gönder
        time.sleep(1)
        return {"success": True, "comment": text}

    def watch_full(self, duration_seconds: int = 60) -> dict:
        """Videoyu belirtilen süre boyunca izle (bekle)."""
        self.play()
        start = time.time()
        elapsed = 0
        while elapsed < duration_seconds:
            time.sleep(min(10, duration_seconds - elapsed))
            elapsed = time.time() - start
        return {"success": True, "watched": int(elapsed)}

    # ─── Kanal Ziyareti ──────────────────────────────────────

    def open_channel_url(self, channel_url: str) -> dict:
        """Kanal URL'sini doğrudan aç (https://youtube.com/@kanal)."""
        self.adb.open_url(channel_url, self.serial)
        time.sleep(4)
        return {"success": True, "url": channel_url}

    def watch_and_like(self, channel_url: str, watch_seconds: int = 30,
                       like_video: bool = True) -> dict:
        """Kanalı aç → ilk videoyu oynat → izle → beğen."""
        steps = []
        self.open_channel_url(channel_url)
        steps.append("channel_opened")
        time.sleep(3)
        # İlk videoya tıkla
        self.open_video(1)
        steps.append("video_opened")
        time.sleep(3)
        self.play()
        self.watch_full(watch_seconds)
        steps.append(f"watched_{watch_seconds}s")
        if like_video:
            self.like()
            steps.append("liked")
        return {"success": True, "steps": steps, "channel": channel_url}

    # ─── Toplu İşlemler ───────────────────────────────────────

    def auto_engage(self, search_query: str, watch_seconds: int = 45,
                    like_video: bool = True, leave_comment: str = None) -> dict:
        """
        Tam otomatik etkileşim: ara → video aç → izle → beğen → yorum yap.
        """
        steps = []
        self.open()
        time.sleep(2)

        if search_query:
            self.search(search_query)
            steps.append("search")
            time.sleep(2)
            self.open_video(1)
            steps.append("open")

        time.sleep(3)
        self.play()
        steps.append("play")

        # İzleme
        self.watch_full(watch_seconds)
        steps.append(f"watched_{watch_seconds}s")

        if like_video:
            self.like()
            steps.append("liked")

        if leave_comment:
            self.comment(leave_comment)
            steps.append("commented")

        return {"success": True, "steps": steps}


class YouTubeFarm:
    """Çoklu cihaz YouTube çiftliği yöneticisi."""

    def __init__(self, adb: ADBManager):
        self.adb = adb
        self.bots: dict[str, YouTubeBot] = {}

    def get_bot(self, serial: str) -> YouTubeBot:
        if serial not in self.bots:
            self.bots[serial] = YouTubeBot(serial, self.adb)
        return self.bots[serial]

    def batch_open(self, serials: list[str]) -> dict[str, dict]:
        """Tüm cihazlarda YouTube aç."""
        return {s: self.get_bot(s).open() for s in serials}

    def batch_search_watch(self, serials: list[str], query: str,
                           watch: int = 45) -> dict[str, dict]:
        """Tüm cihazlarda aynı videoyu ara + izle."""
        results = {}
        for s in serials:
            bot = self.get_bot(s)
            bot.open()
            time.sleep(2)
            bot.search(query)
            time.sleep(2)
            bot.open_video(1)
            time.sleep(3)
            bot.watch_full(watch)
            results[s] = {"success": True, "watched": watch}
        return results

    def batch_channel_watch(self, serials: list[str], channel_url: str,
                            watch: int = 30, like: bool = True,
                            anti_ban=None) -> dict[str, dict]:
        """Tüm cihazlarda aynı kanalı ziyaret et, izle, beğen."""
        results = {}
        for s in serials:
            if anti_ban:
                anti_ban.wait()
            bot = self.get_bot(s)
            results[s] = bot.watch_and_like(channel_url, watch, like)
        return results

    def batch_engage(self, serials: list[str], query: str,
                     watch: int = 60, like: bool = True,
                     comment: str = None) -> dict[str, dict]:
        """Tüm cihazlarda tam etkileşim döngüsü."""
        import concurrent.futures

        def _engage_one(serial):
            bot = self.get_bot(serial)
            return bot.auto_engage(query, watch, like, comment)

        results = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(serials)) as ex:
            futures = {ex.submit(_engage_one, s): s for s in serials}
            for f in concurrent.futures.as_completed(futures):
                s = futures[f]
                results[s] = f.result()
        return results
