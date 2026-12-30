"""The actions a phone can perform. Live control and automations share these."""
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

import config.settings as cfg
from adb.adb_manager import ADBManager, AdbError
from automation import channels

Fraction = Field(default=0.5, ge=0, le=1)


class Step(BaseModel):
    """Positions are fractions of the screen, so a step fits phones of any size."""
    type: Literal["open_app", "close_app", "open_url", "tap", "swipe", "type", "key", "wait",
                  "screenshot", "install", "uninstall", "wake", "reboot", "open_channel"]
    package: str = ""
    url: str = ""
    text: str = ""
    key: str = ""
    apk: str = ""
    seconds: float = Field(default=2, ge=0, le=3600)
    x: float = Fraction
    y: float = Fraction
    x2: float = Fraction
    y2: float = Fraction
    ms: int = Field(default=300, ge=50, le=5000)
    landscape: bool = False


def apk_path(name: str) -> Path:
    path = cfg.APK_DIR / Path(name).name
    if not name or path.name != name or not path.is_file():
        raise AdbError("That APK file is no longer in PhoneFarm. Add it again on the Apps page.")
    return path


def perform(adb: ADBManager, phone: dict, step: Step, cancel: threading.Event | None = None) -> str:
    """Run one step. Returns a short result, or raises AdbError."""
    serial = phone["serial"]

    def point(x: float, y: float) -> tuple[int, int]:
        w, h = phone.get("width"), phone.get("height")
        if not w or not h:
            raise AdbError("The phone's screen size is not known yet. Try again in a few seconds.")
        if step.landscape != (w > h):
            w, h = h, w
        return min(int(x * w), w - 1), min(int(y * h), h - 1)

    match step.type:
        case "open_app":
            adb.open_app(serial, step.package)
        case "close_app":
            adb.close_app(serial, step.package)
        case "open_url":
            adb.open_url(serial, step.url)
        case "open_channel":
            adb.open_in_app(serial, step.url, *channels.app_for(step.url))
        case "tap":
            adb.tap(serial, *point(step.x, step.y))
        case "swipe":
            adb.swipe(serial, *point(step.x, step.y), *point(step.x2, step.y2), step.ms)
        case "type":
            adb.type_text(serial, step.text)
        case "key":
            adb.key(serial, step.key)
        case "wait":
            (cancel or threading.Event()).wait(step.seconds)
        case "screenshot":
            safe_id = re.sub(r"[^\w\-]", "_", phone["id"])
            name = f"{datetime.now():%Y%m%d_%H%M%S_%f}_{safe_id}.png"
            (cfg.SCREENSHOTS_DIR / name).write_bytes(adb.screen_png(serial))
            return name
        case "install":
            adb.install(serial, apk_path(step.apk))
        case "uninstall":
            adb.uninstall(serial, step.package)
        case "wake":
            adb.wake(serial)
        case "reboot":
            adb.reboot(serial)
    return ""
