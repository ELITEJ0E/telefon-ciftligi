"""The dashboard's web server.

Endpoints are plain functions, not async: FastAPI runs them in worker threads,
so one slow phone cannot freeze the dashboard.
"""
import io
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import config.settings as cfg
from adb.adb_manager import ADBManager, AdbError
from automation import channels
from automation.runner import Runner, next_run
from automation.steps import Step
from database.store import Store
from phones.phone_manager import PhoneManager

LOCAL_HOSTS = ["127.0.0.1", "localhost"]


class Action(BaseModel):
    phones: list[str] = Field(min_length=1)
    step: Step


class Address(BaseModel):
    address: str


class Pairing(Address):
    code: str


class Name(BaseModel):
    name: str = Field(max_length=60)


class Schedule(BaseModel):
    type: Literal["manual", "interval", "daily"] = "manual"
    minutes: int = Field(default=60, ge=1, le=10080)
    time: str = Field(default="09:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Automation(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    steps: list[Step] = Field(min_length=1, max_length=500)
    phones: list[str] = []
    channels: list[str] = Field(default=[], max_length=500)
    schedule: Schedule = Schedule()
    enabled: bool = True


class Enabled(BaseModel):
    enabled: bool


def create_app(host: str = "127.0.0.1") -> FastAPI:
    cfg.ensure_folders()
    adb = ADBManager()
    store = Store(cfg.DATABASE_PATH)
    phones = PhoneManager(adb, store)
    runner = Runner(adb, phones, store)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        phones.start()
        runner.start()
        yield
        runner.stop()
        phones.stop()

    app = FastAPI(title="PhoneFarm", version="3.0.0", lifespan=lifespan)

    # Without these two checks, any website open in the browser could control the phones.
    if host in LOCAL_HOSTS:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Requests from other websites are blocked."}, 403)
        return await call_next(request)

    @app.exception_handler(AdbError)
    async def adb_error(_: Request, e: AdbError):
        return JSONResponse({"detail": str(e)}, 400)

    # ─── Phones ───────────────────────────────────────────────

    @app.get("/api/state")
    def state():
        return {"phones": phones.all(), "running": runner.running(), "error": phones.error}

    @app.post("/api/scan")
    def scan():
        phones.scan()
        return state()

    @app.post("/api/act")
    def act(body: Action):
        return {"results": runner.act(body.phones, body.step)}

    @app.get("/api/phones/{phone_id}/screen")
    def screen(phone_id: str, width: int = 480):
        image = Image.open(io.BytesIO(adb.screen_png(phones.ready(phone_id)["serial"]))).convert("RGB")
        width = max(120, min(width, 1440))
        image.thumbnail((width, width * 4) if image.width <= image.height else (width * 4, width))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=80)
        return Response(out.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/phones/{phone_id}/apps")
    def installed_apps(phone_id: str):
        return {"apps": adb.apps(phones.ready(phone_id)["serial"])}

    @app.put("/api/phones/{phone_id}/name")
    def rename(phone_id: str, body: Name):
        store.rename(phones.get(phone_id)["id"], body.name.strip())
        return {"ok": True}

    @app.post("/api/phones/{phone_id}/wifi")
    def to_wifi(phone_id: str):
        address = adb.switch_to_wifi(phones.ready(phone_id)["serial"])
        phones.scan()
        return {"address": address}

    @app.delete("/api/phones/{phone_id}")
    def remove(phone_id: str):
        """Disconnect a Wi-Fi phone, or clear a disconnected one from the list."""
        phone = phones.get(phone_id)
        if phone["status"] != "disconnected":
            if not phone["wifi"]:
                raise AdbError("Unplug the USB cable to disconnect this phone.")
            for serial in phone["serials"]:
                adb.disconnect(serial)
        phones.forget(phone_id)
        phones.scan()
        phones.forget(phone_id)
        return {"ok": True}

    # ─── Connecting over Wi-Fi ────────────────────────────────

    @app.get("/api/discover")
    def discover():
        return {"found": adb.discover()}

    @app.post("/api/connect")
    def connect(body: Address):
        address = adb.connect(body.address)
        phones.scan()
        return {"address": address}

    @app.post("/api/pair")
    def pair(body: Pairing):
        """Pair, then connect too if the phone announces its connection address."""
        adb.pair(body.address, body.code.strip().replace(" ", ""))
        ip = body.address.strip().rsplit(":", 1)[0]
        for service in adb.discover():
            if service["kind"] == "connect" and service["address"].rsplit(":", 1)[0] == ip:
                try:
                    adb.connect(service["address"])
                    phones.scan()
                    return {"connected": True}
                except AdbError:
                    break
        return {"connected": False}

    # ─── APK files and screenshots ────────────────────────────

    def files(folder: Path, pattern: str) -> list[dict]:
        found = sorted(folder.glob(pattern), key=lambda f: f.stat().st_mtime, reverse=True)
        return [{"name": f.name, "size": f.stat().st_size, "time": f.stat().st_mtime} for f in found]

    def stored(folder: Path, name: str) -> Path:
        path = folder / Path(name).name
        if path.name != name or not path.is_file():
            raise HTTPException(404, "That file no longer exists.")
        return path

    @app.get("/api/apks")
    def apks():
        return {"files": files(cfg.APK_DIR, "*.apk")}

    @app.post("/api/apks")
    def add_apk(file: UploadFile):
        name = Path((file.filename or "").replace("\\", "/")).name
        if not name.lower().endswith(".apk") or any(c in name for c in '<>:"|?*'):
            raise HTTPException(400, "Choose a file ending in .apk")
        if file.file.read(2) != b"PK":
            raise HTTPException(400, "That file is not a valid APK.")
        file.file.seek(0)
        with open(cfg.APK_DIR / name, "wb") as out:
            shutil.copyfileobj(file.file, out)
        return {"name": name}

    @app.delete("/api/apks/{name}")
    def delete_apk(name: str):
        stored(cfg.APK_DIR, name).unlink()
        return {"ok": True}

    @app.get("/api/screenshots")
    def screenshots():
        return {"files": files(cfg.SCREENSHOTS_DIR, "*.png")[:60]}

    @app.get("/api/screenshots/{name}")
    def screenshot(name: str):
        return FileResponse(stored(cfg.SCREENSHOTS_DIR, name))

    @app.delete("/api/screenshots/{name}")
    def delete_screenshot(name: str):
        stored(cfg.SCREENSHOTS_DIR, name).unlink()
        return {"ok": True}

    # ─── Automations ──────────────────────────────────────────

    def find(automation_id: str) -> dict:
        found = store.automation(automation_id)
        if not found:
            raise HTTPException(404, "That automation no longer exists.")
        return found

    @app.get("/api/automations")
    def automations():
        return {"automations": store.automations()}

    @app.post("/api/automations")
    def save(body: Automation):
        if body.id:
            find(body.id)
        data = body.model_dump()
        data["channels"] = channels.check(body.channels, [s.type for s in body.steps], body.phones)
        data["steps"] = [s.model_dump(exclude_defaults=True) | {"type": s.type} for s in body.steps]
        data["next_run"] = next_run(data["schedule"]) if body.enabled else None
        return {"id": store.save_automation(data)}

    @app.put("/api/automations/{automation_id}/enabled")
    def enable(automation_id: str, body: Enabled):
        a = find(automation_id)
        store.set_enabled(automation_id, body.enabled, next_run(a["schedule"]) if body.enabled else None)
        return {"ok": True}

    @app.post("/api/automations/{automation_id}/run")
    def run(automation_id: str):
        return {"phones": runner.run(find(automation_id))}

    @app.post("/api/automations/{automation_id}/stop")
    def stop(automation_id: str):
        runner.cancel(automation_id)
        return {"ok": True}

    @app.delete("/api/automations/{automation_id}")
    def delete(automation_id: str):
        runner.cancel(automation_id)
        store.delete_automation(automation_id)
        return {"ok": True}

    @app.get("/api/activity")
    def activity():
        return {"activity": store.activity()}

    # ─── Pages ────────────────────────────────────────────────

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(cfg.WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=cfg.WEB_DIR), name="static")
    return app
