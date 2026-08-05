"""
ADB Manager — tüm ADB işlemleri için merkezi sınıf.
Ders 1-6: ADB komutları, dosya işlemleri, ekran görüntüsü, video, scrcpy.
"""
import subprocess
import json
import time
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional
import config.settings as cfg


class ADBManager:
    """Tüm ADB komutlarını yöneten sınıf."""

    def __init__(self, adb_path: str = None):
        self.adb = adb_path or cfg.ADB_PATH

    # ─── Temel Komutlar ───────────────────────────────────────────

    def _run(self, *args, timeout: int = None, device: str = None) -> tuple[str, int]:
        """ADB komutu çalıştır, (stdout, returncode) döndür."""
        cmd = [self.adb]
        if device:
            cmd += ["-s", device]
        cmd += list(args)
        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=timeout or cfg.ADB_TIMEOUT)
            return r.stdout.strip(), r.returncode
        except subprocess.TimeoutExpired:
            return "TIMEOUT", -1
        except FileNotFoundError:
            return "ADB_NOT_FOUND", -2

    def _run_ok(self, *args, device: str = None) -> bool:
        """Komut başarılı mı?"""
        _, rc = self._run(*args, device=device)
        return rc == 0

    # ─── Cihaz Tarama (Ders 3) ────────────────────────────────────

    def list_devices(self) -> list[dict]:
        """Online cihazları tara, detaylı bilgi döndür."""
        stdout, _ = self._run("devices", "-l")
        devices = []
        for line in stdout.split("\n")[1:]:  # ilk satır "List of devices attached"
            if not line.strip():
                continue
            parts = line.split()
            if len(parts) >= 2:
                serial = parts[0]
                state = parts[1]
                info = {}
                for p in parts[2:]:
                    if ":" in p:
                        k, v = p.split(":", 1)
                        info[k] = v
                devices.append({
                    "serial": serial,
                    "state": state,
                    "model": info.get("model", "unknown"),
                    "device": info.get("device", "unknown"),
                    "transport_id": info.get("transport_id", ""),
                })
        return devices

    def get_online_serials(self) -> list[str]:
        """Online cihazların seri numaralarını döndür."""
        return [d["serial"] for d in self.list_devices() if d["state"] == "device"]

    # ─── Cihaz Bilgisi ────────────────────────────────────────────

    def get_device_info(self, serial: str) -> dict:
        """Tek bir cihazın tüm bilgilerini döndür."""
        def prop(key):
            out, _ = self._run("shell", "getprop", key, device=serial)
            return out

        def dumpsys(service, *filters):
            cmd = ["shell", "dumpsys", service]
            cmd.extend(filters)
            out, _ = self._run(*cmd, device=serial)
            return out

        info = {
            "serial": serial,
            "model": prop("ro.product.model"),
            "manufacturer": prop("ro.product.manufacturer"),
            "brand": prop("ro.product.brand"),
            "android_version": prop("ro.build.version.release"),
            "sdk": prop("ro.build.version.sdk"),
            "build_fingerprint": prop("ro.build.fingerprint"),
        }

        # Batarya
        battery = dumpsys("battery")
        for line in battery.split("\n"):
            line = line.strip()
            if line.startswith("level:"):
                info["battery_level"] = int(line.split(":")[1].strip())
            if line.startswith("status:"):
                info["battery_status"] = line.split(":")[1].strip()
            if line.startswith("temperature:"):
                temp = int(line.split(":")[1].strip())
                info["battery_temp"] = f"{temp / 10:.1f}°C"
            if line.startswith("health:"):
                info["battery_health"] = line.split(":")[1].strip()

        # RAM & Depolama
        mem = dumpsys("meminfo")
        for line in mem.split("\n"):
            line = line.strip()
            if "Total RAM:" in line:
                info["total_ram"] = line.split(":")[1].strip().split(",")[0].strip()
            if "Free RAM:" in line:
                info["free_ram"] = line.split(":")[1].strip().split(",")[0].strip()

        disk, _ = self._run("shell", "df", "-h", "/data", device=serial)
        parts = disk.split()
        if len(parts) >= 10:
            info["storage_total"] = parts[6]
            info["storage_used"] = parts[7]
            info["storage_free"] = parts[8]

        # Ekran
        size, _ = self._run("shell", "wm", "size", device=serial)
        info["screen_size"] = size.replace("Physical size: ", "").strip() if size else "unknown"

        # Online durum
        info["online"] = self.is_online(serial)

        return info

    def is_online(self, serial: str) -> bool:
        """Cihaz online mı?"""
        stdout, _ = self._run("devices")
        for line in stdout.split("\n"):
            if serial in line and "\tdevice" in line:
                return True
        return False

    # ─── APK İşlemleri (Ders 2) ───────────────────────────────────

    def install_apk(self, apk_path: str, serial: str = None) -> dict:
        """APK yükle."""
        if not Path(apk_path).exists():
            return {"success": False, "error": f"APK bulunamadı: {apk_path}"}
        out, rc = self._run("install", "-r", apk_path, device=serial, timeout=120)
        return {"success": rc == 0, "output": out}

    def install_apk_multi(self, apk_path: str, serials: list[str]) -> dict[str, dict]:
        """Birden fazla cihaza APK yükle."""
        results = {}
        for serial in serials:
            results[serial] = self.install_apk(apk_path, serial)
        return results

    def uninstall_pkg(self, package: str, serial: str = None) -> dict:
        """Paket (APK) kaldır."""
        out, rc = self._run("uninstall", package, device=serial)
        return {"success": rc == 0, "output": out}

    def list_packages(self, serial: str = None, filter_term: str = None) -> list[str]:
        """Yüklü paketleri listele."""
        stdout, _ = self._run("shell", "pm", "list", "packages", device=serial)
        packages = [line.replace("package:", "").strip()
                    for line in stdout.split("\n") if line.strip()]
        if filter_term:
            packages = [p for p in packages if filter_term.lower() in p.lower()]
        return packages

    def list_third_party_packages(self, serial: str = None) -> list[str]:
        """Sadece 3. parti paketleri listele."""
        stdout, _ = self._run("shell", "pm", "list", "packages", "-3", device=serial)
        return [line.replace("package:", "").strip()
                for line in stdout.split("\n") if line.strip()]

    # ─── Dosya İşlemleri (Ders 2) ─────────────────────────────────

    def push_file(self, local_path: str, remote_path: str, serial: str = None) -> dict:
        """Telefona dosya gönder."""
        out, rc = self._run("push", local_path, remote_path, device=serial)
        return {"success": rc == 0, "output": out}

    def pull_file(self, remote_path: str, local_path: str, serial: str = None) -> dict:
        """Telefondan dosya çek."""
        out, rc = self._run("pull", remote_path, local_path, device=serial)
        return {"success": rc == 0, "output": out}

    # ─── Ekran Görüntüsü (Ders 2) ─────────────────────────────────

    def screenshot(self, serial: str, save_dir: str = None) -> dict:
        """Ekran görüntüsü al, bilgisayara kaydet."""
        save_dir = Path(save_dir or cfg.SCREENSHOTS_DIR)
        save_dir.mkdir(parents=True, exist_ok=True)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        remote_path = f"/sdcard/phonefarm_{ts}.png"
        local_filename = f"{serial}_{ts}.png"
        local_path = save_dir / local_filename

        # Telefonda screencap
        self._run("shell", "screencap", "-p", remote_path, device=serial)
        time.sleep(0.5)
        # Bilgisayara çek
        out, rc = self._run("pull", remote_path, str(local_path), device=serial)
        # Telefondakini sil
        self._run("shell", "rm", remote_path, device=serial)

        return {
            "success": rc == 0 and local_path.exists(),
            "path": str(local_path),
            "filename": local_filename
        }

    def screenshot_all(self, serials: list[str]) -> dict[str, dict]:
        """Tüm cihazlardan ekran görüntüsü al."""
        return {s: self.screenshot(s) for s in serials}

    # ─── Ekran Kaydı (Ders 2) ─────────────────────────────────────

    def start_recording(self, serial: str, duration: int = 10, save_dir: str = None) -> dict:
        """Cihazda ekran kaydı başlat, bilgisayara çek."""
        save_dir = Path(save_dir or cfg.LOGS_DIR)
        save_dir.mkdir(parents=True, exist_ok=True)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        remote_path = f"/sdcard/phonefarm_rec_{ts}.mp4"
        local_filename = f"{serial}_rec_{ts}.mp4"
        local_path = save_dir / local_filename

        # Screenrecord'u arkaplanda başlat (duration saniye sonra biter)
        self._run("shell", f"screenrecord --time-limit {duration} {remote_path}",
                   device=serial, timeout=duration + 10)
        time.sleep(0.5)
        # Bilgisayara çek
        self._run("pull", remote_path, str(local_path), device=serial, timeout=30)
        self._run("shell", "rm", remote_path, device=serial)

        return {
            "success": local_path.exists(),
            "path": str(local_path),
            "filename": local_filename,
            "duration": duration
        }

    # ─── Shell Komutları (Ders 3) ──────────────────────────────────

    def shell(self, command: str, serial: str = None, timeout: int = None) -> dict:
        """Telefonda shell komutu çalıştır."""
        out, rc = self._run("shell", command, device=serial, timeout=timeout)
        return {"success": rc == 0, "output": out}

    def shell_multi(self, command: str, serials: list[str]) -> dict[str, dict]:
        """Birden fazla cihazda aynı shell komutunu çalıştır."""
        return {s: self.shell(command, s) for s in serials}

    # ─── Uygulama Kontrolü (Ders 4, 5) ────────────────────────────

    def start_app(self, package: str, activity: str = None, serial: str = None) -> dict:
        """Uygulama başlat."""
        if activity:
            cmd = f"am start -n {package}/{activity}"
        else:
            # monkey ile başlat
            cmd = f"monkey -p {package} -c android.intent.category.LAUNCHER 1"
        return self.shell(cmd, serial)

    def stop_app(self, package: str, serial: str = None) -> dict:
        """Uygulamayı durdur."""
        return self.shell(f"am force-stop {package}", serial)

    def start_app_multi(self, package: str, serials: list[str]) -> dict[str, dict]:
        """Çoklu cihazda uygulama başlat."""
        return {s: self.start_app(package, serial=s) for s in serials}

    def open_youtube(self, serial: str = None) -> dict:
        """YouTube aç."""
        return self.start_app("com.google.android.youtube", serial=serial)

    def open_instagram(self, serial: str = None) -> dict:
        """Instagram aç."""
        return self.start_app("com.instagram.android", serial=serial)

    def open_whatsapp(self, serial: str = None) -> dict:
        """WhatsApp aç."""
        return self.start_app("com.whatsapp", serial=serial)

    def open_url(self, url: str, serial: str = None) -> dict:
        """URL'yi tarayıcıda aç."""
        return self.shell(f'am start -a android.intent.action.VIEW -d "{url}"', serial)

    # ─── Sistem Komutları ─────────────────────────────────────────

    def reboot(self, serial: str = None) -> dict:
        """Cihazı yeniden başlat."""
        out, rc = self._run("reboot", device=serial)
        return {"success": rc == 0, "output": out}

    def reboot_multi(self, serials: list[str]) -> dict[str, dict]:
        """Çoklu cihaz yeniden başlat."""
        return {s: self.reboot(s) for s in serials}

    def reboot_bootloader(self, serial: str = None) -> dict:
        """Bootloader'a yeniden başlat."""
        out, rc = self._run("reboot-bootloader", device=serial)
        return {"success": rc == 0, "output": out}

    # ─── Girdi Simülasyonu ────────────────────────────────────────

    def tap(self, x: int, y: int, serial: str = None) -> dict:
        """Ekrana tıkla."""
        return self.shell(f"input tap {x} {y}", serial)

    def swipe(self, x1: int, y1: int, x2: int, y2: int,
              duration: int = 300, serial: str = None) -> dict:
        """Kaydır."""
        return self.shell(f"input swipe {x1} {y1} {x2} {y2} {duration}", serial)

    def type_text(self, text: str, serial: str = None) -> dict:
        """Metin yaz."""
        # Turkish chars need escaping
        escaped = text.replace(" ", "%s").replace("'", "\\'")
        return self.shell(f"input text '{escaped}'", serial)

    def press_key(self, keycode: int, serial: str = None) -> dict:
        """Tuşa bas."""
        return self.shell(f"input keyevent {keycode}", serial)

    # Yaygın keycode'lar
    KEY_HOME = 3
    KEY_BACK = 4
    KEY_ENTER = 66
    KEY_DEL = 67
    KEY_POWER = 26
    KEY_VOLUME_UP = 24
    KEY_VOLUME_DOWN = 25

    def press_home(self, serial: str = None) -> dict:
        return self.press_key(self.KEY_HOME, serial)

    def press_back(self, serial: str = None) -> dict:
        return self.press_key(self.KEY_BACK, serial)

    # ─── Ağ Bilgisi ────────────────────────────────────────────────

    def get_ip(self, serial: str = None) -> str:
        """Cihazın IP adresini al."""
        out, _ = self._run("shell", "ip", "-4", "addr", "show", "wlan0",
                            device=serial)
        for line in out.split("\n"):
            if "inet " in line:
                return line.strip().split()[1].split("/")[0]
        return "unknown"

    # ─── Proxy Yönetimi ─────────────────────────────────────────

    def set_proxy(self, ip: str, port: int, serial: str = None) -> dict:
        """Cihazda global HTTP proxy ayarla."""
        if not ip or not port:
            return {"success": False, "error": "IP ve port gerekli"}
        self._run("shell", "settings", "put", "global", "http_proxy",
                  f"{ip}:{port}", device=serial)
        return {"success": True, "proxy": f"{ip}:{port}"}

    def clear_proxy(self, serial: str = None) -> dict:
        """Cihazda proxy'yi kaldır."""
        self._run("shell", "settings", "put", "global", "http_proxy",
                  ":0", device=serial)
        return {"success": True}

    def get_proxy(self, serial: str = None) -> dict:
        """Cihazdaki aktif proxy'yi oku."""
        out, _ = self._run("shell", "settings", "get", "global",
                           "http_proxy", device=serial)
        proxy = out.strip()
        return {"success": True, "proxy": proxy if proxy and proxy != "null" else ""}

    # ─── scrcpy (Ders 1) ──────────────────────────────────────────

    def start_scrcpy(self, serial: str = None, **options) -> dict:
        """scrcpy ile telefon ekranını bilgisayara yansıt."""
        cmd = [cfg.SCRCPY_PATH]
        if serial:
            cmd += ["-s", serial]
        # Opsiyonlar
        if options.get("no_audio"):
            cmd.append("--no-audio")
        if options.get("max_size"):
            cmd.append(f"--max-size={options['max_size']}")
        if options.get("bit_rate"):
            cmd.append(f"--bit-rate={options['bit_rate']}")

        # scrcpy ayrı pencerede açılır, bu yüzden background'da başlat
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return {"success": True, "message": f"scrcpy başlatıldı: {serial or 'ilk cihaz'}"}
        except FileNotFoundError:
            return {"success": False, "error": f"scrcpy bulunamadı: {cfg.SCRCPY_PATH}"}

    # ─── Bağlantı Yönetimi ────────────────────────────────────────

    def connect_tcpip(self, ip: str, port: int = 5555) -> dict:
        """TCP/IP üzerinden bağlan."""
        out, rc = self._run("connect", f"{ip}:{port}")
        return {"success": rc == 0, "output": out}

    def disconnect(self, serial: str = None) -> dict:
        """Bağlantıyı kes."""
        if serial:
            out, rc = self._run("disconnect", serial)
        else:
            out, rc = self._run("disconnect")
        return {"success": rc == 0, "output": out}

    # ─── MD5 / Hızlı Kimlik ────────────────────────────────────────

    @staticmethod
    def device_id(serial: str) -> str:
        """Seri numarasından kısa ID üret."""
        return hashlib.md5(serial.encode()).hexdigest()[:8]
