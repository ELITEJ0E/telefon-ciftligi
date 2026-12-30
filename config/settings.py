"""PhoneFarm settings. Every value can be overridden with an environment variable."""
import os
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("PHONEFARM_DATA", BASE_DIR))
WEB_DIR = BASE_DIR / "web"

SCREENSHOTS_DIR = DATA_DIR / "screenshots"
APK_DIR = DATA_DIR / "apk_storage"
DATABASE_PATH = DATA_DIR / "database" / "phonefarm.db"

# 127.0.0.1 means only this computer can open the dashboard. There is no login,
# so anyone who can reach it controls every connected phone.
HOST = os.environ.get("PHONEFARM_HOST", "127.0.0.1")
PORT = int(os.environ.get("PHONEFARM_PORT", "8765"))

ADB_TIMEOUT = 15          # seconds
POLL_INTERVAL = 3         # seconds between checks for connected phones
DETAILS_INTERVAL = 30     # seconds between battery/storage refreshes
MAX_PARALLEL_PHONES = 16


def find_adb() -> str | None:
    """Locate adb: ADB_PATH, then PATH, then Android Studio, then the pip copy."""
    override = os.environ.get("ADB_PATH")
    if override:
        return shutil.which(override)
    on_path = shutil.which("adb")
    if on_path:
        return on_path

    exe = "adb.exe" if os.name == "nt" else "adb"
    sdk_roots = [
        os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk",
        Path.home() / "Library" / "Android" / "sdk",
        Path.home() / "Android" / "Sdk",
    ]
    for root in filter(None, sdk_roots):
        candidate = Path(root) / "platform-tools" / exe
        if candidate.is_file():
            return str(candidate)

    try:
        import adbutils
        bundled = Path(adbutils.__file__).parent / "binaries" / exe
        if bundled.is_file():
            return str(bundled)
    except ImportError:
        pass
    return None


ADB_PATH = find_adb()


def ensure_folders() -> None:
    for folder in (SCREENSHOTS_DIR, APK_DIR, DATABASE_PATH.parent):
        folder.mkdir(parents=True, exist_ok=True)
