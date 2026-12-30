"""
WhatsApp Otonom Modülü — toplu mesaj gönderimi.
ADB ile WhatsApp otomasyonu: uygulamayı aç, kişi ara, mesaj gönder.
"""
import time
import logging
from adb.adb_manager import ADBManager

logger = logging.getLogger(__name__)

WA_PACKAGE = "com.whatsapp"


class WhatsAppBot:
    """Telefon başına WhatsApp botu."""

    def __init__(self, serial: str, adb: ADBManager):
        self.serial = serial
        self.adb = adb

    def open(self) -> dict:
        return self.adb.open_whatsapp(self.serial)

    def close(self) -> dict:
        return self.adb.stop_app(WA_PACKAGE, self.serial)

    def send_message(self, phone_number: str, message: str) -> dict:
        """Numaraya mesaj gönder (wa.me deep link ile)."""
        steps = []
        # wa.me linki ile sohbeti doğrudan aç
        url = f"https://wa.me/{phone_number}?text={message.replace(' ', '%20')}"
        self.adb.open_url(url, self.serial)
        time.sleep(5)
        steps.append("chat_opened")

        # WhatsApp'a yönlendirme — "use WhatsApp" butonu
        self.adb.tap(540, 900, self.serial)
        time.sleep(4)
        steps.append("redirected")

        # Mesaj kutusu — mesaj zaten hazır, sadece gönder butonuna bas
        self.adb.press_key(66, self.serial)  # Enter / send
        time.sleep(1)
        steps.append("sent")

        return {"success": True, "steps": steps, "phone": phone_number}

    def send_to_contact(self, contact_name: str, message: str) -> dict:
        """Kayıtlı kişiye mesaj gönder (arama ile)."""
        steps = []
        self.open()
        time.sleep(3)
        # Yeni sohbet butonu (sağ alt)
        self.adb.tap(940, 1800, self.serial)
        time.sleep(1)
        # Arama kutusu
        self.adb.type_text(contact_name, self.serial)
        time.sleep(2)
        # İlk sonuç
        self.adb.tap(540, 400, self.serial)
        time.sleep(2)
        steps.append("contact_opened")
        # Mesaj yaz
        self.adb.tap(540, 1800, self.serial)
        time.sleep(0.5)
        self.adb.type_text(message, self.serial)
        time.sleep(0.5)
        self.adb.tap(940, 1800, self.serial)  # Gönder
        time.sleep(1)
        steps.append("sent")
        return {"success": True, "steps": steps, "contact": contact_name}


class WhatsAppFarm:
    """Çoklu cihaz WhatsApp çiftliği."""

    def __init__(self, adb: ADBManager):
        self.adb = adb
        self.bots: dict[str, WhatsAppBot] = {}

    def get_bot(self, serial: str) -> WhatsAppBot:
        if serial not in self.bots:
            self.bots[serial] = WhatsAppBot(serial, self.adb)
        return self.bots[serial]

    def batch_send(self, serials: list[str], phone_number: str,
                   message: str, anti_ban=None) -> dict[str, dict]:
        """Tüm cihazlarda aynı numaraya mesaj gönder."""
        results = {}
        for s in serials:
            if anti_ban:
                anti_ban.wait()
            bot = self.get_bot(s)
            results[s] = bot.send_message(phone_number, message)
        return results
