"""Run with: python -m unittest discover tests   (no phone needed)"""
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from adb.adb_manager import ADBManager, AdbError
from automation import channels
from automation.runner import Runner, next_run
from automation.steps import Step
from database.store import Store
from phones.phone_manager import PhoneManager

DETAILS = {"hardware_id": "", "model": "Pixel", "maker": "Google", "android": "15", "battery": 80,
           "charging": False, "temperature": 25.0, "width": 1000, "height": 2000, "free_gb": 9.0}


class FakeAdb(ADBManager):
    """Stands in for adb: `devices` maps serial -> (state, hardware ID)."""

    def __init__(self, devices):
        super().__init__("fake")
        self.devices, self.calls, self.answer = devices, [], ""

    def list_devices(self):
        return [{"serial": s, "state": state, "model": ""} for s, (state, _) in self.devices.items()]

    def details(self, serial):
        return {**DETAILS, "hardware_id": self.devices[serial][1]}

    def shell(self, command, serial, timeout=None):
        self.calls.append((serial, command))
        return ""

    def run(self, *args, serial=None, timeout=None):
        return self.answer


class CoreTest(unittest.TestCase):
    def setup_farm(self, devices):
        self.adb = FakeAdb(devices)
        self.store = Store(Path(tempfile.mkdtemp()) / "test.db")
        self.phones = PhoneManager(self.adb, self.store)
        self.phones.scan()
        self.runner = Runner(self.adb, self.phones, self.store)

    def automation(self, **changes):
        a = {"id": None, "name": "A", "steps": [{"type": "tap", "x": 0.5, "y": 0.5}], "phones": [],
             "schedule": {"type": "interval", "minutes": 5}, "enabled": True, "next_run": None, **changes}
        return self.store.automation(self.store.save_automation(a))

    def wait_until_idle(self):
        deadline = time.time() + 10
        while self.runner.running() and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(self.runner.running())

    def test_phone_on_usb_and_wifi_is_listed_once_and_prefers_usb(self):
        self.setup_farm({"192.168.1.5:5555": ("device", "HW1"), "USB1": ("device", "HW1")})
        [phone] = self.phones.all()
        self.assertEqual((phone["id"], phone["serial"], phone["wifi"]), ("HW1", "USB1", False))

    def test_phone_keeps_its_name_when_moving_to_wifi(self):
        self.setup_farm({"USB1": ("device", "HW1")})
        self.store.rename("HW1", "Left phone")
        self.adb.devices = {"192.168.1.5:5555": ("device", "HW1")}
        self.phones.scan()
        [phone] = self.phones.all()
        self.assertEqual((phone["name"], phone["wifi"]), ("Left phone", True))

    def test_unplugged_phone_shows_as_disconnected(self):
        self.setup_farm({"USB1": ("device", "HW1")})
        self.adb.devices = {}
        self.phones.scan()
        self.assertEqual(self.phones.all()[0]["status"], "disconnected")
        with self.assertRaises(AdbError):
            self.phones.ready("HW1")

    def test_phone_waiting_for_permission_is_visible(self):
        self.setup_farm({"USB1": ("unauthorized", "")})
        self.assertEqual(self.phones.all()[0]["status"], "needs_permission")

    def test_action_reaches_every_phone_and_reports_failures_separately(self):
        self.setup_farm({f"USB{n}": ("device", f"HW{n}") for n in range(20)})
        results = self.runner.act([f"HW{n}" for n in range(20)] + ["GONE"], Step(type="tap", x=0.5, y=0.25))
        self.assertEqual([r["ok"] for r in results], [True] * 20 + [False])
        self.assertEqual({s for s, c in self.adb.calls if c == "input tap 500 500"}, {f"USB{n}" for n in range(20)})

    def test_landscape_positions_are_rotated(self):
        self.setup_farm({"USB1": ("device", "HW1")})
        self.runner.act(["HW1"], Step(type="tap", x=1, y=1, landscape=True))
        self.assertEqual(self.adb.calls, [("USB1", "input tap 1999 999")])

    def test_automation_runs_on_all_phones(self):
        self.setup_farm({"USB1": ("device", "HW1"), "USB2": ("device", "HW2")})
        self.assertEqual(self.runner.run(self.automation()), 2)
        self.wait_until_idle()
        self.assertEqual([r["ok"] for r in self.store.activity()], [1, 1])

    def test_automation_can_be_stopped_during_a_wait(self):
        self.setup_farm({"USB1": ("device", "HW1")})
        a = self.automation(steps=[{"type": "wait", "seconds": 600}])
        self.runner.run(a)
        self.runner.cancel(a["id"])
        self.wait_until_idle()
        self.assertEqual(self.store.activity()[0]["message"], "Stopped")

    def test_due_automation_runs_but_long_missed_one_is_skipped(self):
        self.setup_farm({"USB1": ("device", "HW1")})
        ago = lambda **t: (datetime.now() - timedelta(**t)).isoformat()
        self.automation(name="Due", next_run=ago(seconds=5))
        self.automation(name="Missed", next_run=ago(hours=3))
        self.runner.tick()
        self.wait_until_idle()
        log = {r["action"]: r["ok"] for r in self.store.activity()}
        self.assertEqual(log, {"Due": 1, "Missed": 0})
        self.assertTrue(all(a["next_run"] > datetime.now().isoformat() for a in self.store.automations()))

    VISIT = {"channels": ["https://www.tiktok.com/@one", "https://www.youtube.com/@two"], "phones": ["HW1"],
             "steps": [{"type": "open_channel"}, {"type": "swipe", "y": 0.75, "y2": 0.25}]}

    def visit(self, installed, front="", **changes):
        self.setup_farm({"USB1": ("device", "HW1")})
        shell = self.adb.shell
        self.adb.shell = lambda c, s, timeout=None: shell(c, s) or (installed if c.startswith("pm list") else front if c.startswith("dumpsys activity") else "")
        self.runner.run(self.automation(**{**self.VISIT, **changes}))
        self.wait_until_idle()
        return [c for _, c in self.adb.calls if c.startswith(("am start", "input swipe"))]

    def test_steps_run_once_per_channel_in_the_right_app(self):
        opened, swipe1, second, swipe2 = self.visit("package:com.zhiliaoapp.musically\npackage:com.google.android.youtube")
        self.assertIn("https://www.tiktok.com/@one -p com.zhiliaoapp.musically", opened)
        self.assertIn("https://www.youtube.com/@two -p com.google.android.youtube", second)
        self.assertTrue(swipe1 == swipe2 and swipe1.startswith("input swipe"))
        self.assertEqual([r["message"] for r in self.store.activity()],
                         ["2 of 2 channels visited", "YouTube @two", "TikTok @one"])

    def test_one_failed_channel_does_not_stop_the_others(self):
        self.visit("package:com.google.android.youtube")
        summary, good, bad = self.store.activity()
        self.assertEqual((summary["ok"], summary["message"]), (0, "1 of 2 channels visited"))
        self.assertEqual((good["ok"], bad["ok"]), (1, 0))
        self.assertIn("TikTok is not installed", bad["message"])

    def test_visit_stops_touching_the_phone_when_someone_switches_app(self):
        front = "  topResumedActivity=ActivityRecord{6315196 u0 com.android.chrome/com.google.Main t5317}"
        calls = self.visit("package:com.ss.android.ugc.trill\npackage:com.google.android.youtube", front=front)
        self.assertFalse([c for c in calls if c.startswith("input swipe")])
        self.assertEqual([r["ok"] for r in self.store.activity()], [0, 0, 0])
        self.assertIn("Another app was on screen", self.store.activity()[1]["message"])

    def test_channels_are_tidied(self):
        for typed, link in {
            " @some.name ": "https://www.tiktok.com/@some.name",
            "https://www.tiktok.com/@a/video/123?x=1": "https://www.tiktok.com/@a",
            "tiktok.com/@a": "https://www.tiktok.com/@a",
            "https://v.douyin.com/iAbC-1_/": "https://v.douyin.com/iAbC-1_/",
            "https://m.youtube.com/channel/UC1/videos": "https://www.youtube.com/channel/UC1",
            "https://www.instagram.com/name/?igsh=1": "https://www.instagram.com/name",
            "https://www.instagram.com/pizza/": "https://www.instagram.com/pizza",
        }.items():
            self.assertEqual(channels.tidy(typed), link)
        for typed in ("hello", "https://example.com/@a", "https://tiktok.com.evil.com/@a", "https://www.youtube.com/watch?v=1",
                      "https://www.instagram.com/p/abc/", "https://www.douyin.com/user/MS4", "https://[", "@a;reboot"):
            with self.assertRaises(AdbError, msg=typed):
                channels.tidy(typed)

    def test_channel_visits_only_look_and_use_one_phone(self):
        look, one = ["open_channel", "screenshot"], ["HW1"]
        self.assertEqual(channels.check(["@a", "@a", " "], look, one), ["https://www.tiktok.com/@a"])
        self.assertEqual(channels.check([], ["tap"], []), [])
        for args in ((["@a"], look + ["tap"], one), (["@a"], look + ["type"], one), (["@a"], look, []),
                     (["@a"], look, ["HW1", "HW2"]), (["@a"], ["screenshot"], one), ([], look, one)):
            with self.assertRaises(AdbError, msg=args):
                channels.check(*args)

    def test_automations_saved_by_an_older_version_still_open(self):
        import sqlite3
        path = Path(tempfile.mkdtemp()) / "old.db"
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE automations (id TEXT PRIMARY KEY, name TEXT NOT NULL, steps TEXT NOT NULL, phones TEXT NOT NULL,"
                   " schedule TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, next_run TEXT, last_run TEXT)")
        db.execute("INSERT INTO automations VALUES ('1', 'Old', '[]', '[]', '{}', 1, NULL, NULL)")
        db.commit()
        db.close()
        for _ in range(2):
            self.assertEqual(Store(path).automation("1")["channels"], [])

    def test_daily_schedule(self):
        now = datetime(2026, 1, 1, 9, 0)
        self.assertEqual(next_run({"type": "daily", "time": "09:30"}, now), "2026-01-01T09:30:00")
        self.assertEqual(next_run({"type": "daily", "time": "09:00"}, now), "2026-01-02T09:00:00")
        self.assertIsNone(next_run({"type": "manual"}, now))

    def test_wifi_connection_is_judged_by_adbs_answer(self):
        adb = FakeAdb({})
        for answer in ("connected to 10.0.0.2:5555", "already connected to 10.0.0.2:5555"):
            adb.answer = answer
            self.assertEqual(adb.connect("10.0.0.2:5555"), "10.0.0.2:5555")
        for answer in ("failed to connect to 10.0.0.2:5555", "cannot connect to 10.0.0.2:5555: refused",
                       "failed to authenticate to 10.0.0.2:5555"):
            adb.answer = answer
            with self.assertRaises(AdbError):
                adb.connect("10.0.0.2:5555")

    def test_connecting_again_restarts_a_connection_that_awaits_permission(self):
        adb = FakeAdb({"10.0.0.2:5555": ("unauthorized", "")})
        ran = []
        adb.run = lambda *args, **_: ran.append(args) or "connected to 10.0.0.2:5555"
        adb.connect("10.0.0.2")
        self.assertEqual(ran, [("disconnect", "10.0.0.2:5555"), ("connect", "10.0.0.2")])

if __name__ == "__main__":
    unittest.main()
