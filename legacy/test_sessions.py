"""
Test Seans Yönetimi — müşteri atama, süre takibi, rapor üretimi.
Çoklu APK, ödeme takibi ve arşiv desteği.
"""
import time
import json
import uuid
import threading
from datetime import datetime, timedelta
from typing import Optional
from pathlib import Path
from database.db import Database
import config.settings as cfg

REPORT_DIR = cfg.BASE_DIR / "test_reports"


class TestApk:
    """Bir test APK'sı / uygulama — ödeme ve durum bilgisiyle."""

    def __init__(self, app_name="", app_package="", invite_url="", apk_id=None):
        self.apk_id = apk_id or uuid.uuid4().hex[:8]
        self.app_name = app_name
        self.app_package = app_package
        self.invite_url = invite_url
        self.test_status = "pending"       # pending | running | completed | failed
        self.payment_status = "pending"    # pending | paid | cancelled
        self.paid_amount = 0.0
        self.paid_date: Optional[str] = None
        self.archived = False
        self.report_sent = False
        self.notes = ""

    def to_dict(self) -> dict:
        return {
            "apk_id": self.apk_id,
            "app_name": self.app_name,
            "app_package": self.app_package,
            "invite_url": self.invite_url,
            "test_status": self.test_status,
            "payment_status": self.payment_status,
            "paid_amount": self.paid_amount,
            "paid_date": self.paid_date,
            "archived": self.archived,
            "report_sent": self.report_sent,
            "notes": self.notes,
        }


class TestSession:
    """Tek bir test seansı — birden çok APK içerebilir."""

    def __init__(self, session_id: str, customer: str,
                 test_apks: list[TestApk] = None,
                 assigned_phones: list[str] = None):
        self.session_id = session_id
        self.customer = customer
        self.customer_email = ""
        self.customer_phone = ""
        self.test_apks: list[TestApk] = test_apks or []
        self.assigned_phones = assigned_phones or []
        self.status = "created"            # created | running | completed | cancelled
        self.created_at = datetime.now()
        self.started_at: Optional[datetime] = None
        self.completed_at: Optional[datetime] = None
        self.duration_minutes: int = 30
        self.results: dict[str, dict] = {}
        self.crashes_found: int = 0
        self.screenshots: list[str] = []
        self.report_path: Optional[str] = None
        self.archived = False
        self.notes = ""

    # ─── Geriye uyumluluk (eski tek-APK alanları) ──────────────

    @property
    def app_package(self) -> str:
        return self.test_apks[0].app_package if self.test_apks else ""

    @property
    def app_name(self) -> str:
        return self.test_apks[0].app_name if self.test_apks else ""

    @property
    def invite_url(self) -> str:
        return self.test_apks[0].invite_url if self.test_apks else ""

    # ─── APK Yönetimi ─────────────────────────────────────────

    def add_apk(self, apk: TestApk):
        self.test_apks.append(apk)

    def get_apk(self, apk_id: str) -> Optional[TestApk]:
        for a in self.test_apks:
            if a.apk_id == apk_id:
                return a
        return None

    def remove_apk(self, apk_id: str):
        self.test_apks = [a for a in self.test_apks if a.apk_id != apk_id]

    # ─── Ödeme ─────────────────────────────────────────────────

    def set_payment(self, apk_id: str, status: str, amount: float = 0):
        apk = self.get_apk(apk_id)
        if not apk:
            return False
        apk.payment_status = status
        if status == "paid":
            apk.paid_amount = amount
            apk.paid_date = datetime.now().isoformat()
        return True

    def payment_summary(self) -> dict:
        total = 0.0
        paid = 0.0
        pending = 0
        for a in self.test_apks:
            if a.payment_status == "paid":
                paid += a.paid_amount
            elif a.payment_status == "pending":
                pending += 1
            total += a.paid_amount
        return {
            "total_collected": paid,
            "pending_count": pending,
            "total_apks": len(self.test_apks),
        }

    # ─── Arşiv ─────────────────────────────────────────────────

    def archive_apk(self, apk_id: str) -> bool:
        apk = self.get_apk(apk_id)
        if not apk:
            return False
        apk.archived = True
        return True

    def unarchive_apk(self, apk_id: str) -> bool:
        apk = self.get_apk(apk_id)
        if not apk:
            return False
        apk.archived = False
        return True

    # ─── Serileştirme ──────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "customer": self.customer,
            "customer_email": self.customer_email,
            "customer_phone": self.customer_phone,
            "test_apks": [a.to_dict() for a in self.test_apks],
            "app_package": self.app_package,
            "app_name": self.app_name,
            "assigned_phones": self.assigned_phones,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "duration_minutes": self.duration_minutes,
            "crashes_found": self.crashes_found,
            "screenshots": self.screenshots,
            "archived": self.archived,
            "notes": self.notes,
            "payment": self.payment_summary(),
        }


class SessionManager:
    """Test seanslarını yönetir — çoklu APK, ödeme, arşiv."""

    def __init__(self, db: Database = None):
        self.db = db
        self.sessions: dict[str, TestSession] = {}
        self.phone_assignments: dict[str, str] = {}
        self._lock = threading.Lock()
        self._timeout_check_interval = 30
        self._start_timeout_worker()

    # ─── Seans Oluşturma ───────────────────────────────────────

    def create_session(self, customer: str,
                       phone_count: int = 1,
                       test_apks: list[dict] = None,
                       duration_minutes: int = 30) -> dict:
        """
        Yeni test seansı oluştur.
        test_apks: [{"app_name":"...","app_package":"...","invite_url":"..."}, ...]
        """
        with self._lock:
            from phones.phone_manager import PhoneManager
            from adb.adb_manager import ADBManager
            pm = PhoneManager(ADBManager())
            pm.scan()

            online = pm.get_online_serials()
            available = [s for s in online if s not in self.phone_assignments]

            if len(available) < phone_count:
                return {
                    "success": False,
                    "error": f"Müsait telefon: {len(available)}/{phone_count} gerekli",
                    "available": len(available),
                    "needed": phone_count
                }

            assigned = available[:phone_count]

            # APK listesini oluştur
            apk_list = []
            if test_apks:
                for t in test_apks:
                    apk_list.append(TestApk(
                        app_name=t.get("app_name", ""),
                        app_package=t.get("app_package", ""),
                        invite_url=t.get("invite_url", ""),
                    ))
            else:
                apk_list.append(TestApk())

            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            session_id = f"TST_{ts}_{customer[:8].replace(' ','_')}"

            session = TestSession(
                session_id=session_id,
                customer=customer,
                test_apks=apk_list,
                assigned_phones=assigned,
            )
            session.duration_minutes = duration_minutes

            self.sessions[session_id] = session
            for phone in assigned:
                self.phone_assignments[phone] = session_id

            if self.db:
                self.db.log_task("session_create", ",".join(assigned),
                                 "success",
                                 {"customer": customer,
                                  "apks": [a.app_package for a in apk_list],
                                  "phones": assigned})

            return {"success": True, "session": session.to_dict()}

    def start_session(self, session_id: str) -> dict:
        """Seansı başlat."""
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {"success": False, "error": "Seans bulunamadı"}
            session.status = "running"
            session.started_at = datetime.now()
            return {"success": True, "session": session.to_dict()}

    def complete_session(self, session_id: str,
                         crashes: int = 0,
                         screenshots: list[str] = None,
                         notes: str = "") -> dict:
        """Seansı tamamla, rapor üret."""
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {"success": False, "error": "Seans bulunamadı"}

            session.status = "completed"
            session.completed_at = datetime.now()
            session.crashes_found = crashes
            if screenshots:
                session.screenshots = screenshots

            # Tüm APK'ları completed yap
            for apk in session.test_apks:
                if apk.test_status == "running":
                    apk.test_status = "completed"

            for phone in session.assigned_phones:
                self.phone_assignments.pop(phone, None)

            report = self._generate_report(session, notes)
            session.report_path = report.get("path")

            if self.db:
                self.db.log_task("session_complete", ",".join(session.assigned_phones),
                                 "success",
                                 {"crashes": crashes, "duration": session.duration_minutes})

            return {"success": True, "session": session.to_dict(), "report": report}

    def cancel_session(self, session_id: str) -> dict:
        """Seansı iptal et."""
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {"success": False, "error": "Seans bulunamadı"}
            session.status = "cancelled"
            for phone in session.assigned_phones:
                self.phone_assignments.pop(phone, None)
            return {"success": True, "session": session.to_dict()}

    # ─── APK İşlemleri ─────────────────────────────────────────

    def update_apk_test_status(self, session_id: str, apk_id: str, status: str) -> dict:
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {"success": False, "error": "Seans bulunamadı"}
            apk = session.get_apk(apk_id)
            if not apk:
                return {"success": False, "error": "APK bulunamadı"}
            apk.test_status = status
            return {"success": True, "apk": apk.to_dict()}

    def update_payment(self, session_id: str, apk_id: str,
                       status: str, amount: float = 0) -> dict:
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {"success": False, "error": "Seans bulunamadı"}
            ok = session.set_payment(apk_id, status, amount)
            if not ok:
                return {"success": False, "error": "APK bulunamadı"}
            if self.db:
                self.db.log_task("payment_update", session_id, "success",
                                 {"apk_id": apk_id, "status": status, "amount": amount})
            return {"success": True, "apk": session.get_apk(apk_id).to_dict()}

    def archive_apk(self, session_id: str, apk_id: str) -> dict:
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {"success": False, "error": "Seans bulunamadı"}
            ok = session.archive_apk(apk_id)
            if not ok:
                return {"success": False, "error": "APK bulunamadı"}
            return {"success": True, "apk": session.get_apk(apk_id).to_dict()}

    def unarchive_apk(self, session_id: str, apk_id: str) -> dict:
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {"success": False, "error": "Seans bulunamadı"}
            ok = session.unarchive_apk(apk_id)
            if not ok:
                return {"success": False, "error": "APK bulunamadı"}
            return {"success": True, "apk": session.get_apk(apk_id).to_dict()}

    def mark_report_sent(self, session_id: str, apk_id: str) -> dict:
        with self._lock:
            session = self.sessions.get(session_id)
            if not session:
                return {"success": False, "error": "Seans bulunamadı"}
            apk = session.get_apk(apk_id)
            if not apk:
                return {"success": False, "error": "APK bulunamadı"}
            apk.report_sent = True
            return {"success": True, "apk": apk.to_dict()}

    # ─── Sorgular ──────────────────────────────────────────────

    def get_session(self, session_id: str) -> dict:
        session = self.sessions.get(session_id)
        if not session:
            return None
        d = session.to_dict()
        if session.started_at and session.status == "running":
            elapsed = (datetime.now() - session.started_at).total_seconds() / 60
            d["elapsed_minutes"] = round(elapsed, 1)
        return d

    def list_sessions(self, status: str = None, archived: bool = None) -> list[dict]:
        sessions = list(self.sessions.values())
        if status:
            sessions = [s for s in sessions if s.status == status]
        if archived is not None:
            sessions = [s for s in sessions if s.archived == archived]
        return [s.to_dict() for s in sessions]

    # ─── Müşteri Özeti ─────────────────────────────────────────

    def customer_summary(self) -> dict:
        """Tüm müşterilerin özet istatistikleri — ödeme, durum, APK sayıları."""
        customers: dict[str, dict] = {}
        for session in self.sessions.values():
            name = session.customer
            if name not in customers:
                customers[name] = {
                    "customer": name,
                    "session_count": 0,
                    "total_apks": 0,
                    "paid_apks": 0,
                    "pending_payment": 0,
                    "total_paid": 0.0,
                    "completed_apks": 0,
                    "archived_apks": 0,
                    "report_sent": 0,
                }
            c = customers[name]
            c["session_count"] += 1
            for apk in session.test_apks:
                c["total_apks"] += 1
                if apk.payment_status == "paid":
                    c["paid_apks"] += 1
                    c["total_paid"] += apk.paid_amount
                elif apk.payment_status == "pending":
                    c["pending_payment"] += 1
                if apk.test_status == "completed":
                    c["completed_apks"] += 1
                if apk.archived:
                    c["archived_apks"] += 1
                if apk.report_sent:
                    c["report_sent"] += 1

        return {
            "customers": sorted(customers.values(), key=lambda x: x["total_apks"], reverse=True),
            "total_customers": len(customers),
            "total_revenue": sum(c["total_paid"] for c in customers.values()),
            "total_apks_all": sum(c["total_apks"] for c in customers.values()),
        }

    def get_phone_availability(self) -> dict:
        """Hangi telefonlar boşta/meşgul."""
        from phones.phone_manager import PhoneManager
        from adb.adb_manager import ADBManager
        pm = PhoneManager(ADBManager())
        pm.scan()

        all_phones = pm.get_all_phones()
        result = {"total": len(all_phones), "available": [], "busy": []}

        for p in all_phones:
            serial = p["serial"]
            if serial in self.phone_assignments:
                session = self.sessions.get(self.phone_assignments[serial])
                result["busy"].append({
                    "serial": serial,
                    "model": p.get("model", "?"),
                    "battery": p.get("battery_level", 0),
                    "customer": session.customer if session else "?",
                    "session_id": self.phone_assignments[serial]
                })
            else:
                result["available"].append({
                    "serial": serial,
                    "model": p.get("model", "?"),
                    "battery": p.get("battery_level", 0),
                })

        result["available_count"] = len(result["available"])
        result["busy_count"] = len(result["busy"])
        return result

    # ─── Rapor ─────────────────────────────────────────────────

    def _generate_report(self, session: TestSession, notes: str = "") -> dict:
        """Test raporu oluştur (JSON + TXT)."""
        REPORT_DIR.mkdir(parents=True, exist_ok=True)

        elapsed = None
        if session.started_at and session.completed_at:
            elapsed = (session.completed_at - session.started_at).total_seconds() / 60

        apk_summary = [a.to_dict() for a in session.test_apks]

        report = {
            "session_id": session.session_id,
            "customer": session.customer,
            "apks": apk_summary,
            "generated_at": datetime.now().isoformat(),
            "summary": {
                "phones_used": len(session.assigned_phones),
                "phones": session.assigned_phones,
                "duration_minutes": round(elapsed, 1) if elapsed else session.duration_minutes,
                "crashes_found": session.crashes_found,
                "screenshots_taken": len(session.screenshots),
                "status": "completed",
                "notes": notes,
            },
            "payment": session.payment_summary(),
            "test_results": session.results,
        }

        json_path = REPORT_DIR / f"{session.session_id}_report.json"
        json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False),
                             encoding="utf-8")

        apk_lines = "\n".join(
            f"  • {a.app_name or a.app_package} — {a.test_status} — {a.payment_status}"
            for a in session.test_apks
        )
        txt_path = REPORT_DIR / f"{session.session_id}_summary.txt"
        txt = f"""Test Raporu
═══════════════════════════════════════
Müşteri:     {session.customer}
APK'lar:
{apk_lines or '  (yok)'}
Cihaz Sayısı: {len(session.assigned_phones)}
Süre:        {round(elapsed, 1) if elapsed else session.duration_minutes} dk
Crash:       {session.crashes_found} adet
Ödeme:       Toplanan: {session.payment_summary()['total_collected']} TL | Bekleyen: {session.payment_summary()['pending_count']} adet
Notlar:      {notes or 'Yok'}
═══════════════════════════════════════
"""
        txt_path.write_text(txt, encoding="utf-8")

        return {
            "path": str(json_path),
            "txt_path": str(txt_path),
            "summary": txt
        }

    # ─── Süre Aşımı ──────────────────────────────────────────────

    def _start_timeout_worker(self):
        def _check():
            while True:
                time.sleep(self._timeout_check_interval)
                try:
                    self._auto_timeout_expired()
                except Exception:
                    pass
        t = threading.Thread(target=_check, daemon=True)
        t.start()

    def _auto_timeout_expired(self):
        now = datetime.now()
        with self._lock:
            for session in list(self.sessions.values()):
                if session.status != "running" or not session.started_at:
                    continue
                elapsed = (now - session.started_at).total_seconds() / 60
                if elapsed >= session.duration_minutes:
                    session.status = "completed"
                    session.completed_at = now
                    for phone in session.assigned_phones:
                        self.phone_assignments.pop(phone, None)
                    for apk in session.test_apks:
                        if apk.test_status == "running":
                            apk.test_status = "completed"
                    report = self._generate_report(session, "Süre aşımı - otomatik tamamlandı")
                    session.report_path = report.get("path")
                    if self.db:
                        self.db.log_task("session_timeout", ",".join(session.assigned_phones),
                                         "success", {"duration_minutes": session.duration_minutes})

    def get_all_reports(self) -> list[dict]:
        """Tüm raporları listele."""
        if not REPORT_DIR.exists():
            return []
        reports = []
        for f in sorted(REPORT_DIR.glob("*.json"), reverse=True):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                reports.append({
                    "session_id": data.get("session_id", f.stem),
                    "customer": data.get("customer", "?"),
                    "app": data.get("app_package", "?"),
                    "date": data.get("generated_at", ""),
                    "crashes": data.get("summary", {}).get("crashes_found", 0),
                    "path": str(f),
                })
            except:
                pass
        return reports[:50]
