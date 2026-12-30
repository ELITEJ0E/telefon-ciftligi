"""Runs actions on many phones at once, and automations on a schedule."""
import logging
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import config.settings as cfg
from adb.adb_manager import ADBManager, AdbError
from automation import channels
from automation.steps import Step, perform
from database.store import Store
from phones.phone_manager import PhoneManager

logger = logging.getLogger(__name__)

LABELS = {
    "open_app": "Open app", "close_app": "Close app", "open_url": "Open web page", "tap": "Tap",
    "swipe": "Swipe", "type": "Type text", "key": "Press button", "wait": "Wait", "screenshot": "Screenshot",
    "install": "Install app", "uninstall": "Uninstall app", "wake": "Wake up", "reboot": "Restart phone",
    "open_channel": "Open channel",
}
LOGGED = {"open_app", "close_app", "open_url", "screenshot", "install", "uninstall", "reboot"}
LATE_LIMIT = timedelta(minutes=5)   # a run missed by more than this is skipped, not run late


def next_run(schedule: dict, now: datetime | None = None) -> str | None:
    now = now or datetime.now()
    if schedule["type"] == "interval":
        when = now + timedelta(minutes=schedule["minutes"])
    elif schedule["type"] == "daily":
        hour, minute = map(int, schedule["time"].split(":"))
        when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if when <= now:
            when += timedelta(days=1)
    else:
        return None
    return when.isoformat(timespec="seconds")


class Runner:
    def __init__(self, adb: ADBManager, phones: PhoneManager, store: Store):
        self.adb, self.phones, self.store = adb, phones, store
        self._runs: dict[str, dict] = {}            # automation ID -> progress
        self._runs_lock = threading.Lock()
        self._phone_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self._stop = threading.Event()

    # ─── Direct actions ───────────────────────────────────────

    def act(self, phone_ids: list[str], step: Step) -> list[dict]:
        """Do one thing on each phone, in parallel, and report on each."""
        def one(phone_id: str) -> dict:
            name = phone_id
            try:
                phone = self.phones.ready(phone_id)
                name = phone["name"]
                result = {"ok": True, "message": perform(self.adb, phone, step)}
            except AdbError as e:
                result = {"ok": False, "message": str(e)}
            if step.type in LOGGED or not result["ok"]:
                self.store.log(name, LABELS[step.type], result["ok"], result["message"] or step.package or step.apk)
            return {"id": phone_id, "name": name, **result}

        with ThreadPoolExecutor(cfg.MAX_PARALLEL_PHONES) as pool:
            return list(pool.map(one, dict.fromkeys(phone_ids)))

    # ─── Automations ──────────────────────────────────────────

    def run(self, automation: dict) -> int:
        """Start an automation in the background. Returns how many phones it runs on."""
        ready = {p["id"] for p in self.phones.all() if p["status"] == "ready"}
        targets = automation["phones"] or sorted(ready)
        visits = channels.check(automation["channels"], [s["type"] for s in automation["steps"]], automation["phones"])
        if not ready.intersection(targets):
            raise AdbError("None of the phones for this automation are connected.")
        with self._runs_lock:
            if automation["id"] in self._runs:
                raise AdbError("This automation is already running.")
            run = {"cancel": threading.Event(), "total": len(targets), "finished": 0, "failed": 0,
                   "channel": 0, "channels": len(visits)}
            self._runs[automation["id"]] = run
        self.store.mark_run(automation["id"])

        steps = [Step(**s) for s in automation["steps"]]

        def work():
            try:
                with ThreadPoolExecutor(cfg.MAX_PARALLEL_PHONES) as pool:
                    list(pool.map(lambda pid: self._run_on(pid, automation["name"], steps, visits, run), targets))
            finally:
                with self._runs_lock:
                    self._runs.pop(automation["id"], None)
        threading.Thread(target=work, daemon=True, name="automation").start()
        return len(targets)

    def _run_on(self, phone_id: str, title: str, steps: list[Step], visits: list[str], run: dict) -> None:
        cancel, name, ok, message = run["cancel"], phone_id, False, ""
        try:
            name = self.phones.get(phone_id)["name"]
            with self._phone_locks[phone_id]:       # two automations never fight over one phone
                if not cancel.is_set():
                    self.adb.wake(self.phones.ready(phone_id)["serial"])
                if visits:
                    failed = self._visit(phone_id, name, title, steps, visits, run)
                else:
                    failed = 0
                    self._do_steps(phone_id, steps, cancel)
            ok = not cancel.is_set() and not failed
            if cancel.is_set():
                message = "Stopped"
            elif visits:
                message = f"{len(visits) - failed} of {len(visits)} channels visited"
            else:
                message = f"{len(steps)} steps done"
        except AdbError as e:
            message = str(e)
        except Exception:
            logger.exception("Automation failed")
            message = "Something unexpected went wrong. Details are in the PhoneFarm window."
        self.store.log(name, title, ok, message)
        with self._runs_lock:
            run["finished"] += 1
            run["failed"] += not ok

    def _do_steps(self, phone_id: str, steps: list[Step], cancel: threading.Event,
                  channel_apps: list[str] | None = None) -> None:
        expected = None         # on channel visits, the app that should be on screen
        for number, step in enumerate(steps, 1):
            if cancel.is_set():
                return
            try:
                phone = self.phones.ready(phone_id)
                if expected and step.type in ("swipe", "screenshot"):
                    # Never scroll or photograph something else because a person picked up the phone.
                    front = self.adb.front_app(phone["serial"])
                    if front and front not in expected:
                        raise AdbError("Another app was on screen. Leave the phone alone while this runs.")
                perform(self.adb, phone, step, cancel)
                if channel_apps:
                    expected = {"open_channel": channel_apps, "open_app": [step.package],
                                "close_app": None, "key": None}.get(step.type, expected)
            except AdbError as e:
                raise AdbError(f"Step {number} ({LABELS[step.type]}): {e}") from None

    def _visit(self, phone_id: str, name: str, title: str, steps: list[Step], visits: list[str], run: dict) -> int:
        """Do the steps once per channel. One bad channel does not stop the rest. Returns how many failed."""
        failed = 0
        for number, url in enumerate(visits, 1):
            if run["cancel"].is_set():
                break
            with self._runs_lock:
                run["channel"] = number
            for_channel = [s.model_copy(update={"url": url}) if s.type == "open_channel" else s for s in steps]
            try:
                self._do_steps(phone_id, for_channel, run["cancel"], channels.app_for(url)[1])
                if not run["cancel"].is_set():
                    self.store.log(name, title, True, channels.label(url))
            except AdbError as e:
                failed += 1
                self.store.log(name, title, False, f"{channels.label(url)}: {e}")
        return failed

    def cancel(self, automation_id: str) -> None:
        with self._runs_lock:
            if automation_id in self._runs:
                self._runs[automation_id]["cancel"].set()

    def running(self) -> dict[str, dict]:
        with self._runs_lock:
            return {k: {"total": r["total"], "finished": r["finished"], "failed": r["failed"],
                        "channel": r["channel"], "channels": r["channels"],
                        "stopping": r["cancel"].is_set()} for k, r in self._runs.items()}

    # ─── Schedule ─────────────────────────────────────────────

    def tick(self) -> None:
        now = datetime.now()
        for a in self.store.automations():
            if not a["enabled"] or not a["next_run"]:
                continue
            due = datetime.fromisoformat(a["next_run"])
            if due > now:
                continue
            self.store.set_next_run(a["id"], next_run(a["schedule"], now))
            if now - due > LATE_LIMIT:
                self.store.log("All phones", a["name"], False, "Skipped: PhoneFarm was not running at the scheduled time.")
                continue
            try:
                self.run(a)
            except AdbError as e:
                self.store.log("All phones", a["name"], False, f"Scheduled run skipped: {e}")

    def start(self) -> None:
        def loop():
            while not self._stop.wait(5):
                try:
                    self.tick()
                except Exception:
                    logger.exception("Scheduler failed")
        threading.Thread(target=loop, daemon=True, name="scheduler").start()

    def stop(self) -> None:
        self._stop.set()
        with self._runs_lock:
            for r in self._runs.values():
                r["cancel"].set()
