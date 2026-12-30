"""
Batch Task Runner — toplu işlem motoru.
Ders 4, 9, 10: Çoklu cihazda eşzamanlı işlemler.
"""
import concurrent.futures
import time
import logging
from typing import Callable
from database.db import Database

logger = logging.getLogger(__name__)


class BatchTaskRunner:
    """Toplu görev çalıştırıcı. Thread pool ile paralel işlem."""

    def __init__(self, db: Database = None, max_workers: int = 10):
        self.db = db
        self.max_workers = max_workers

    def run_on_all(self, task_fn: Callable, serials: list[str],
                   task_name: str = "batch_task", **kwargs) -> dict[str, dict]:
        """
        Tüm cihazlarda aynı fonksiyonu paralel çalıştır.
        task_fn(serial, **kwargs) -> dict şeklinde çağrılır.
        """
        results = {}

        def _run_with_log(serial):
            start = time.time()
            try:
                result = task_fn(serial, **kwargs)
                duration = int((time.time() - start) * 1000)
                if self.db:
                    self.db.log_task(
                        action=task_name,
                        serial=serial,
                        status="success" if result.get("success") else "failed",
                        details=result,
                        duration_ms=duration
                    )
                return serial, result
            except Exception as e:
                duration = int((time.time() - start) * 1000)
                error_result = {"success": False, "error": str(e)}
                if self.db:
                    self.db.log_task(
                        action=task_name,
                        serial=serial,
                        status="failed",
                        details=error_result,
                        duration_ms=duration
                    )
                return serial, error_result

        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as ex:
            futures = {ex.submit(_run_with_log, s): s for s in serials}
            for f in concurrent.futures.as_completed(futures):
                serial, result = f.result()
                results[serial] = result

        return results

    def apk_install_batch(self, adb_manager, apk_path: str, serials: list[str]):
        """Toplu APK yükleme."""
        return self.run_on_all(
            lambda s, **kw: adb_manager.install_apk(kw["apk_path"], s),
            serials, task_name="apk_install", apk_path=apk_path
        )

    def apk_uninstall_batch(self, adb_manager, package: str, serials: list[str]):
        """Toplu APK kaldırma."""
        return self.run_on_all(
            lambda s, **kw: adb_manager.uninstall_pkg(kw["package"], s),
            serials, task_name="apk_uninstall", package=package
        )

    def screenshot_batch(self, adb_manager, serials: list[str]):
        """Toplu ekran görüntüsü."""
        return self.run_on_all(
            lambda s, **kw: adb_manager.screenshot(s),
            serials, task_name="screenshot"
        )

    def shell_batch(self, adb_manager, command: str, serials: list[str]):
        """Toplu shell komutu."""
        return self.run_on_all(
            lambda s, **kw: adb_manager.shell(kw["command"], s),
            serials, task_name="shell_command", command=command
        )

    def start_app_batch(self, adb_manager, package: str, serials: list[str]):
        """Toplu uygulama başlatma."""
        return self.run_on_all(
            lambda s, **kw: adb_manager.start_app(kw["package"], serial=s),
            serials, task_name="start_app", package=package
        )

    def reboot_batch(self, adb_manager, serials: list[str]):
        """Toplu yeniden başlatma."""
        return self.run_on_all(
            lambda s, **kw: adb_manager.reboot(s),
            serials, task_name="reboot"
        )
