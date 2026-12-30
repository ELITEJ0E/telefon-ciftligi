"""PhoneFarm: control and automate your own Android phones from one dashboard.

    python main.py              start the dashboard
    python main.py --check      check the setup and list connected phones
"""
import argparse
import logging
import socket
import sys
import threading
import webbrowser

import config.settings as cfg


def check() -> int:
    """Print what works and what does not."""
    from adb.adb_manager import ADBManager, AdbError
    print(f"ADB: {cfg.ADB_PATH or 'NOT FOUND'}")
    try:
        devices = ADBManager().list_devices()
    except AdbError as e:
        print(f"Problem: {e}")
        return 1
    if not devices:
        print("No phones found. Plug one in with a data cable and turn on USB debugging.")
    hints = {"device": "ready", "unauthorized": "unlock the phone and tap Allow on the USB debugging message"}
    for d in devices:
        print(f"  {d['serial']}  {d['model']}  {hints.get(d['state'], d['state'])}")
    return 0


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Control and automate your Android phones.")
    parser.add_argument("--check", action="store_true", help="check the setup and list connected phones")
    parser.add_argument("--port", type=int, default=cfg.PORT)
    parser.add_argument("--host", default=cfg.HOST,
                        help="0.0.0.0 lets other computers in. There is no password, so be careful.")
    parser.add_argument("--no-browser", action="store_true", help="do not open the dashboard automatically")
    args = parser.parse_args()

    if args.check:
        return check()

    if port_in_use(args.port):
        print(f"Port {args.port} is already in use. PhoneFarm is probably already running.\n"
              f"Close its window (or press Ctrl+C there) and try again, or use: python main.py --port {args.port + 1}")
        return 1

    import uvicorn
    from api.routes import create_app
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    url = f"http://localhost:{args.port}"
    print(f"\n  PhoneFarm is running at {url}\n  Keep this window open. Press Ctrl+C to stop.\n")
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run(create_app(args.host), host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
