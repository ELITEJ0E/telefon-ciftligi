# 📱 PhoneFarm — Android Phone Farm Management Platform

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)

PhoneFarm is an open-source, self-hosted platform for managing fleets of Android devices over ADB. It provides a live web dashboard, batch automation (YouTube, Instagram, WhatsApp, Play Store testing), an autonomous task scheduler, earnings tracking, and remote control via Telegram.

Designed for app-testing farms, social media engagement automation, and multi-device quality assurance.

> ⚠️ **Responsible use:** Follow each platform's Terms of Service. Use this tool only on devices and accounts you own.

---

## ✨ Features

- **Live device management** — real-time monitoring (battery, temperature, RAM, storage), scrcpy mirroring, screen recording, tap/swipe/key simulation
- **Batch operations** — install/uninstall APKs, shell commands, screenshots, app launch, reboot across all devices in parallel
- **Test sessions** — customer assignment, multi-APK tests, payment tracking (pending/paid/cancelled), archiving, report generation
- **Automation bots** — YouTube (search, watch, like, comment, channel visits), Instagram (profile visits, likes), WhatsApp (bulk messaging), Play Store (invite acceptance, crash detection)
- **Autonomous scheduler** — interval-based or time-of-day tasks with device groups, persisted across restarts
- **Anti-ban protection** — randomized delays between actions for human-like behavior
- **Earnings calculator** — estimate revenue from watch time × devices × rates, configurable per-action tariffs
- **Device health monitor** — temperature/battery thresholds with alert notifications
- **Telegram bot** — remote commands (`/devices`, `/tasks`, `/run`, `/stats`, `/earnings`, `/health`) and automatic notifications
- **Multi-account & proxy management** — track accounts per device, assign and apply HTTP proxies
- **CSV export** — task logs, sessions/payments, and earnings reports
- **Dark modern web UI** — live WebSocket updates, statistics charts, Turkish interface

---

## 🏗 Architecture

```
PhoneFarm/
├── adb/              # ADB command layer
│   └── adb_manager.py
├── api/              # FastAPI routes & server bootstrap
│   └── routes.py
├── phones/           # Device registry & live monitoring
│   └── phone_manager.py
├── scripts/          # Automation modules
│   ├── youtube_automation.py
│   ├── instagram_automation.py
│   ├── whatsapp_automation.py
│   ├── playstore.py
│   ├── scheduler.py        # Autonomous task scheduler
│   ├── earnings.py         # Earnings calculator
│   ├── antiban.py          # Random delay helper
│   ├── health_monitor.py   # Device health alerts
│   ├── telegram_bot.py     # Telegram remote control
│   ├── test_sessions.py    # Customer test sessions
│   ├── batch_tasks.py      # Parallel batch engine
│   └── mirror.py           # scrcpy mirror mode
├── database/         # SQLite storage & models
├── web/              # Static dashboard (HTML/CSS/JS)
├── config/           # Settings
└── main.py           # CLI entry point
```

---

## 📦 Requirements

- Python 3.10+
- [ADB](https://developer.android.com/tools/adb) on PATH (or set `ADB_PATH`)
- [scrcpy](https://github.com/Genymobile/scrcpy) (optional, for mirroring)
- An Android device with USB debugging enabled

## 🚀 Installation

```bash
git clone https://github.com/itaki33-bjk/telefon-ciftligi.git
cd telefon-ciftligi
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Linux/macOS
pip install -r requirements.txt
```

## ▶️ Usage

```bash
python main.py                  # Start web panel + API on http://localhost:8765
python main.py --scan           # Scan connected devices
python main.py --shell "getprop ro.product.model"   # Run command on all devices
python main.py --init-db        # Reset database
```

Open the dashboard: **http://localhost:8765**

### CLI options

| Option | Description |
|--------|-------------|
| `--scan` | List connected devices with details |
| `--shell CMD` | Run a shell command on all (or `--device`) devices |
| `--device / -s` | Target a specific device serial |
| `--port / -p` | Server port (default `8765`) |
| `--host` | Bind host (default `0.0.0.0`) |
| `--init-db` | Reset the SQLite database |

---

## ⚙️ Configuration

Settings live in `config/settings.py` and can be overridden via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `ADB_PATH` | `adb` | Path to adb binary |
| `SCRCPY_PATH` | `scrcpy` | Path to scrcpy binary |
| `TELEGRAM_BOT_TOKEN` | *(empty)* | Telegram bot token (for remote commands) |
| `TELEGRAM_CHAT_ID` | *(empty)* | Telegram chat/user ID for notifications |

Runtime-adjustable settings (via the web UI **Settings** panel or API):
- Anti-ban min/max delay (seconds)
- Health thresholds (temperature °C, battery %)
- Telegram token & chat ID
- Earnings rates (per watch-minute, like, APK install)
- Device groups, accounts, proxies

---

## 🔌 API Overview

`/api/status` · `/api/devices` · `/api/devices/{serial}` · `/api/command/*` · `/api/apk/*` · `/api/screenshot*` · `/api/record` · `/api/app/*` · `/api/system/*` · `/api/file/*` · `/api/logs/*` · `/api/mirror/*` · `/api/yt/*` · `/api/sessions/*` · `/api/customers/summary` · `/api/playstore/*` · `/api/batch/*` · `/api/earnings*` · `/api/antiban` · `/api/health/*` · `/api/telegram/*` · `/api/stats/*` · `/api/groups` · `/api/accounts` · `/api/proxies` · `/api/export/*.csv` · `/ws` (WebSocket)

All endpoints are documented in [`api/routes.py`](api/routes.py).

---

## 🤖 Telegram Remote Control

1. Create a bot with [@BotFather](https://t.me/BotFather) and get its token
2. Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (or fill them in the web UI **Settings** panel)
3. Send `/start` to your bot

Available commands: `/devices`, `/tasks`, `/run <task_id>`, `/stats`, `/earnings`, `/health`

The bot also sends automatic notifications when scheduled tasks complete and when device health alerts trigger.

---

## 🧪 Test Sessions Workflow

1. **Create session** — customer name, multiple APKs (package, name, optional Play Store test link), number of phones
2. **Start** — installs and accepts Play Store test invites on assigned phones
3. **Complete** — runs crash detection across all phones and generates a report (JSON + TXT)
4. **Track payment** — mark APKs as pending/paid/cancelled with amounts
5. **Export** — download session/payment/earnings CSVs

---

## 🔒 Security Notes

- All credentials (Telegram tokens, account passwords) are stored only in the local SQLite database or environment variables — never in code
- The database, screenshots, APK files, and logs are excluded from version control via `.gitignore`
- Device data is local; PhoneFarm is designed to run on your own network

---

## 🤝 Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) first.

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes
4. Push and open a Pull Request

---

## 📄 License

Distributed under the **MIT License**. See [LICENSE](LICENSE) for more information.
