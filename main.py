"""
PhoneFarm — Android Telefon Çiftliği Yönetim Sistemi
Ders 1-10: Tam teşekküllü telefon yönetim platformu.

Kullanım:
    python main.py              # Web panel + API sunucusu
    python main.py --scan       # Sadece cihaz taraması yap
    python main.py --shell CMD  # Tüm cihazlarda komut çalıştır
"""
import sys
import argparse

# Terminal emoji/unicode desteği
if sys.version_info >= (3, 7) and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
from adb.adb_manager import ADBManager
from phones.phone_manager import PhoneManager
from database.db import Database
from api.routes import main as start_server


def main():
    parser = argparse.ArgumentParser(description="PhoneFarm - Android Telefon Çiftliği")
    parser.add_argument("--scan", action="store_true", help="Cihazları tara ve listele")
    parser.add_argument("--shell", type=str, help="Tüm cihazlarda shell komutu çalıştır")
    parser.add_argument("--device", "-s", type=str, help="Hedef cihaz seri numarası")
    parser.add_argument("--port", "-p", type=int, default=8765, help="Web sunucu portu")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="Web sunucu host")
    parser.add_argument("--init-db", action="store_true", help="Veritabanını sıfırla")
    args = parser.parse_args()

    if args.init_db:
        db = Database()
        print("✅ Veritabanı sıfırlandı:", db.db_path)
        return

    if args.scan:
        adb = ADBManager()
        pm = PhoneManager(adb)
        devices = pm.refresh_all()
        print(f"\n📱 Bağlı Cihazlar: {len(devices)}")
        print("=" * 60)
        for d in devices:
            icon = "🟢" if d.get("online") else "🔴"
            print(f"  {icon} {d['serial']}")
            print(f"     Model:    {d.get('model', '?')}")
            print(f"     Android:  {d.get('android_version', '?')}")
            print(f"     Batarya:  %{d.get('battery_level', '?')}")
            print(f"     Ekran:    {d.get('screen_size', '?')}")
            print(f"     RAM:      {d.get('total_ram', '?')}")
            print(f"     Depolama: {d.get('storage_free', '?')} boş / {d.get('storage_total', '?')}")
            print()
        return

    if args.shell:
        adb = ADBManager()
        pm = PhoneManager(adb)
        serials = [args.device] if args.device else pm.get_online_serials()
        for s in serials:
            result = adb.shell(args.shell, s)
            print(f"\n── {s} ──")
            print(result["output"])
        return

    # Varsayılan: Sunucuyu başlat
    import config.settings as cfg
    if args.port:
        cfg.PORT = args.port
    if args.host:
        cfg.HOST = args.host
    start_server()


if __name__ == "__main__":
    main()
