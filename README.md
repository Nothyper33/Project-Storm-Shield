# Project Storm Shield

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-Windows-lightgrey)
![Status](https://img.shields.io/badge/status-work%20in%20progress-orange)
[![tests](https://github.com/Nothyper33/Project-Storm-Shield/actions/workflows/tests.yml/badge.svg)](https://github.com/Nothyper33/Project-Storm-Shield/actions/workflows/tests.yml)

A Windows app that tracks your **Fortnite: Save the World** progress and keeps a live dashboard in a Discord channel.

It works by **reading your screen**, the same way OBS captures it. It does not log in to Epic, does not call Epic's
servers, and does not read or change the game in any way.

![Dashboard](docs/screenshots/dashboard1.png)

*The screenshots show sample data.*

## Features

- **Discord dashboard** that is reposted after each new message, so it always stays at the bottom:
  account level, hero and loadout, missions played, wins/losses, time in missions, quests, weapons held longest.
- **A message for every finished mission**, with the results screen attached, and one for every completed quest.
- **Every mission gets an id (#1, #2, ...)** and is counted once, when its victory or defeat screen appears.
- **Reads the in-game menu (Tab):** the *Objectives* tab names the mission, zone and level; the *Loadout* tab reads your
  hero, abilities and gadgets.
- **Weapons:** teach it your weapons once and it records which one you hold the longest.
- **Progress screenshot** posted every few minutes (optional), plus one on demand.
- **Desktop app** with a settings page, dark and light theme, and a log. Global keyboard shortcuts and quiet desktop
  notifications while you play.
- Saved screenshots are deleted automatically after 30 minutes.

![Settings](docs/screenshots/settings3.png)

## Requirements

- Windows 10 or 11
- [Python](https://www.python.org/downloads/) 3.10 or newer (with *tcl/tk*, which the installer includes by default)
- [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (the Windows installer, default location)
- Fortnite at **1920x1080**, windowed or borderless, in **English**
- A Discord server where you can create a webhook

## Download

Get **Project Storm Shield** from [Nothyper33/Project-Storm-Shield on GitHub](https://github.com/Nothyper33/Project-Storm-Shield/releases/latest "Latest release"):

### Option 1: Prebuilt Windows App (`.exe`)
1. Open the [Releases page](https://github.com/Nothyper33/Project-Storm-Shield/releases "Project-Storm-Shield GitHub Releases").
2. Download the latest Windows `.zip` archive under **Assets**.
3. Extract the folder and run `Storm Shield.exe`.

### Option 2: Source Code ZIP
1. Click the green **Code** button at the top of the repository.
2. Select **Download ZIP** and extract it to a folder on your PC.
3. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
4. Launch the app with `Storm Shield.exe` (or `python stw_app.py`).

### Option 3: Git Clone
```powershell
git clone https://github.com/Nothyper33/Project-Storm-Shield
cd Project-Storm-Shield
pip install -r requirements.txt
python stw_app.py
```



### Create the webhook

In Discord: channel settings > Integrations > Webhooks > New Webhook > Copy Webhook URL.
Use an **empty channel**, so the dashboard becomes the first message and stays at the top.

## Use

```powershell
python stw_app.py
```

(or double-click `Storm Shield.exe`). Open **Settings**, paste the webhook URL, press **Save settings**, then **Start**.
Play as normal. Pressing **Check screen now** while the in-game menu (Tab) is open reads your mission and loadout.

To name your weapons, open the **Weapons** page, start a mission, press the button and click on Fortnite within
5 seconds.

### Keyboard shortcuts

They work inside Fortnite and can be changed in Settings.

| Keys | What it does |
|---|---|
| Ctrl+Alt+Shift+P | Pause / resume |
| Ctrl+Alt+Shift+L | Check the screen now |
| Ctrl+Alt+Shift+S | Send a screenshot to Discord |
| Ctrl+Alt+Shift+D | Refresh the Discord dashboard |
| Ctrl+Alt+Shift+I | Show a status notification |
| Ctrl+Alt+Shift+Q | Stop tracking |

### Command line

The tracker also runs without the window:

```powershell
python screen_tracker.py                  # run (reads the webhook from config.json or DISCORD_WEBHOOK_URL)
python screen_tracker.py --test           # capture one frame in 5 seconds and show what it reads
python screen_tracker.py --image FILE     # the same, on a saved screenshot
python screen_tracker.py --learn-weapons  # name your weapons
python screen_tracker.py --reset-stats    # zero the counters (level and hero are kept)
python screen_tracker.py --notify-test    # show a test desktop notification
```

## How it works

1. About once a second it reads the screen **in memory** for results and reward screens; other mission checks run every
   30 seconds (8 while a mission may be ending). These frames are never saved or posted. If mission clips are on, the
   last 20 seconds are also held in memory and posted as a video after a victory or defeat.
2. A mission is recognised from the mission timer, the mission name at the top of the objectives bar, the loading
   screen, or the in-game Objectives tab. It must show up in two checks in a row.
3. The mission gets an id. It is closed once, by the victory or defeat screen, and a closed mission can never be
   counted again.
4. After a mission closes, a new one can only start once the lobby has been seen. A victory screen that appears within
   90 seconds of a "start", or the same mission and zone counted twice within 5 minutes, is ignored.

All of these numbers are on the Settings page.

## Settings

Settings are saved in `config.json` next to the app. **It contains your webhook URL, so it is git-ignored. Never commit
it.** [`config.example.json`](config.example.json) lists every option with its default.

## Limits (for now)

- Tuned on 1920x1080, English, the default HUD size. Other setups need the screen areas adjusted on the *Advanced* page.
- The defeat screen has not been confirmed yet, so a lost mission may be recorded as "finished".
- Tested mostly in Stonewood and Twine Peaks.
- Hotkeys and notifications are Windows only. The mission logic and its tests run anywhere.

## Troubleshooting

| Problem | Fix |
|---|---|
| `TesseractNotFoundError` | Install Tesseract in `C:\Program Files\Tesseract-OCR`. |
| `Failed loading language 'eng'` | The app downloads the file itself on the first check. If that fails, put [`eng.traineddata`](https://github.com/tesseract-ocr/tessdata_fast/raw/4.1.0/eng.traineddata) in a `tessdata` folder next to the app. |
| `No module named tkinter` | Reinstall Python with *tcl/tk and IDLE* ticked. |
| Nothing is detected | Fortnite must be the active window. Run `python screen_tracker.py --test` during a mission. |
| A shortcut does not work | Another program uses it. The startup notification names it; change it in Settings. |
| No notifications in game | Windows may hide them while you play (Focus assist / Do not disturb). |

## Get the .exe

GitHub builds `Storm Shield.exe` on every push to `main`: open **Actions**, choose **Build app**, open the newest run and
download **Storm Shield** under *Artifacts*. Put the .exe in its own folder, because it saves its settings next to
itself. Tesseract still has to be installed. To build it on your own PC instead, run `build_app.bat`.

## Development

```powershell
pip install -r requirements-dev.txt
pytest
```

| File | What it is |
|---|---|
| `screen_tracker.py` | The engine: screen reading, mission tracking, Discord, shortcuts, notifications |
| `stw_app.py` | The desktop window |
| `tests/` | Tests for the mission logic and text parsing (no game or screenshots needed) |
| `config.example.json` | Every setting with its default |

## Privacy and safety

- Everything runs on your PC. The only thing sent anywhere is what the tracker posts to **your** Discord webhook: text,
  the results screen and a short clip after a mission, and the periodic progress screenshot. Check what is visible on your screen before
  leaving the periodic screenshot on.
- Anyone with your webhook URL can post in your channel. If it leaks, delete the webhook in Discord and make a new one.

## Disclaimer

This is a fan project. It is not affiliated with, endorsed by, or connected to Epic Games. Fortnite is a trademark of
Epic Games. The tracker only looks at screenshots of your own screen; it does not modify, inject into, or read the memory
of the game. Use it at your own discretion.

## License

[MIT](LICENSE)


This is an unofficial fan project, not affiliated with or endorsed by Epic Games. Fortnite, its logos and icons belong to Epic Games and are not covered by the MIT licence.
