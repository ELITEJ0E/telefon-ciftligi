"""
FastAPI Routes — tüm API endpoint'leri.
Ders 7-10: Web API, yönetim paneli backend'i.
"""
import time
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional
import asyncio

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from adb.adb_manager import ADBManager
from phones.phone_manager import PhoneManager
from scripts.batch_tasks import BatchTaskRunner
from scripts.mirror import MirrorMode
from scripts.youtube_automation import YouTubeFarm
from scripts.instagram_automation import InstagramFarm
from scripts.whatsapp_automation import WhatsAppFarm
from scripts.playstore import PlayStoreFarm
from scripts.test_sessions import SessionManager
from scripts.scheduler import Scheduler
from scripts.earnings import EarningsCalculator
from scripts.antiban import AntiBan
from scripts.health_monitor import HealthMonitor
from scripts.telegram_bot import TelegramBot
from database.db import Database
import config.settings as cfg

logger = logging.getLogger(__name__)

# ─── Singleton'lar ────────────────────────────────────────────────

adb = ADBManager()
db = Database()
pm = PhoneManager(adb)
runner = BatchTaskRunner(db)
mirror = MirrorMode(adb)
ytfarm = YouTubeFarm(adb)
igfarm = InstagramFarm(adb)
wafarm = WhatsAppFarm(adb)
psfarm = PlayStoreFarm(adb)
session_mgr = SessionManager(db)
scheduler = Scheduler(db)
earnings = EarningsCalculator(db)
antiban = AntiBan(db)
telegram = TelegramBot()
health = HealthMonitor(adb, db, notifier=telegram)


def resolve_serials(config: dict):
    """Görev config'inden cihaz listesini çöz: serials veya group_id."""
    serials = config.get("serials")
    if serials:
        return list(serials)
    group_id = config.get("group_id")
    if group_id:
        for g in db.get_all_device_groups():
            if g["id"] == group_id:
                return g.get("serials", [])
    return pm.get_online_serials()


def scheduler_executor(task: dict):
    """Zamanlayıcı görevlerini çalıştıran executor."""
    config = task.get("config", {})
    serials = resolve_serials(config)
    watch = config.get("watch_seconds", 30)
    like = config.get("like", True)

    try:
        if task["task_type"] == "yt_channel":
            results = ytfarm.batch_channel_watch(
                serials, config.get("channel_url", ""), watch, like, anti_ban=antiban)
            if serials:
                db.log_task("yt_channel_watch", ",".join(serials), "success",
                            {"watch_seconds": watch, "liked": like,
                             "ok": sum(1 for r in results.values() if r.get("success"))})
        elif task["task_type"] == "ig_profile":
            results = igfarm.batch_visit(
                serials, config.get("profile_url", ""),
                watch_seconds=watch, like=like, anti_ban=antiban)
            if serials:
                db.log_task("ig_profile_visit", ",".join(serials), "success",
                            {"watch_seconds": watch, "liked": like,
                             "ok": sum(1 for r in results.values() if r.get("success"))})
        elif task["task_type"] == "apk_install":
            results = runner.apk_install_batch(adb, config.get("apk_path", ""), serials)
            if serials:
                db.log_task("apk_install", ",".join(serials), "success",
                            {"success": sum(1 for r in results.values() if r.get("success"))})
        elif task["task_type"] == "apk_uninstall":
            results = runner.apk_uninstall_batch(adb, config.get("package", ""), serials)
        elif task["task_type"] == "wa_message":
            results = wafarm.batch_send(
                serials, config.get("phone_number", ""),
                config.get("message", ""), anti_ban=antiban)
        else:
            results = {}
        telegram.send_message(f"✅ Görev tamamlandı: {task['name']} ({len(serials)} cihaz)")
    except Exception as e:
        telegram.send_message(f"❌ Görev hatası: {task['name']} — {e}")
        raise

# WebSocket istemcileri
ws_clients: set[WebSocket] = set()
loop: asyncio.AbstractEventLoop | None = None

# ─── FastAPI App ──────────────────────────────────────────────────

def create_app() -> FastAPI:
    app = FastAPI(title="PhoneFarm", version="2.0.0",
                  description="Android Telefon Çiftliği Yönetim Paneli")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.on_event("startup")
    async def _startup():
        global loop
        loop = asyncio.get_event_loop()

    @app.on_event("shutdown")
    async def _shutdown():
        pm.stop_monitoring()
        ws_clients.clear()

    # ─── REST API ─────────────────────────────────────────────────

    @app.get("/api/status")
    async def api_status():
        """Sistem durumu."""
        return {
            "status": "running",
            "timestamp": datetime.now().isoformat(),
            "adb_path": cfg.ADB_PATH,
            "scrcpy_path": cfg.SCRCPY_PATH,
            **pm.summary(),
            **db.stats(),
        }

    @app.get("/api/devices")
    async def api_devices(refresh: bool = False):
        """Tüm cihazları listele."""
        if refresh:
            pm.scan()
        phones = pm.get_all_phones()
        # Her cihaz için veritabanına kaydet
        for p in phones:
            db.upsert_device(p)
        return {"devices": phones, "count": len(phones)}

    @app.get("/api/devices/{serial}")
    async def api_device_detail(serial: str):
        """Tek cihaz detayı."""
        phone = pm.get_phone(serial)
        if not phone:
            phone = adb.get_device_info(serial)
        history = db.get_device_history(serial)
        apps = db.get_device_apps(serial)
        return {"device": phone, "status_history": history, "known_apps": apps}

    @app.post("/api/devices/{serial}/refresh")
    async def api_device_refresh(serial: str):
        """Cihazı yeniden detaylı tara."""
        info = adb.get_device_info(serial)
        with pm._lock:
            pm._phones[serial] = info
        db.upsert_device(info)
        return info

    @app.delete("/api/devices/{serial}")
    async def api_device_remove(serial: str):
        """Cihazı havuzdan çıkar."""
        pm.remove_phone(serial)
        return {"success": True, "serial": serial}

    # ─── Komutlar ─────────────────────────────────────────────────

    @app.post("/api/command/shell")
    async def api_shell(request: dict):
        """Shell komutu çalıştır."""
        serial = request.get("serial")
        command = request.get("command", "")
        result = adb.shell(command, serial)
        db.log_task("shell", serial or "all", "success" if result["success"] else "failed", result)
        return result

    @app.post("/api/command/shell-batch")
    async def api_shell_batch(request: dict):
        """Toplu shell komutu."""
        command = request.get("command", "")
        serials = request.get("serials") or pm.get_online_serials()
        results = runner.shell_batch(adb, command, serials)
        return {"results": results}

    @app.post("/api/command/tap")
    async def api_tap(request: dict):
        """Ekrana tıkla."""
        serial = request.get("serial")
        x = request.get("x", 0)
        y = request.get("y", 0)
        return adb.tap(x, y, serial)

    @app.post("/api/command/swipe")
    async def api_swipe(request: dict):
        """Kaydır."""
        serial = request.get("serial")
        x1 = request.get("x1", 0)
        y1 = request.get("y1", 0)
        x2 = request.get("x2", 0)
        y2 = request.get("y2", 0)
        duration = request.get("duration", 300)
        return adb.swipe(x1, y1, x2, y2, duration, serial)

    @app.post("/api/command/key")
    async def api_key(request: dict):
        """Tuş gönder."""
        serial = request.get("serial")
        keycode = request.get("keycode", 0)
        return adb.press_key(keycode, serial)

    # ─── APK İşlemleri ────────────────────────────────────────────

    @app.post("/api/apk/install")
    async def api_apk_install(request: dict):
        """Tek cihaza APK yükle."""
        serial = request.get("serial")
        apk_path = request.get("apk_path", "")
        result = adb.install_apk(apk_path, serial)
        if result["success"]:
            db.log_task("install", serial or "unknown", "success", {"apk": apk_path})
        else:
            db.log_task("install", serial or "unknown", "failed", result)
        return result

    @app.post("/api/apk/install-batch")
    async def api_apk_install_batch(request: dict):
        """Toplu APK yükleme."""
        apk_path = request.get("apk_path", "")
        serials = request.get("serials") or pm.get_online_serials()
        results = runner.apk_install_batch(adb, apk_path, serials)
        return {"results": results}

    @app.post("/api/apk/uninstall")
    async def api_apk_uninstall(request: dict):
        """APK kaldır."""
        serial = request.get("serial")
        package = request.get("package", "")
        result = adb.uninstall_pkg(package, serial)
        if result["success"]:
            db.log_uninstalled_app(serial or "unknown", package)
            db.log_task("uninstall", serial or "unknown", "success", {"package": package})
        return result

    @app.post("/api/apk/uninstall-batch")
    async def api_apk_uninstall_batch(request: dict):
        """Toplu APK kaldırma."""
        package = request.get("package", "")
        serials = request.get("serials") or pm.get_online_serials()
        results = runner.apk_uninstall_batch(adb, package, serials)
        return {"results": results}

    @app.get("/api/apk/packages/{serial}")
    async def api_packages(serial: str, third_party: bool = True):
        """Yüklü paketleri listele."""
        if third_party:
            packages = adb.list_third_party_packages(serial)
        else:
            packages = adb.list_packages(serial)
        return {"serial": serial, "packages": packages, "count": len(packages)}

    # ─── Ekran Görüntüsü ──────────────────────────────────────────

    @app.post("/api/screenshot")
    async def api_screenshot(req: dict = None):
        """Ekran görüntüsü al."""
        serial = (req or {}).get("serial")
        if not serial:
            serials = pm.get_online_serials()
            if not serials:
                return JSONResponse({"error": "Online cihaz yok"}, 400)
            serial = serials[0]
        result = adb.screenshot(serial)
        db.log_task("screenshot", serial, "success" if result["success"] else "failed", result)
        return result

    @app.post("/api/screenshot-batch")
    async def api_screenshot_batch(request: dict = None):
        """Toplu ekran görüntüsü."""
        serials = (request or {}).get("serials") or pm.get_online_serials()
        results = runner.screenshot_batch(adb, serials)
        return {"results": results}

    @app.get("/api/screenshots")
    async def api_screenshots_list():
        """Alınan ekran görüntülerini listele."""
        ss_dir = cfg.SCREENSHOTS_DIR
        files = sorted(ss_dir.glob("*.png"), key=lambda f: f.stat().st_mtime, reverse=True)
        return {"screenshots": [
            {"filename": f.name, "path": str(f), "size": f.stat().st_size,
             "date": datetime.fromtimestamp(f.stat().st_mtime).isoformat()}
            for f in files[:50]
        ]}

    @app.get("/api/screenshots/{filename}")
    async def api_screenshot_file(filename: str):
        """Ekran görüntüsü dosyasını sun."""
        fp = cfg.SCREENSHOTS_DIR / filename
        if fp.exists():
            return FileResponse(fp)
        return JSONResponse({"error": "Bulunamadı"}, 404)

    # ─── Ekran Kaydı ──────────────────────────────────────────────

    @app.post("/api/record")
    async def api_record(request: dict = None):
        """Ekran kaydı başlat."""
        req = request or {}
        serial = req.get("serial")
        duration = req.get("duration", 10)
        if not serial:
            serials = pm.get_online_serials()
            if not serials:
                return JSONResponse({"error": "Online cihaz yok"}, 400)
            serial = serials[0]
        result = adb.start_recording(serial, duration)
        db.log_task("record", serial, "success" if result["success"] else "failed", result)
        return result

    # ─── Uygulama Kontrolü ────────────────────────────────────────

    @app.post("/api/app/start")
    async def api_start_app(request: dict):
        """Uygulama başlat."""
        serial = request.get("serial")
        package = request.get("package", "")
        activity = request.get("activity")
        return adb.start_app(package, activity, serial)

    @app.post("/api/app/start-batch")
    async def api_start_app_batch(request: dict):
        """Toplu uygulama başlatma."""
        package = request.get("package", "")
        serials = request.get("serials") or pm.get_online_serials()
        results = runner.start_app_batch(adb, package, serials)
        return {"results": results}

    @app.post("/api/app/stop")
    async def api_stop_app(request: dict):
        """Uygulamayı durdur."""
        serial = request.get("serial")
        package = request.get("package", "")
        return adb.stop_app(package, serial)

    @app.post("/api/app/quick/{app_name}")
    async def api_quick_app(app_name: str, request: dict = None):
        """Hızlı uygulama açma (youtube, instagram, whatsapp)."""
        serial = (request or {}).get("serial")
        apps = {
            "youtube": adb.open_youtube,
            "instagram": adb.open_instagram,
            "whatsapp": adb.open_whatsapp,
        }
        fn = apps.get(app_name.lower())
        if not fn:
            return JSONResponse({"error": f"Bilinmeyen uygulama: {app_name}"}, 400)
        return fn(serial)

    # ─── Sistem ────────────────────────────────────────────────────

    @app.post("/api/system/reboot")
    async def api_reboot(request: dict = None):
        """Yeniden başlat."""
        serial = (request or {}).get("serial")
        return adb.reboot(serial)

    @app.post("/api/system/reboot-batch")
    async def api_reboot_batch(request: dict = None):
        """Toplu yeniden başlatma."""
        serials = (request or {}).get("serials") or pm.get_online_serials()
        results = runner.reboot_batch(adb, serials)
        return {"results": results}

    @app.post("/api/system/scrcpy")
    async def api_scrcpy(request: dict = None):
        """scrcpy başlat."""
        req = request or {}
        serial = req.get("serial")
        max_size = req.get("max_size", 1024)
        no_audio = req.get("no_audio", False)
        opts = {}
        if max_size:
            opts["max_size"] = max_size
        if no_audio:
            opts["no_audio"] = True
        return adb.start_scrcpy(serial, **opts)

    @app.post("/api/system/connect")
    async def api_connect_tcp(request: dict):
        """TCP/IP ile bağlan."""
        ip = request.get("ip", "")
        port = request.get("port", 5555)
        result = adb.connect_tcpip(ip, port)
        if result["success"]:
            time.sleep(1)
            pm.scan()
        return result

    # ─── Dosya ─────────────────────────────────────────────────────

    @app.post("/api/file/push")
    async def api_file_push(request: dict):
        """Telefona dosya gönder."""
        serial = request.get("serial", "")
        local_path = request.get("local_path", "")
        remote_path = request.get("remote_path", "")
        return adb.push_file(local_path, remote_path, serial)

    @app.post("/api/file/pull")
    async def api_file_pull(request: dict):
        """Telefondan dosya al."""
        serial = request.get("serial", "")
        remote_path = request.get("remote_path", "")
        local_path = request.get("local_path", "")
        return adb.pull_file(remote_path, local_path, serial)

    # ─── Görev Log'ları ───────────────────────────────────────────

    @app.get("/api/logs/tasks")
    async def api_task_logs(limit: int = 50):
        """Görev log'larını getir."""
        return {"tasks": db.get_recent_tasks(limit)}

    @app.get("/api/logs/device/{serial}")
    async def api_device_logs(serial: str, limit: int = 20):
        """Cihaz durum geçmişi."""
        return {"history": db.get_device_history(serial, limit)}

    # ─── WebSocket (Canlı İzleme) ──────────────────────────────────

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await ws.accept()
        ws_clients.add(ws)
        logger.info(f"WebSocket bağlandı ({len(ws_clients)} bağlı)")

        # İlk durumu gönder
        try:
            await ws.send_json({
                "type": "init",
                "data": pm.summary()
            })
        except:
            pass

        try:
            while True:
                # Ping-pong
                data = await ws.receive_text()
                if data == "ping":
                    await ws.send_text("pong")
                elif data == "refresh":
                    pm.scan()
                    await ws.send_json({
                        "type": "update",
                        "data": pm.summary()
                    })
        except WebSocketDisconnect:
            pass
        finally:
            ws_clients.discard(ws)

    # Durum değişikliği callback — tüm WebSocket'lere gönder
    def broadcast_update(phones: list[dict]):
        data = pm.summary()
        dead = set()
        for ws in ws_clients:
            try:
                asyncio.run_coroutine_threadsafe(
                    ws.send_json({"type": "update", "data": data}),
                    loop
                )
            except Exception:
                dead.add(ws)
        ws_clients.difference_update(dead)

    pm.on_change(broadcast_update)

    # ─── Statik Dosyalar (Web Panel) ───────────────────────────────

    web_dir = cfg.BASE_DIR / "web"
    if web_dir.exists():
        @app.get("/")
        async def root():
            return FileResponse(web_dir / "index.html")

        app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

    # ─── APK Upload ────────────────────────────────────────────────

    @app.post("/api/upload-apk")
    async def api_upload_apk(file: UploadFile = File(...)):
        """APK dosyası yükle."""
        apk_dir = cfg.APK_DIR
        apk_dir.mkdir(parents=True, exist_ok=True)
        save_path = apk_dir / file.filename
        content = await file.read()
        save_path.write_bytes(content)
        return {
            "success": True,
            "filename": file.filename,
            "path": str(save_path),
            "size": len(content)
        }

    @app.get("/api/apk-list")
    async def api_apk_list():
        """Yüklenen APK dosyalarını listele."""
        apk_dir = cfg.APK_DIR
        if not apk_dir.exists():
            return {"apks": []}
        apks = sorted(apk_dir.glob("*.apk"), key=lambda f: f.stat().st_mtime, reverse=True)
        return {"apks": [
            {"filename": f.name, "path": str(f), "size": f.stat().st_size,
             "date": datetime.fromtimestamp(f.stat().st_mtime).isoformat()}
            for f in apks
        ]}

    @app.delete("/api/apk/{filename:path}")
    async def api_apk_delete(filename: str):
        """APK dosyasını sil."""
        # Güvenlik: sadece dosya adı, yol içeremez
        if "/" in filename or "\\" in filename or ".." in filename:
            return JSONResponse({"error": "Geçersiz dosya adı"}, 400)
        fp = cfg.APK_DIR / filename
        if not fp.exists():
            return JSONResponse({"error": "APK bulunamadı"}, 404)
        fp.unlink()
        return {"success": True, "filename": filename}

    # ─── Ayna Modu (Mirror) ────────────────────────────────────────

    @app.get("/api/mirror/status")
    async def api_mirror_status():
        """Ayna modu durumu."""
        return mirror.status()

    @app.post("/api/mirror/start")
    async def api_mirror_start(request: dict):
        """Ayna modunu başlat."""
        master = request.get("master")
        if not master:
            online = pm.get_online_serials()
            if not online:
                return {"success": False, "error": "Online cihaz yok"}
            master = online[0]
        slaves = request.get("slaves")
        result = mirror.start(master, slaves)
        if not result["success"]:
            return result  # normal 200, içinde error var
        return result

    @app.post("/api/mirror/stop")
    async def api_mirror_stop():
        """Ayna modunu durdur."""
        return mirror.stop()

    @app.post("/api/mirror/tap")
    async def api_mirror_tap(request: dict):
        """Tüm slave'lere tıkla."""
        x = request.get("x", 0)
        y = request.get("y", 0)
        return mirror.tap(x, y)

    @app.post("/api/mirror/swipe")
    async def api_mirror_swipe(request: dict):
        """Tüm slave'lere kaydır."""
        return mirror.swipe(
            request.get("x1", 0), request.get("y1", 0),
            request.get("x2", 0), request.get("y2", 0),
            request.get("duration", 300)
        )

    @app.post("/api/mirror/key")
    async def api_mirror_key(request: dict):
        """Tüm slave'lere tuş gönder."""
        return mirror.key(request.get("keycode", 0))

    @app.post("/api/mirror/type")
    async def api_mirror_type(request: dict):
        """Tüm slave'lere metin yaz."""
        return mirror.type_text(request.get("text", ""))

    # ─── YouTube Otonom ────────────────────────────────────────────

    @app.post("/api/yt/open")
    async def api_yt_open(request: dict = None):
        """Tüm cihazlarda YouTube aç."""
        serials = (request or {}).get("serials") or pm.get_online_serials()
        return {"results": ytfarm.batch_open(serials)}

    @app.post("/api/yt/search")
    async def api_yt_search(request: dict):
        """Tüm cihazlarda aynı aramayı yap."""
        query = request.get("query", "")
        serials = request.get("serials") or pm.get_online_serials()
        results = {}
        for s in serials:
            bot = ytfarm.get_bot(s)
            bot.open()
            time.sleep(1)
            results[s] = bot.search(query)
        return {"results": results}

    @app.post("/api/yt/engage")
    async def api_yt_engage(request: dict):
        """Toplu etkileşim: ara + izle + beğen + yorum."""
        query = request.get("query", "")
        watch = request.get("watch", 45)
        like = request.get("like", True)
        comment = request.get("comment")
        serials = request.get("serials") or pm.get_online_serials()
        results = ytfarm.batch_engage(serials, query, watch, like, comment)
        return {"results": results, "summary": f"{len(serials)} cihaz etkileşimi tamamlandı"}

    @app.post("/api/yt/watch")
    async def api_yt_watch(request: dict):
        """Tüm cihazlarda aynı videoyu izle."""
        query = request.get("query", "")
        watch = request.get("watch", 60)
        serials = request.get("serials") or pm.get_online_serials()
        results = ytfarm.batch_search_watch(serials, query, watch)
        return {"results": results}

    @app.post("/api/yt/device/{serial}/like")
    async def api_yt_like(serial: str):
        """Tek cihazda beğen."""
        bot = ytfarm.get_bot(serial)
        return bot.like()

    @app.post("/api/yt/device/{serial}/comment")
    async def api_yt_comment(serial: str, request: dict):
        """Tek cihazda yorum yap."""
        bot = ytfarm.get_bot(serial)
        return bot.comment(request.get("text", ""))

    # ─── Test Seans Yönetimi ────────────────────────────────────

    @app.get("/api/sessions/phones")
    async def api_session_phones():
        """Telefon müsaitlik durumu."""
        return session_mgr.get_phone_availability()

    @app.post("/api/sessions/create")
    async def api_session_create(request: dict):
        """Yeni test seansı oluştur (çoklu APK desteği)."""
        customer = request.get("customer", "")
        test_apks = request.get("test_apks")  # [{"app_name","app_package","invite_url"}, ...]
        phone_count = request.get("phone_count", 1)
        duration = request.get("duration_minutes", 30)

        if not customer:
            return JSONResponse({"error": "customer zorunlu"}, 400)
        if not test_apks or len(test_apks) == 0:
            return JSONResponse({"error": "En az bir APK gerekli"}, 400)

        return session_mgr.create_session(
            customer=customer,
            phone_count=phone_count,
            test_apks=test_apks,
            duration_minutes=duration
        )

    @app.post("/api/sessions/{session_id}/start")
    async def api_session_start(session_id: str):
        """Seansı başlat (telefonlara kurulum yap)."""
        session = session_mgr.get_session(session_id)
        if not session:
            return JSONResponse({"error": "Seans bulunamadı"}, 404)

        for apk in session.get("test_apks", []):
            if apk.get("invite_url"):
                psfarm.batch_accept_invite(session["assigned_phones"], apk["invite_url"])

        return session_mgr.start_session(session_id)

    @app.post("/api/sessions/{session_id}/complete")
    async def api_session_complete(session_id: str, request: dict):
        """Seansı tamamla ve rapor üret."""
        session = session_mgr.get_session(session_id)
        if not session:
            return JSONResponse({"error": "Seans bulunamadı"}, 404)

        total_crashes = 0
        for apk in session.get("test_apks", []):
            pkg = apk.get("app_package", "")
            if pkg:
                crashes = psfarm.batch_check_crashes(session["assigned_phones"], pkg)
                for s, r in crashes.items():
                    if r.get("has_crash"):
                        total_crashes += r.get("crash_count", 0)

        return session_mgr.complete_session(
            session_id,
            crashes=total_crashes,
            notes=request.get("notes", "")
        )

    @app.post("/api/sessions/{session_id}/cancel")
    async def api_session_cancel(session_id: str):
        """Seansı iptal et."""
        return session_mgr.cancel_session(session_id)

    @app.get("/api/sessions/{session_id}")
    async def api_session_get(session_id: str):
        """Seans detayı (APK'lar, ödeme durumu dahil)."""
        s = session_mgr.get_session(session_id)
        if not s:
            return JSONResponse({"error": "Seans bulunamadı"}, 404)
        return s

    @app.get("/api/sessions")
    async def api_sessions_list(status: str = None, archived: bool = None):
        """Tüm seansları listele (filtre: status, archived)."""
        return {"sessions": session_mgr.list_sessions(status, archived)}

    @app.get("/api/reports")
    async def api_reports():
        """Tüm test raporlarını listele."""
        return {"reports": session_mgr.get_all_reports()}

    # ─── APK Test Durumu ─────────────────────────────────────

    @app.post("/api/sessions/{session_id}/apk/{apk_id}/status")
    async def api_apk_test_status(session_id: str, apk_id: str, request: dict):
        """APK test durumunu güncelle."""
        return session_mgr.update_apk_test_status(
            session_id, apk_id, request.get("status", "pending")
        )

    # ─── Ödeme İşlemleri ─────────────────────────────────────

    @app.post("/api/sessions/{session_id}/apk/{apk_id}/payment")
    async def api_apk_payment(session_id: str, apk_id: str, request: dict):
        """APK ödeme durumunu güncelle (pending/paid/cancelled)."""
        return session_mgr.update_payment(
            session_id, apk_id,
            status=request.get("status", "pending"),
            amount=float(request.get("amount", 0))
        )

    # ─── Arşiv İşlemleri ─────────────────────────────────────

    @app.post("/api/sessions/{session_id}/apk/{apk_id}/archive")
    async def api_apk_archive(session_id: str, apk_id: str):
        """APK'yı arşive taşı."""
        return session_mgr.archive_apk(session_id, apk_id)

    @app.post("/api/sessions/{session_id}/apk/{apk_id}/unarchive")
    async def api_apk_unarchive(session_id: str, apk_id: str):
        """APK'yı arşivden çıkar."""
        return session_mgr.unarchive_apk(session_id, apk_id)

    # ─── Rapor Gönderimi ─────────────────────────────────────

    @app.post("/api/sessions/{session_id}/apk/{apk_id}/report-sent")
    async def api_apk_report_sent(session_id: str, apk_id: str):
        """Müşteriye rapor gönderildi olarak işaretle."""
        return session_mgr.mark_report_sent(session_id, apk_id)

    # ─── Müşteri Özeti ───────────────────────────────────────

    @app.get("/api/customers/summary")
    async def api_customers_summary():
        """Tüm müşterilerin ödeme/test özeti."""
        return session_mgr.customer_summary()

    # ─── Play Store İşlemleri ────────────────────────────────────

    @app.post("/api/playstore/invite")
    async def api_ps_invite(request: dict):
        """Test davetini telefonlara gönder."""
        invite_url = request.get("invite_url", "")
        serials = request.get("serials") or pm.get_online_serials()
        results = psfarm.batch_accept_invite(serials, invite_url)
        return {"results": results}

    @app.post("/api/playstore/crash/{serial}")
    async def api_ps_crash(serial: str, request: dict = None):
        """Tek cihazda crash log'u al."""
        package = (request or {}).get("package", "")
        if not package:
            return JSONResponse({"error": "package zorunlu"}, 400)
        bot = psfarm.get_bot(serial)
        return bot.get_crash_log(package)

    @app.post("/api/playstore/crash-batch")
    async def api_ps_crash_batch(request: dict):
        """Tüm cihazlarda crash kontrolü."""
        package = request.get("package", "")
        serials = request.get("serials") or pm.get_online_serials()
        return {"results": psfarm.batch_check_crashes(serials, package)}

    @app.post("/api/playstore/start-test")
    async def api_ps_start_test(request: dict):
        """Tüm cihazlarda test başlat."""
        package = request.get("package", "")
        serials = request.get("serials") or pm.get_online_serials()
        return {"results": psfarm.batch_start_test(serials, package)}

    # ─── Toplu YouTube Kanal ────────────────────────────────────

    @app.post("/api/batch/yt-channel")
    async def api_batch_yt_channel(request: dict):
        """Tüm cihazlarda kanal ziyaret + izle + beğen (tek seferlik)."""
        channel_url = request.get("channel_url", "")
        watch = request.get("watch_seconds", 30)
        like = request.get("like", True)
        serials = request.get("serials") or pm.get_online_serials()
        if not channel_url:
            return JSONResponse({"error": "channel_url zorunlu"}, 400)
        if not serials:
            return JSONResponse({"error": "Online cihaz yok"}, 400)
        results = ytfarm.batch_channel_watch(serials, channel_url, watch, like)
        return {"results": results}

    # ─── Toplu Instagram ────────────────────────────────────────

    @app.post("/api/batch/ig-profile")
    async def api_batch_ig_profile(request: dict):
        """Tüm cihazlarda Instagram profil ziyaret + beğen (tek seferlik)."""
        profile_url = request.get("profile_url", "")
        watch = request.get("watch_seconds", 20)
        like = request.get("like", True)
        serials = request.get("serials") or pm.get_online_serials()
        if not profile_url:
            return JSONResponse({"error": "profile_url zorunlu"}, 400)
        if not serials:
            return JSONResponse({"error": "Online cihaz yok"}, 400)
        results = igfarm.batch_visit(serials, profile_url, watch, like)
        return {"results": results}

    # ─── Toplu APK ──────────────────────────────────────────────

    @app.post("/api/batch/apk/install")
    async def api_batch_apk_install(request: dict):
        """Toplu APK kur."""
        apk_path = request.get("apk_path", "")
        serials = request.get("serials") or pm.get_online_serials()
        if not apk_path:
            return JSONResponse({"error": "apk_path zorunlu"}, 400)
        if not serials:
            return JSONResponse({"error": "Online cihaz yok"}, 400)
        return {"results": runner.apk_install_batch(adb, apk_path, serials)}

    @app.post("/api/batch/apk/uninstall")
    async def api_batch_apk_uninstall(request: dict):
        """Toplu APK sil."""
        package = request.get("package", "")
        serials = request.get("serials") or pm.get_online_serials()
        if not package:
            return JSONResponse({"error": "package zorunlu"}, 400)
        if not serials:
            return JSONResponse({"error": "Online cihaz yok"}, 400)
        return {"results": runner.apk_uninstall_batch(adb, package, serials)}

    # ─── Otonom Görevler ────────────────────────────────────────

    @app.get("/api/batch/tasks")
    async def api_batch_tasks_list():
        """Zamanlanmış otonom görevleri listele."""
        return {"tasks": scheduler.list_tasks()}

    @app.post("/api/batch/tasks")
    async def api_batch_tasks_create(request: dict):
        """Yeni otonom görev oluştur."""
        task_type = request.get("task_type", "")
        name = request.get("name", "")
        config = request.get("config", {})
        mode = request.get("mode", "interval")
        interval_minutes = request.get("interval_minutes", 1)
        schedule_times = request.get("schedule_times", [])

        if not task_type or not name:
            return JSONResponse({"error": "task_type ve name zorunlu"}, 400)
        if mode == "interval" and int(interval_minutes) < 1:
            return JSONResponse({"error": "interval_minutes en az 1 olmalı"}, 400)
        if mode == "daily" and not schedule_times:
            return JSONResponse({"error": "schedule_times gerekli"}, 400)

        return scheduler.add_task(
            task_type=task_type,
            name=name,
            config=config,
            mode=mode,
            interval_minutes=int(interval_minutes),
            schedule_times=schedule_times
        )

    @app.post("/api/batch/tasks/{task_id}/toggle")
    async def api_batch_tasks_toggle(task_id: str, request: dict):
        """Görevi aç/kapat."""
        return scheduler.set_enabled(task_id, request.get("enabled", False))

    @app.post("/api/batch/tasks/{task_id}/run-now")
    async def api_batch_tasks_run_now(task_id: str):
        """Görevi hemen çalıştır."""
        return scheduler.run_now(task_id)

    @app.delete("/api/batch/tasks/{task_id}")
    async def api_batch_tasks_delete(task_id: str):
        """Görevi sil."""
        return scheduler.remove_task(task_id)

    # ─── Kazanç Hesaplayıcı ────────────────────────────────────

    @app.get("/api/earnings")
    async def api_earnings(days: int = 30):
        """Görev loglarından kazanç tahmini."""
        return earnings.compute(days)

    @app.get("/api/earnings/rates")
    async def api_earnings_rates():
        """Mevcut tarifeler."""
        return {"rates": earnings.get_rates()}

    @app.post("/api/earnings/rates")
    async def api_earnings_save_rates(request: dict):
        """Tarifeleri güncelle."""
        return earnings.save_rates(request.get("rates", {}))

    # ─── Anti-Ban ──────────────────────────────────────────────

    @app.get("/api/antiban")
    async def api_antiban_get():
        """Anti-ban ayarları."""
        return {"antiban": antiban.get_settings()}

    @app.post("/api/antiban")
    async def api_antiban_set(request: dict):
        """Anti-ban ayarlarını güncelle."""
        return antiban.save_settings(
            request.get("min_delay", cfg.ANTIBAN_MIN_DELAY),
            request.get("max_delay", cfg.ANTIBAN_MAX_DELAY)
        )

    # ─── Cihaz Sağlık ──────────────────────────────────────────

    @app.get("/api/health/settings")
    async def api_health_get():
        """Sağlık uyarı eşikleri."""
        return {"health": health.get_settings()}

    @app.post("/api/health/settings")
    async def api_health_set(request: dict):
        """Sağlık eşiklerini güncelle."""
        return health.save_settings(
            request.get("temp_limit", cfg.HEALTH_TEMP_LIMIT_C),
            request.get("battery_low", cfg.HEALTH_BATTERY_LOW)
        )

    @app.get("/api/health/alerts")
    async def api_health_alerts(limit: int = 50):
        """Son sağlık uyarıları."""
        return {"alerts": health.get_alerts(limit)}

    @app.post("/api/health/check")
    async def api_health_check():
        """Anında sağlık kontrolü yap."""
        alerts = health.check_all()
        for a in alerts:
            health.log_alert(a)
        return {"alerts": alerts, "count": len(alerts)}

    # ─── Telegram ──────────────────────────────────────────────

    @app.get("/api/telegram/config")
    async def api_telegram_get():
        """Telegram bot yapılandırması."""
        return {"telegram": telegram.get_config()}

    @app.post("/api/telegram/config")
    async def api_telegram_set(request: dict):
        """Telegram bot yapılandır."""
        return telegram.configure(
            request.get("token", ""), request.get("chat_id", "")
        )

    @app.post("/api/telegram/test")
    async def api_telegram_test():
        """Test mesajı gönder."""
        return telegram.test()

    # ─── Görev İstatistikleri ──────────────────────────────────

    @app.get("/api/stats/tasks")
    async def api_stats_tasks(days: int = 14):
        """Günlük aktivite + başarı oranı."""
        return db.task_stats(days)

    # ─── Rapor Export (CSV) ────────────────────────────────────

    @app.get("/api/export/tasks.csv")
    async def api_export_tasks_csv(limit: int = 1000):
        """Görev loglarını CSV olarak indir."""
        import io
        import csv
        fields = ["timestamp", "action", "serial", "status", "details", "duration_ms"]
        rows = db.export_task_log(limit)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            r["details"] = json.dumps(r["details"], ensure_ascii=False)
            writer.writerow(r)
        buf.seek(0)
        return Response(
            content=buf.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=tasks.csv"}
        )

    @app.get("/api/export/sessions.csv")
    async def api_export_sessions_csv():
        """Seans/ödeme loglarını CSV olarak indir."""
        import io
        import csv
        fields = ["timestamp", "action", "serial", "status", "details", "duration_ms"]
        rows = db.export_sessions()
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            r["details"] = json.dumps(r["details"], ensure_ascii=False)
            writer.writerow(r)
        buf.seek(0)
        return Response(
            content=buf.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=sessions.csv"}
        )

    @app.get("/api/export/earnings.csv")
    async def api_export_earnings_csv(days: int = 30):
        """Kazanç özetini CSV olarak indir."""
        import io
        import csv
        data = earnings.compute(days)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Tip", "Adet", "Kazanç (TL)"])
        for a in data["by_action"]:
            writer.writerow([a["action"], a["tasks"], round(a["earnings"], 2)])
        buf.seek(0)
        return Response(
            content=buf.getvalue().encode("utf-8-sig"),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=earnings.csv"}
        )

    # ─── Cihaz Grupları ────────────────────────────────────────

    @app.get("/api/groups")
    async def api_groups_list():
        """Cihaz gruplarını listele."""
        return {"groups": db.get_all_device_groups()}

    @app.post("/api/groups")
    async def api_groups_create(request: dict):
        """Yeni cihaz grubu oluştur."""
        import uuid
        gid = uuid.uuid4().hex[:8]
        group = {
            "id": request.get("id", gid),
            "name": request.get("name", ""),
            "serials": request.get("serials", []),
        }
        if not group["name"]:
            return JSONResponse({"error": "name zorunlu"}, 400)
        db.upsert_device_group(group)
        return {"success": True, "group": group}

    @app.delete("/api/groups/{group_id}")
    async def api_groups_delete(group_id: str):
        """Grup sil."""
        db.delete_device_group(group_id)
        return {"success": True}

    # ─── Çoklu Hesap Yönetimi ──────────────────────────────────

    @app.get("/api/accounts")
    async def api_accounts_list():
        """Tüm hesapları listele."""
        return {"accounts": db.get_all_accounts()}

    @app.post("/api/accounts")
    async def api_accounts_create(request: dict):
        """Yeni hesap ekle."""
        import uuid
        acc = {
            "id": request.get("id", uuid.uuid4().hex[:8]),
            "platform": request.get("platform", ""),
            "username": request.get("username", ""),
            "password": request.get("password", ""),
            "serial": request.get("serial", ""),
            "status": request.get("status", "active"),
            "notes": request.get("notes", ""),
        }
        if not acc["platform"] or not acc["username"]:
            return JSONResponse({"error": "platform ve username zorunlu"}, 400)
        db.upsert_account(acc)
        return {"success": True, "account": acc}

    @app.delete("/api/accounts/{account_id}")
    async def api_accounts_delete(account_id: str):
        """Hesap sil."""
        db.delete_account(account_id)
        return {"success": True}

    # ─── Proxy Yönetimi ────────────────────────────────────────

    @app.get("/api/proxies")
    async def api_proxies_list():
        """Tüm proxy'leri listele."""
        return {"proxies": db.get_all_proxies()}

    @app.post("/api/proxies")
    async def api_proxies_create(request: dict):
        """Yeni proxy ekle."""
        import uuid
        proxy = {
            "id": request.get("id", uuid.uuid4().hex[:8]),
            "name": request.get("name", ""),
            "ip": request.get("ip", ""),
            "port": int(request.get("port", 0)),
            "username": request.get("username", ""),
            "password": request.get("password", ""),
            "protocol": request.get("protocol", "http"),
            "assigned_serial": request.get("assigned_serial", ""),
            "status": request.get("status", "active"),
        }
        if not proxy["ip"] or not proxy["port"]:
            return JSONResponse({"error": "ip ve port zorunlu"}, 400)
        db.upsert_proxy(proxy)
        return {"success": True, "proxy": proxy}

    @app.delete("/api/proxies/{proxy_id}")
    async def api_proxies_delete(proxy_id: str):
        """Proxy sil."""
        db.delete_proxy(proxy_id)
        return {"success": True}

    @app.post("/api/proxies/{proxy_id}/apply")
    async def api_proxies_apply(proxy_id: str):
        """Proxyle atanmış cihazda aktif et."""
        proxy = None
        for p in db.get_all_proxies():
            if p["id"] == proxy_id:
                proxy = p
                break
        if not proxy:
            return JSONResponse({"error": "Proxy bulunamadı"}, 404)
        serial = proxy.get("assigned_serial")
        if not serial:
            return {"success": False, "error": "Cihaz atanmamış"}
        return adb.set_proxy(proxy["ip"], proxy["port"], serial)

    @app.post("/api/proxies/clear")
    async def api_proxies_clear(request: dict):
        """Cihazdaki proxy'yi temizle."""
        serial = request.get("serial", "")
        if not serial:
            return JSONResponse({"error": "serial zorunlu"}, 400)
        return adb.clear_proxy(serial)

    # ─── Toplu WhatsApp Mesaj ──────────────────────────────────

    @app.post("/api/batch/wa-message")
    async def api_batch_wa_message(request: dict):
        """Tüm cihazlarda aynı numaraya mesaj gönder."""
        phone = request.get("phone_number", "")
        message = request.get("message", "")
        serials = request.get("serials") or pm.get_online_serials()
        if not phone or not message:
            return JSONResponse({"error": "phone_number ve message zorunlu"}, 400)
        if not serials:
            return JSONResponse({"error": "Online cihaz yok"}, 400)
        results = wafarm.batch_send(serials, phone, message, anti_ban=antiban)
        if serials:
            db.log_task("wa_message", ",".join(serials), "success",
                        {"phone": phone, "ok": sum(1 for r in results.values() if r.get("success"))})
        return {"results": results}

    return app


def main():
    """Sunucuyu başlat."""
    logging.basicConfig(
        level=getattr(logging, cfg.LOG_LEVEL),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )

    # İlk tarama
    logger.info("Cihazlar taranıyor...")
    pm.scan()
    logger.info(pm.summary())

    # Canlı izleme başlat
    pm.start_monitoring(cfg.DEVICE_POLL_INTERVAL)

    # Otonom görev zamanlayıcıyı başlat
    scheduler._executor = scheduler_executor
    scheduler.start()
    logger.info("Otonom görev zamanlayıcı başlatıldı")

    # Cihaz sağlık monitörü
    health.start()
    logger.info("Cihaz sağlık monitörü başlatıldı")

    # Telegram botu — komut işleyicilerini kaydet
    register_telegram_commands()
    telegram.start()
    if telegram.enabled:
        logger.info("Telegram bot başlatıldı")

    app = create_app()
    logger.info(f"PhoneFarm başlatılıyor: http://{cfg.HOST}:{cfg.PORT}")
    uvicorn.run(app, host=cfg.HOST, port=cfg.PORT, log_level="info")


def register_telegram_commands():
    """Telegram komut işleyicilerini kaydet."""
    from phones.phone_manager import PhoneManager

    telegram.on_command("start", lambda a: "🤖 PhoneFarm botu aktif!\n\n"
                       "/devices — cihaz listesi\n"
                       "/tasks — otonom görevler\n"
                       "/run <görev_id> — görevi hemen çalıştır\n"
                       "/stats — istatistikler\n"
                       "/earnings — kazanç özeti\n"
                       "/health — sağlık uyarıları")

    def cmd_devices(args):
        pm2 = PhoneManager(adb)
        pm2.scan()
        lines = ["📱 Cihazlar:"]
        for p in pm2.get_all_phones():
            icon = "🟢" if p.get("online") else "🔴"
            lines.append(f"  {icon} {p['serial']} | {p.get('model','?')} | %{p.get('battery_level','?')}")
        return "\n".join(lines) if len(lines) > 1 else "Cihaz yok"

    def cmd_tasks(args):
        tasks = scheduler.list_tasks()
        if not tasks:
            return "Görev yok"
        lines = ["⏰ Otonom Görevler:"]
        for t in tasks:
            icon = "🟢" if t.get("enabled") else "⚪"
            lines.append(f"  {icon} {t['id']} {t['name']} ({t['task_type']})")
        return "\n".join(lines)

    def cmd_run(args):
        if not args:
            return "Kullanım: /run <görev_id>"
        res = scheduler.run_now(args[0])
        return res.get("message", res.get("error", "Hata"))

    def cmd_stats(args):
        s = db.task_stats(14)
        return (f"📊 İstatistikler (son {s['days']} gün)\n"
                f"  Toplam görev: {s['total']}\n"
                f"  Başarılı: {s['success']} (başarı oranı %{s['success_rate']})\n"
                f"  Başarısız: {s['failed']}")

    def cmd_earnings(args):
        e = earnings.compute(30)
        return f"💰 Son 30 gün kazanç: {e['total_earnings']} TL"

    def cmd_health(args):
        alerts = health.get_alerts(10)
        if not alerts:
            return "🩺 Son sağlık uyarısı yok"
        lines = ["🩺 Son uyarılar:"]
        for a in alerts:
            lines.append(f"  {a['timestamp'][11:16]} {a['serial']}: "
                         f"{a['details'].get('message','')}")
        return "\n".join(lines)

    telegram.on_command("devices", cmd_devices)
    telegram.on_command("tasks", cmd_tasks)
    telegram.on_command("run", cmd_run)
    telegram.on_command("stats", cmd_stats)
    telegram.on_command("earnings", cmd_earnings)
    telegram.on_command("health", cmd_health)


if __name__ == "__main__":
    main()
