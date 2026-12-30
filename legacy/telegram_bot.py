"""
Telegram Bot — uzaktan komut yönetimi + sonuç/uyarı bildirimleri.
requests ile Telegram Bot API'ye bağlanır; uzun polling ile komut dinler.
"""
import threading
import time
import logging
from typing import Callable
import requests
import config.settings as cfg

logger = logging.getLogger(__name__)

API_BASE = "https://api.telegram.org/bot"


class TelegramNotifier:
    """Telegram bot üzerinden mesaj gönderimi."""

    def __init__(self, token: str = None, chat_id: str = None):
        self.token = token or cfg.TELEGRAM_BOT_TOKEN
        self.chat_id = chat_id or cfg.TELEGRAM_CHAT_ID
        self.enabled = bool(self.token and self.chat_id)

    def configure(self, token: str, chat_id: str) -> dict:
        self.token = token
        self.chat_id = chat_id
        self.enabled = bool(self.token and self.chat_id)
        return {"success": True, "enabled": self.enabled}

    def get_config(self) -> dict:
        return {"token": self.token, "chat_id": self.chat_id, "enabled": self.enabled}

    def send_message(self, text: str) -> bool:
        if not self.enabled:
            return False
        try:
            resp = requests.post(
                f"{API_BASE}{self.token}/sendMessage",
                json={"chat_id": self.chat_id, "text": text[:4000]},
                timeout=10
            )
            return resp.status_code == 200
        except Exception as e:
            logger.error(f"Telegram mesajı gönderilemedi: {e}")
            return False

    def test(self) -> dict:
        ok = self.send_message("✅ PhoneFarm bağlantı testi başarılı!")
        return {"success": ok, "enabled": self.enabled,
                "message": "Bağlantı testi gönderildi" if ok else "Gönderilemedi"}


class TelegramBot(TelegramNotifier):
    """Telegram komutları ile uzaktan yönetim."""

    def __init__(self, token: str = None, chat_id: str = None):
        super().__init__(token, chat_id)
        self._running = False
        self._thread: threading.Thread = None
        self._last_update_id = 0
        self.handlers: dict[str, Callable] = {}
        self._command_handlers: dict[str, Callable] = {}

    def on_command(self, command: str, handler: Callable):
        """Komut işleyici kaydet (handler: (args:list[str]) -> str)."""
        self._command_handlers[command.lower()] = handler

    def start(self):
        if not self.enabled or self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()
        logger.info("Telegram bot dinleme başlatıldı")

    def stop(self):
        self._running = False

    def _poll_loop(self):
        while self._running:
            try:
                self._poll_once()
            except Exception as e:
                logger.error(f"Telegram polling hatası: {e}")
            time.sleep(cfg.TELEGRAM_POLL_INTERVAL)

    def _poll_once(self):
        resp = requests.get(
            f"{API_BASE}{self.token}/getUpdates",
            params={"offset": self._last_update_id + 1, "timeout": 5},
            timeout=10
        )
        if resp.status_code != 200:
            return
        for update in resp.json().get("result", []):
            self._last_update_id = update["update_id"]
            msg = update.get("message") or update.get("callback_query", {}).get("message")
            text = update.get("message", {}).get("text", "")
            if not text or not text.startswith("/"):
                continue
            parts = text.split()
            cmd = parts[0].split("@")[0].lower()
            args = parts[1:]
            handler = self._command_handlers.get(cmd)
            if handler:
                try:
                    reply = handler(args)
                    self.send_message(reply)
                except Exception as e:
                    self.send_message(f"❌ Komut hatası: {e}")

    def send_notification(self, text: str):
        """Arkaplan görev/uyarı bildirimi."""
        return self.send_message(text)
