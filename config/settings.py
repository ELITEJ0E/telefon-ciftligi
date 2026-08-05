"""
PhoneFarm Configuration
"""
import os
from pathlib import Path

# Base paths
BASE_DIR = Path(__file__).resolve().parent.parent
ADB_PATH = os.environ.get("ADB_PATH", "adb")
SCRCPY_PATH = os.environ.get("SCRCPY_PATH", "scrcpy")

# Directory structure
SCREENSHOTS_DIR = BASE_DIR / "screenshots"
LOGS_DIR = BASE_DIR / "logs"
DATABASE_PATH = BASE_DIR / "database" / "phonefarm.db"
APK_DIR = BASE_DIR / "apk_storage"

# Server settings
HOST = "0.0.0.0"
PORT = 8765

# Ensure directories exist
for d in [SCREENSHOTS_DIR, LOGS_DIR, DATABASE_PATH.parent, APK_DIR]:
    d.mkdir(parents=True, exist_ok=True)

# ADB settings
ADB_TIMEOUT = 15  # seconds
DEVICE_POLL_INTERVAL = 3  # seconds for live monitoring

# Logging
LOG_LEVEL = "INFO"

# ─── Kazanç Hesaplayıcı (TL cinsinden varsayılan tarifeler) ──
EARNINGS_RATES = {
    "watch_per_min": 0.10,      # 1 dk izlenme başına TL
    "like": 0.05,               # beğeni başına TL
    "apk_install": 1.00,        # APK kurulumu başına TL
    "youtube_video": 0.30,      # YouTube video tamamlaması başına TL
}

# ─── Anti-Ban Gecikmesi (saniye) ─────────────────────────────
ANTIBAN_MIN_DELAY = 2
ANTIBAN_MAX_DELAY = 8

# ─── Cihaz Sağlık Uyarıları ──────────────────────────────────
HEALTH_TEMP_LIMIT_C = 45.0      # °C aşınca uyarı
HEALTH_BATTERY_LOW = 20         # % altına düşünce uyarı
HEALTH_BATTERY_OVERHEAT_TEMP = 40.0
HEALTH_CHECK_INTERVAL = 60      # saniye

# ─── Telegram Bot ────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
TELEGRAM_POLL_INTERVAL = 2      # saniye
