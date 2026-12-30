"""The channels an automation visits: reading what the user typed, and which app opens each one.

Visits only look: open the channel, scroll, take screenshots. They run on one phone and cannot tap or
type, so they cannot be used to add views, likes, follows or comments from many phones.
"""
import re
from urllib.parse import urlsplit

from adb.adb_manager import AdbError

MAX_CHANNELS = 50
LOOK_ONLY = {"open_channel", "open_app", "close_app", "swipe", "key", "wait", "screenshot", "wake"}

# Name, web addresses, what a channel's path looks like, and the app's IDs (they differ by region).
# Links are sent to the app by ID. Otherwise Android stops to ask which app to use.
APPS = [
    ("TikTok", {"tiktok.com"}, r"/@[\w.\-]+", ["com.ss.android.ugc.trill", "com.zhiliaoapp.musically"]),
    ("TikTok", {"vt.tiktok.com", "vm.tiktok.com"}, r"/\w+", ["com.ss.android.ugc.trill", "com.zhiliaoapp.musically"]),
    ("Douyin", {"v.douyin.com"}, r"/[\w\-]+", ["com.ss.android.ugc.aweme"]),
    ("YouTube", {"youtube.com"}, r"/(@[\w.\-]+|(channel|c|user)/[\w.\-]+)", ["com.google.android.youtube"]),
    ("Instagram", {"instagram.com"}, r"/(?!(?:p|reel|reels|stories|explore)(?:/|$))[\w.]+", ["com.instagram.android"]),
]


def _find(url: str) -> tuple[str, str, list[str]] | None:
    """Return (app name, tidy link, app IDs), or None if this is not a channel link."""
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    for name, hosts, path, packages in APPS:
        match = re.match(path + r"(?=/|$)", parts.path)
        if host in hosts and match:
            # A video link such as /@name/video/123 becomes the channel it belongs to.
            www = "www." if host.count(".") == 1 else ""
            end = "" if www else "/"        # share links end in a slash
            return name, f"https://{www}{host}{match[0]}{end}", packages
    return None


def tidy(text: str) -> str:
    """Turn '@name' or a pasted link into the channel's link."""
    typed = text = text.strip()
    if re.fullmatch(r"@[\w.\-]+", text):
        text = "https://www.tiktok.com/" + text
    elif not re.match(r"https?://", text):
        text = "https://" + text
    try:
        found = _find(text)
    except ValueError:
        found = None
    if found:
        return found[1]
    if "douyin.com" in text:
        raise AdbError("For Douyin, use the link from Share > Copy link in the app. It starts with https://v.douyin.com/")
    raise AdbError(f"\"{typed[:80]}\" is not a channel link. Use @name for TikTok, or paste a TikTok, Douyin, "
                   "YouTube or Instagram channel link.")


def label(url: str) -> str:
    """A short name for the activity list, such as 'TikTok @name'."""
    found = _find(url)
    return f"{found[0]} {url.rstrip('/').rsplit('/', 1)[-1]}" if found else url


def app_for(url: str) -> tuple[str, list[str]]:
    found = _find(url)
    if not found:
        raise AdbError("This step needs a channel. Add one to the Channels list.")
    return found[0], found[2]


def check(channels: list[str], step_types: list[str], phones: list[str]) -> list[str]:
    """Return the tidy channel list, or raise AdbError saying what to fix."""
    channels = list(dict.fromkeys(tidy(c) for c in channels if c.strip()))
    if not channels:
        if "open_channel" in step_types:
            raise AdbError("Add at least one channel, or remove the Open channel step.")
        return []
    if len(channels) > MAX_CHANNELS:
        raise AdbError(f"Use at most {MAX_CHANNELS} channels in one automation.")
    if "open_channel" not in step_types:
        raise AdbError("Add an Open channel step, so the phone knows when to open each channel.")
    if not LOOK_ONLY.issuperset(step_types):
        raise AdbError("Channel visits can open, scroll, wait and take screenshots, but not tap, type or open web pages. "
                       "Remove those steps.")
    if len(phones) != 1:
        raise AdbError("Channel visits run on one phone. Choose Only these phones, then tick one.")
    return channels
