"""Keeps an up-to-date list of connected phones."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import config.settings as cfg
from adb.adb_manager import ADBManager, AdbError
from database.store import Store

logger = logging.getLogger(__name__)

STATUS = {"device": "ready", "unauthorized": "needs_permission", "authorizing": "needs_permission"}


def is_wifi(serial: str) -> bool:
    return ":" in serial or "_adb-tls-connect" in serial


class PhoneManager:
    """Phones are keyed by hardware ID, so one keeps its name and automations
    when it moves between USB and Wi-Fi, and is never listed twice."""

    def __init__(self, adb: ADBManager, store: Store):
        self.adb = adb
        self.store = store
        self.error: str | None = None
        self._phones: dict[str, dict] = {}
        self._details: dict[str, tuple[float, dict]] = {}   # by adb serial
        self._lock = threading.Lock()
        self._scan_lock = threading.Lock()
        self._stop = threading.Event()

    def scan(self) -> None:
        with self._scan_lock:
            try:
                devices = self.adb.list_devices()
                self.error = None
            except AdbError as e:
                self.error = str(e)
                devices = []

            with ThreadPoolExecutor(cfg.MAX_PARALLEL_PHONES) as pool:
                found = list(pool.map(self._describe, devices))

            serials = {d["serial"] for d in devices}
            self._details = {s: d for s, d in self._details.items() if s in serials}

            current: dict[str, dict] = {}
            # Ready before not ready, USB before Wi-Fi: the first connection wins.
            for phone in sorted(found, key=lambda p: (p["status"] != "ready", p["wifi"])):
                kept = current.setdefault(phone["id"], phone)
                kept["serials"].append(phone["serial"])

            with self._lock:
                for pid, old in self._phones.items():
                    # Only remember phones that worked, not ones that were awaiting permission.
                    if pid not in current and old.get("model_known"):
                        current[pid] = {**old, "status": "disconnected", "serials": []}
                self._phones = current

    def _describe(self, device: dict) -> dict:
        serial = device["serial"]
        phone = {"id": serial, "serial": serial, "serials": [], "wifi": is_wifi(serial),
                 "status": STATUS.get(device["state"], "offline"),
                 "model": device["model"] or "Android phone", "model_known": False}
        if phone["status"] != "ready":
            return phone
        read_at, details = self._details.get(serial, (0.0, {}))
        if time.monotonic() - read_at > cfg.DETAILS_INTERVAL or not details:
            try:
                details = self.adb.details(serial)
                self._details[serial] = (time.monotonic(), details)
            except AdbError as e:
                logger.warning("Could not read details from a phone: %s", e)
        if details:
            phone.update(details, model_known=True)
            # Emulators all report the same hardware ID.
            if details["hardware_id"] and not serial.startswith("emulator-"):
                phone["id"] = details["hardware_id"]
        return phone

    def all(self) -> list[dict]:
        names = self.store.names()
        with self._lock:
            phones = [dict(p) for p in self._phones.values()]
        for p in phones:
            p["name"] = names.get(p["id"]) or p["model"]
        return sorted(phones, key=lambda p: (p["status"] == "disconnected", p["name"].lower(), p["id"]))

    def get(self, phone_id: str) -> dict:
        for p in self.all():
            if p["id"] == phone_id:
                return p
        raise AdbError("That phone is not in the list any more.")

    def ready(self, phone_id: str) -> dict:
        phone = self.get(phone_id)
        if phone["status"] != "ready":
            raise AdbError("The phone is not connected.")
        return phone

    def forget(self, phone_id: str) -> None:
        with self._lock:
            self._phones.pop(phone_id, None)

    def start(self) -> None:
        def loop():
            while not self._stop.is_set():
                try:
                    self.scan()
                except Exception:
                    logger.exception("Phone scan failed")
                self._stop.wait(cfg.POLL_INTERVAL)
        threading.Thread(target=loop, daemon=True, name="phone-scan").start()

    def stop(self) -> None:
        self._stop.set()
