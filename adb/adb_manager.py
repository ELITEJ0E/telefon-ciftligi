"""Thin wrapper around the adb command line tool."""
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

import config.settings as cfg

KEYCODES = {
    "home": 3, "back": 4, "recents": 187, "enter": 66, "delete": 67,
    "wake": 224, "sleep": 223, "power": 26, "volume_up": 24, "volume_down": 25,
}
PACKAGE_RE = re.compile(r"^[A-Za-z][\w]*(\.[A-Za-z0-9_]+)+$")
ADDRESS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]*(:\d{1,5})?$")


class AdbError(Exception):
    """An adb problem, worded so it can be shown to the user."""


class ADBManager:
    def __init__(self, path: str | None = None):
        self.path = path or cfg.ADB_PATH

    # ─── Running commands ─────────────────────────────────────

    def _exec(self, args: list[str], serial: str | None, timeout: float) -> subprocess.CompletedProcess:
        if not self.path:
            raise AdbError("ADB was not found on this computer. Install Android platform-tools, then restart PhoneFarm.")
        cmd = [self.path] + (["-s", serial] if serial else []) + args
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            return subprocess.run(cmd, capture_output=True, timeout=timeout,
                                  stdin=subprocess.DEVNULL, creationflags=flags)
        except subprocess.TimeoutExpired:
            raise AdbError("The phone took too long to answer.") from None
        except OSError as e:
            raise AdbError(f"ADB could not be started: {e}") from None

    def run(self, *args: str, serial: str | None = None, timeout: float | None = None) -> str:
        """Run adb and return its text output. Raises AdbError if it fails."""
        r = self._exec(list(args), serial, timeout or cfg.ADB_TIMEOUT)
        out = r.stdout.decode("utf-8", "replace").strip()
        if r.returncode != 0:
            err = r.stderr.decode("utf-8", "replace").strip()
            raise AdbError(self._explain(err or out))
        return out

    def shell(self, command: str, serial: str, timeout: float | None = None) -> str:
        return self.run("shell", command, serial=serial, timeout=timeout)

    @staticmethod
    def _explain(raw: str) -> str:
        text = raw.lower()
        if "unauthorized" in text:
            return "Unlock the phone and tap Allow on the USB debugging message."
        if "not found" in text and "device" in text or "device offline" in text or "no devices" in text:
            return "The phone is not connected."
        if "install_failed_update_incompatible" in text:
            return "A version signed by someone else is already installed. Uninstall it first."
        if "install_failed_version_downgrade" in text:
            return "A newer version is already installed. Uninstall it first."
        if "install_failed_insufficient_storage" in text:
            return "The phone does not have enough free storage."
        if "install_failed_no_matching_abis" in text:
            return "This APK was not built for this phone's processor."
        if "install_failed_user_restricted" in text:
            return "The phone blocked the install. Turn on Install via USB in Developer options."
        if "inject_events" in text:
            return ("The phone blocked remote taps. In Developer options, turn on "
                    "USB debugging (Security settings), then reconnect.")
        lines = [line for line in raw.splitlines() if line.strip()]
        return lines[-1][:300] if lines else "The command failed without an explanation."

    # ─── Connections ──────────────────────────────────────────

    def list_devices(self) -> list[dict]:
        """Everything adb can see, including phones still waiting for permission."""
        devices = []
        for line in self.run("devices", "-l").splitlines():
            m = re.match(r"^(\S+)\s+(device|unauthorized|offline|authorizing|connecting|recovery|"
                         r"sideload|bootloader|no permissions)\b(.*)$", line)
            if not m:
                continue
            model = re.search(r"model:(\S+)", m[3])
            devices.append({"serial": m[1], "state": m[2],
                            "model": model[1].replace("_", " ") if model else ""})
        return devices

    def connect(self, address: str) -> str:
        """Connect over Wi-Fi. adb can exit 0 on failure, so the text is checked too."""
        address = self._address(address)
        full = address if ":" in address else f"{address}:5555"
        if any(d["serial"] == full and d["state"] != "device" for d in self.list_devices()):
            self.disconnect(full)   # adb would say "already connected"; starting over shows the prompt again
        out = self.run("connect", address, timeout=20)
        if "failed to authenticate" in out:
            raise AdbError("Phone found. Unlock it, tick Always allow, tap Allow, then press Connect again.")
        if not re.search(r"^(already )?connected to", out, re.M):
            raise AdbError(f"Could not reach {address}. Check that the phone is on the same Wi-Fi, that "
                           "Wireless debugging is on, and that the port is the one shown now.")
        return address

    def pair(self, address: str, code: str) -> None:
        address = self._address(address)
        if ":" not in address:
            raise AdbError("Include the port shown next to the pairing code, such as 192.168.1.20:37123.")
        if not re.fullmatch(r"\d{6}", code):
            raise AdbError("The pairing code is the 6 digits shown on the phone.")
        try:
            out = self.run("pair", address, code, timeout=25)
        except AdbError:
            out = ""
        if "Successfully paired" not in out:
            raise AdbError("Pairing failed. Keep the pairing window open on the phone and check the address and code.")

    def disconnect(self, serial: str) -> None:
        self.run("disconnect", serial)

    def switch_to_wifi(self, serial: str) -> str:
        """Turn a USB phone into a Wi-Fi phone so the cable can be removed."""
        ip = self.wifi_ip(serial)
        if not ip:
            raise AdbError("This phone is not on Wi-Fi. Connect it to the same network as this computer.")
        self.run("tcpip", "5555", serial=serial)
        for attempt in range(5):
            time.sleep(1.5)
            try:
                return self.connect(f"{ip}:5555")
            except AdbError:
                if attempt == 4:
                    raise
        raise AdbError("Could not switch to Wi-Fi.")

    def wifi_ip(self, serial: str) -> str | None:
        m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", self.shell("ip -4 addr show wlan0 2>/dev/null; true", serial))
        return m[1] if m else None

    def discover(self) -> list[dict]:
        """Phones announcing Wireless debugging on this network."""
        found = []
        for line in self.run("mdns", "services").splitlines():
            m = re.match(r"^(\S+)\s+_adb-tls-(connect|pairing)\._tcp\.?\s+(\S+:\d+)", line)
            if m:
                found.append({"name": m[1], "kind": m[2], "address": m[3]})
        return found

    @staticmethod
    def _address(address: str) -> str:
        address = address.strip()
        if not ADDRESS_RE.match(address):
            raise AdbError("Enter the address shown on the phone, such as 192.168.1.20:41235.")
        return address

    # ─── Phone details ────────────────────────────────────────

    def details(self, serial: str) -> dict:
        """Read everything the dashboard shows in one round trip."""
        out = self.shell(
            "for p in ro.serialno ro.product.model ro.product.manufacturer ro.build.version.release; "
            "do echo \"$p=$(getprop $p)\"; done; dumpsys battery; wm size; df -k /data | tail -n 1", serial)

        def find(pattern: str) -> str | None:
            hits = re.findall(pattern, out, re.M)
            return hits[-1].strip() if hits else None

        size = re.search(r"Override size: (\d+)x(\d+)", out) or re.search(r"Physical size: (\d+)x(\d+)", out)
        level, temp, charging = find(r"^\s*level: (\d+)"), find(r"^\s*temperature: (-?\d+)"), find(r"^\s*status: (\d+)")
        disk = re.search(r"(\d+)\s+(\d+)\s+(\d+)\s+\d+%", out)
        return {
            "hardware_id": find(r"^ro\.serialno=(.*)$") or "",
            "model": find(r"^ro\.product\.model=(.*)$") or "Android phone",
            "maker": find(r"^ro\.product\.manufacturer=(.*)$") or "",
            "android": find(r"^ro\.build\.version\.release=(.*)$") or "",
            "battery": int(level) if level else None,
            "charging": charging in ("2", "5"),
            "temperature": int(temp) / 10 if temp else None,
            "width": int(size[1]) if size else None,
            "height": int(size[2]) if size else None,
            "free_gb": round(int(disk[3]) / 1024 ** 2, 1) if disk else None,
        }

    # ─── Screen and input ─────────────────────────────────────

    def screen_png(self, serial: str) -> bytes:
        r = self._exec(["exec-out", "screencap", "-p"], serial, cfg.ADB_TIMEOUT)
        start = r.stdout.find(b"\x89PNG")   # some phones print a warning first
        if r.returncode != 0 or start < 0:
            raise AdbError(self._explain(r.stderr.decode("utf-8", "replace") or "The screen could not be captured."))
        return r.stdout[start:]

    def tap(self, serial: str, x: int, y: int) -> None:
        self.shell(f"input tap {int(x)} {int(y)}", serial)

    def swipe(self, serial: str, x1: int, y1: int, x2: int, y2: int, ms: int = 300) -> None:
        self.shell(f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(ms)}", serial)

    def type_text(self, serial: str, text: str) -> None:
        if not text.isascii() or not text.isprintable():
            raise AdbError("Android only accepts plain English letters, numbers and symbols typed from a computer.")
        if text:
            self.shell("input text " + shlex.quote(text.replace(" ", "%s")), serial)

    def key(self, serial: str, name: str) -> None:
        if name not in KEYCODES:
            raise AdbError(f"Unknown button: {name}")
        self.shell(f"input keyevent {KEYCODES[name]}", serial)

    def wake(self, serial: str) -> None:
        """Turn the screen on and get past a swipe-only lock screen."""
        self.shell("input keyevent 224; wm dismiss-keyguard; true", serial)
        for _ in range(4):
            time.sleep(0.5)
            state = self.shell("dumpsys window | grep -E 'isKeyguardShowing|mDreamingLockscreen'; true", serial)
            if not re.search(r"(isKeyguardShowing|mDreamingLockscreen)=true", state):
                return
        raise AdbError("The phone is locked with a PIN or pattern. Unlock it, then try again.")

    # ─── Apps ─────────────────────────────────────────────────

    def apps(self, serial: str) -> list[str]:
        out = self.shell("pm list packages -3", serial)
        return sorted(line[8:].strip() for line in out.splitlines() if line.startswith("package:"))

    def open_app(self, serial: str, package: str) -> None:
        package = self._package(package)
        out = self.shell("cmd package resolve-activity --brief -a android.intent.action.MAIN "
                         f"-c android.intent.category.LAUNCHER {package}; true", serial)
        target = out.splitlines()[-1].strip() if out else ""
        if not target.startswith(package + "/"):
            raise AdbError(f"{package} is not installed on this phone, or cannot be opened.")
        self._start(f"am start -n {shlex.quote(target)}", serial)

    def close_app(self, serial: str, package: str) -> None:
        self.shell(f"am force-stop {self._package(package)}", serial)

    def open_url(self, serial: str, url: str) -> None:
        if not re.match(r"^https?://\S+$", url):
            raise AdbError("Web addresses must start with http:// or https://")
        self._start(f"am start -a android.intent.action.VIEW -d {shlex.quote(url)}", serial)

    def open_in_app(self, serial: str, url: str, app: str, packages: list[str]) -> None:
        """Open a link in one app, without Android asking which app to use."""
        installed = self.shell("pm list packages --user 0", serial).split()
        package = next((p for p in packages if f"package:{p}" in installed), None)
        if not package:
            raise AdbError(f"{app} is not installed on this phone.")
        self._start(f"am start -a android.intent.action.VIEW -d {shlex.quote(url)} -p {package}", serial)

    def front_app(self, serial: str) -> str:
        """The ID of the app on screen, or an empty string if Android does not say."""
        out = self.shell("dumpsys activity activities | grep -E 'topResumedActivity|mResumedActivity'; true", serial)
        match = re.search(r"ResumedActivity[:=] ?ActivityRecord\{\S+ u\d+ ([\w.]+)/", out)
        return match[1] if match else ""

    def _start(self, command: str, serial: str) -> None:
        out = self.shell(command + " 2>&1", serial)   # am can report errors with exit code 0
        if re.search(r"^Error", out, re.M):
            raise AdbError(self._explain(out))

    def install(self, serial: str, apk: Path) -> None:
        self.run("install", "-r", str(apk), serial=serial, timeout=300)

    def uninstall(self, serial: str, package: str) -> None:
        self.run("uninstall", self._package(package), serial=serial, timeout=60)

    def reboot(self, serial: str) -> None:
        self.run("reboot", serial=serial)

    @staticmethod
    def _package(package: str) -> str:
        if not PACKAGE_RE.match(package):
            raise AdbError("App IDs look like com.example.app")
        return package
