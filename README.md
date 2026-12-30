# PhoneFarm

Control and automate your own Android phones from one page on your computer.

## Start

**Windows:** double-click `start.bat`. The first start sets everything up, then the dashboard opens at http://localhost:8765.

**Any system:**

```bash
python -m venv venv
venv\Scripts\activate          # macOS or Linux: source venv/bin/activate
pip install -r requirements.txt
python main.py
```

You need Python 3.10 or newer. ADB is found automatically if it is on PATH, in Android Studio, or bundled with
the installed packages. To use a particular copy, set `ADB_PATH`.

## Connect a phone

1. On the phone, open **Settings > About phone** and tap **Build number** 7 times.
2. In **Developer options**, turn on **USB debugging**.
3. Plug the phone in with a data cable, unlock it, tick **Always allow from this computer**, and tap **Allow**.

For Wi-Fi, press **Connect a phone > Wi-Fi** in the dashboard. On Xiaomi, Redmi and POCO phones, also turn on
**USB debugging (Security settings)** and **Install via USB**.

If a phone does not show up, run `python main.py --check`.

## What it does

- **Phones:** live screens. Click one to tap, swipe and type, on one phone or all of them together.
- **Apps:** install APKs on many phones, open, close and uninstall apps, and see screenshots.
- **Automations:** record or build a list of steps, then run it on demand, every day, or every few minutes.
- **Channels:** give an automation a list of TikTok, Douyin, YouTube or Instagram channels. It opens each one in its
  app on one phone, scrolls and takes screenshots. It does not tap or type, so it cannot like, follow or comment.
- **Activity:** what ran, on which phone, and why anything failed.

Automations tap positions on the screen, so they work best on phones with the same model, language and layout.
Phones locked with a PIN or pattern must be unlocked first. Schedules only run while PhoneFarm is open.

## Safety

There is no password. By default only this computer can open the dashboard. `--host 0.0.0.0` lets everyone on your
network control your phones, so only use it on a network you trust. Text in automations is stored unencrypted.

## Code

| Folder | Contents |
|---|---|
| `adb/` | Runs ADB commands |
| `phones/` | Tracks connected phones |
| `automation/` | Steps, running them, and schedules |
| `database/` | Names, automations and activity (SQLite) |
| `api/`, `web/` | Dashboard server and page |
| `tests/` | `python -m unittest discover tests` |
| `legacy/` | Scripts from the original project. Not used by the app. |

Based on [telefon-ciftligi](https://github.com/itaki33-bjk/telefon-ciftligi). MIT License.
