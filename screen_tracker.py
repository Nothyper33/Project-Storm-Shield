"""
STW screen tracker (v5, tuned on real 1920x1080 screenshots).

Checks your screen every 30 seconds (in memory only: those check-screenshots are never saved or posted),
tracks missions, quests and weapon use, keeps a Discord dashboard (first message, edited in place),
posts a message for every finished mission/quest, and sends a progress screenshot every 5 minutes.

Usage:
  python screen_tracker.py                  run the tracker (leave it running while you play)
  python screen_tracker.py --test           calibration: capture one frame in 5s, show what it reads
  python screen_tracker.py --image FILE     same, but on a saved screenshot
  python screen_tracker.py --learn-weapons  teach it your weapons (run while in a mission)
  python screen_tracker.py --debug          run, and print what it sees every check
  python screen_tracker.py --set-level 236  manually set the level shown on the dashboard
  python screen_tracker.py --notify-test    show a test desktop notification and list the hotkeys
  python screen_tracker.py --reset-stats    zero the mission/quest counters (level and hero are kept)

Hotkeys while it runs (global, work inside Fortnite): Ctrl+Alt+Shift + P pause/resume, S screenshot now,
D refresh dashboard, I status notification, Q quit. Change them in config.json ("hotkeys").
"""
import argparse, base64, copy, ctypes, difflib, hashlib, json, os, queue, re, subprocess, sys, threading, time
from ctypes import wintypes
from datetime import datetime, timezone
from xml.sax.saxutils import escape

import mss
import numpy as np
import pytesseract
import requests
from PIL import Image, ImageOps

import endurance
from recorder import Recorder, write_clip
import wincap

# Settings, state and screenshots live next to the script (or next to the .exe when packaged).
BASE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
RES = getattr(sys, "_MEIPASS", BASE)             # files packed inside the .exe (icons)
CONFIG_FILE = os.path.join(BASE, "config.json")
STATE_FILE = os.path.join(BASE, "screen_state.json")
WEAPON_FILE = os.path.join(BASE, "weapons.json")
SHOT_DIR = os.path.join(BASE, "screenshots")   # screenshots that get posted live here and are auto-cleaned

TESS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
if os.path.exists(TESS):
    pytesseract.pytesseract.tesseract_cmd = TESS

# Tesseract needs eng.traineddata to read English. It is looked for next to the app, then in TESSDATA_PREFIX,
# then in Tesseract's own folder. If it is in none of them, it is downloaded next to the app (once, about 4 MB).
LOCAL_TESSDATA = os.path.join(BASE, "tessdata")
ENG_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata"
ENG_SHA256 = "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2"
_language_ready = False

def ensure_language_data():
    """Point Tesseract at a folder that has eng.traineddata, downloading the file if there is none."""
    global _language_ready
    if _language_ready:
        return
    folders = [LOCAL_TESSDATA, os.environ.get("TESSDATA_PREFIX"), os.path.join(os.path.dirname(TESS), "tessdata")]
    folder = next((d for d in folders if d and os.path.isfile(os.path.join(d, "eng.traineddata"))
                   and os.path.getsize(os.path.join(d, "eng.traineddata")) > 0), None)
    if folder is None:
        try:
            r = requests.get(ENG_URL, timeout=60)
            r.raise_for_status()
            if hashlib.sha256(r.content).hexdigest() != ENG_SHA256:
                raise ValueError("the downloaded file is damaged")
            os.makedirs(LOCAL_TESSDATA, exist_ok=True)
            part = os.path.join(LOCAL_TESSDATA, "eng.traineddata.part")
            with open(part, "wb") as out:
                out.write(r.content)
            os.replace(part, os.path.join(LOCAL_TESSDATA, "eng.traineddata"))
        except Exception as e:
            raise RuntimeError(f"The English language file is missing and could not be downloaded ({e}). "
                               f"Download {ENG_URL} and put it in {LOCAL_TESSDATA}") from e
        folder = LOCAL_TESSDATA
    os.environ["TESSDATA_PREFIX"] = folder
    _language_ready = True

# Screen regions as fractions of the screen (left, top, right, bottom). Tuned for 1920x1080.
DEFAULT_REGIONS = {
    "tabs":         (0.20, 0.07, 0.80, 0.13),    # QUESTS / MAP / COMMAND / ARMORY ... bar (menus)
    "level":        (0.765, 0.02, 0.83, 0.065),  # "Lv 236" (menus)
    "menu_mission": (0.04, 0.14, 0.32, 0.27),    # mission name + "Zone - Stonewood" (map/lobby)
    "hero_label":   (0.025, 0.305, 0.15, 0.35),  # "HERO LOADOUT" (lobby)
    "hero_name":    (0.15, 0.365, 0.26, 0.405),  # hero name (lobby)
    "hero_icon":    (0.12, 0.355, 0.19, 0.415),  # where the role icon may be (lobby)
    "load_header":  (0.03, 0.02, 0.20, 0.07),    # "Your Mission is ..." (loading screen)
    "load_name":    (0.03, 0.08, 0.45, 0.15),    # mission name on loading screen
    "hud_timer":    (0.38, 0.05, 0.62, 0.15),    # "Time Until Extraction 19:54" (in mission)
    "hud_box":      (0.005, 0.125, 0.21, 0.58),  # objectives bar, top-left; its title (the mission name) moves down with each party member bar
    "subtitles":    (0.25, 0.75, 0.75, 0.83),    # subtitles, bottom centre (in mission)
    "res_header":   (0.30, 0.015, 0.70, 0.12),   # "VICTORY!" + "Rescue the Survivors Stonewood | 5"
    "banner":       (0.30, 0.11, 0.70, 0.28),    # "QUEST COMPLETE!" / "MISSION REWARDS!" / "YOU RECEIVED"
    "igm_tabs":     (0.0, 0.0, 0.32, 0.075),     # in-game menu (Tab): "Inventory Loadout Objectives Quests"
    "igm_panel":    (0.01, 0.085, 0.30, 0.22),   # Objectives tab: mission name, "Twine Peaks | 76"
    "ld_card":      (0.02, 0.09, 0.30, 0.15),    # Loadout tab: hero rarity + class ("LEGENDARY | OUTLANDER")
    "ld_name":      (0.07, 0.16, 0.30, 0.205),   # Loadout tab: hero name
    "ld_icon":      (0.065, 0.15, 0.12, 0.22),   # Loadout tab: role icon in front of the hero name
    "ld_ab1":       (0.33, 0.115, 0.50, 0.165),  # Loadout tab: ability 1
    "ld_ab2":       (0.555, 0.115, 0.73, 0.165), # Loadout tab: ability 2
    "ld_ab3":       (0.78, 0.115, 0.97, 0.165),  # Loadout tab: ability 3
    "ld_g1":        (0.07, 0.855, 0.30, 0.905),  # Loadout tab: gadget slot 1
    "ld_g2":        (0.55, 0.855, 0.78, 0.905),  # Loadout tab: gadget slot 2
}
# Hotbar slots in 1920x1080 pixels (left, top, right, bottom): pickaxe + weapon slots 1-3
DEFAULT_HOTBAR = {"F": (1157, 901, 1244, 988), "1": (1256, 908, 1342, 995),
                  "2": (1344, 908, 1430, 995), "3": (1432, 908, 1518, 995)}

# Global hotkeys: three modifiers + a letter, so they can't be hit by accident while playing.
DEFAULT_HOTKEYS = {"pause": "ctrl+alt+shift+p", "screenshot": "ctrl+alt+shift+s",
                   "dashboard": "ctrl+alt+shift+d", "status": "ctrl+alt+shift+i", "scan": "ctrl+alt+shift+l",
                   "quit": "ctrl+alt+shift+q"}

DEFAULT_CONFIG = {
    "config_version": 2,                # bumped when screen areas change: older saved areas are refreshed
    "endurance_watch": True,            # follow Storm Shield Endurance runs (reads the screen only)
    "endurance_wargames": {             # warned one wave ahead. This is the Stonewood list from the wiki
        "9": "Wargames: Denied", "15": "Safety Zone (stay inside a mini shield)", "20": "Tornado",
        "25": "Hot Spots (lava)", "30": "Mist Pods (destroy them quickly)"},
    "max_mission_minutes": 90,          # a mission can't last longer than this; anything older is treated as leftover
    "webhook_url": "",                  # your Discord webhook (keep it private; DISCORD_WEBHOOK_URL also works)
    "theme": "dark",                    # app window colours: dark or light (needs an app restart)
    "check_every_seconds": 30,          # how often the screen is checked for progress (nothing saved or posted)
    "fast_check_every_seconds": 8,      # used only while a mission may be ending (HUD gone / results screens)
    "timer_wait_seconds": 60,           # no timer found at mission start: wait this long, look once more
    "ident_max_tries": 8,               # stop trying to name the current mission after this many looks
    "recount_guard_minutes": 10,        # a results screen with no mission start seen is ignored for this long
    "notifications": True,              # quiet Windows desktop notifications (running / paused / stopped)
    "status_toast_every_minutes": 0,    # "still running" reminder notification (0 = off)
    "monitor": 1,                       # 1 = main monitor
    "scale": 0.5,                       # downscale for the "read everything" calibration view
    "min_result_seconds": 90,           # a victory/defeat screen this soon after a mission was first seen = false start
    "min_unknown_seconds": 180,         # a mission that ends without a results screen must have lasted this long
    "start_confirm_checks": 2,          # checks in a row that must show a mission before it counts as started
    "bypass_seconds": 120,              # after a mission, the lobby must be seen before a new one starts (unless this long)
    "duplicate_window_minutes": 5,      # the same mission in the same zone is not counted twice within this time
    "live_check_seconds": 1.0,          # live watching: how often the screen is read for results and banners
    "record_clips": True,               # post a short video when a mission ends in victory or defeat
    "clip_seconds": 20,                 # length of the clip (held in memory until the mission ends)
    "clip_after_seconds": 5,            # how much of the clip comes after the results screen is seen
    "clip_fps": 10,
    "clip_width": 1280,
    "track_when_tabbed_out": True,      # capture the Fortnite window itself, even when something covers it
    "ping": "@everyone",                # who the newest screenshot/clip pings: @everyone, a user ID, or "" for nobody
    "only_when_fortnite_focused": True, # only check/send screenshots while Fortnite is the active window
    "screenshot_every_minutes": 5,      # progress screenshot POSTED to Discord (0 = off)
    "attach_result_screenshot": True,   # attach the results screen to the mission-complete message
    "screenshot_width": 1280,           # width of saved/sent screenshots (smaller = lighter)
    "cleanup_after_minutes": 30,        # delete saved screenshots older than this
    "win_words": ["victory", "mission complete"],
    "loss_words": ["defeat", "mission failed"],   # NOT confirmed yet: needs a screenshot of a lost mission
    "zones": ["Stonewood", "Plankerton", "Canny Valley", "Twine Peaks"],
    "mission_types": [   # used to read the objectives bar and fix small OCR typos
        "Retrieve the Data", "Rescue the Survivors", "Ride the Lightning",
        "Build the Radar Grid", "Fight the Storm", "Evacuate the Shelter",
        "Deliver the Bomb", "Repair the Shelter", "Destroy the Encampments",
        "Eliminate and Collect", "Launch the Rocket", "Resupply",
    ],
    # words in a subtitle -> mission (backup for missions with no timer); add your own
    "subtitle_hints": {"evacuate the survivors": "Rescue the Survivors"},
    "regions": DEFAULT_REGIONS,
    "hotbar": DEFAULT_HOTBAR,
    "hotkeys": DEFAULT_HOTKEYS,
}

DEFAULT_STATE = {
    "dashboard_id": None, "phase": "menu",       # phase: menu / mission / results
    "cur_type": None, "cur_start": None, "pending": None, "menu_streak": 0,
    "sessions": [],       # every mission gets an id; it is counted once, when its session is closed
    "next_id": 1, "session": None,   # id of the mission in progress (None = no mission)
    "need_lobby": False,  # after a mission closes, the lobby must be seen before a new one can start
    "hud_run": {"since": None, "n": 0},   # checks in a row that have shown a mission
    "loadout": None,      # hero, abilities and gadgets read from the in-game Loadout tab
    "last_end": 0,        # when the last mission was closed
    "ident": {"done": True, "tries": 0, "next_at": 0, "timer": None},   # one-time mission identification
    "learned": [],        # mission names learned from results screens
    "wins": 0, "losses": 0, "unknown": 0, "seconds": 0, "by_type": {},
    "last": None, "level": None, "hero": None, "cand": {},
    "quests": 0, "last_banner": None, "weapon_secs": {}, "last_ping": None, "endurance": None, "endurance_last": None, "endurance_stats": None, "endurance_seen": None,
}


# ---------- config / state ----------
def load_config():
    if not os.path.exists(CONFIG_FILE):
        json.dump(DEFAULT_CONFIG, open(CONFIG_FILE, "w"), indent=2)
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    user = json.load(open(CONFIG_FILE))
    if user.get("config_version", 1) < DEFAULT_CONFIG["config_version"]:
        user.pop("regions", None)                 # older saved screen areas are replaced by the improved defaults
        user.pop("hotbar", None)
    skip = ("regions", "hotbar", "mission_types", "zones", "hotkeys", "subtitle_hints")
    cfg.update({k: v for k, v in user.items() if k not in skip})
    cfg["regions"] = {**DEFAULT_REGIONS, **{k: tuple(v) for k, v in user.get("regions", {}).items()}}
    cfg["hotbar"] = {**DEFAULT_HOTBAR, **{k: tuple(v) for k, v in user.get("hotbar", {}).items()}}
    cfg["mission_types"] = list(user.get("mission_types", DEFAULT_CONFIG["mission_types"]))
    cfg["zones"] = list(user.get("zones", DEFAULT_CONFIG["zones"]))
    cfg["hotkeys"] = {**DEFAULT_HOTKEYS, **user.get("hotkeys", {})}
    cfg["subtitle_hints"] = dict(user.get("subtitle_hints", DEFAULT_CONFIG["subtitle_hints"]))
    return cfg

def save_config(cfg):
    """Write the settings file (only known settings)."""
    out = {k: cfg[k] for k in DEFAULT_CONFIG if k in cfg}
    json.dump(out, open(CONFIG_FILE, "w"), indent=2)

def load_state():
    state = copy.deepcopy(DEFAULT_STATE)
    if os.path.exists(STATE_FILE):
        state.update(json.load(open(STATE_FILE)))
    return state

def save_state(state):
    json.dump(state, open(STATE_FILE, "w"))

def reset_transient(state):
    """Forget a mission that was 'in progress' when the tracker last stopped (it is not in progress now)."""
    for sess in state.get("sessions", []):
        if sess["status"] == "active":
            sess.update(status="dropped", end=time.time())
    state.update(phase="menu", session=None, cur_type=None, cur_start=None, menu_streak=0, pending=None, need_lobby=False)
    state["hud_run"] = {"since": None, "n": 0}
    state["ident"] = {"done": True, "tries": 0, "next_at": 0, "timer": None}
    state["cand"] = {}

def reset_stats(state):
    state.update(wins=0, losses=0, unknown=0, seconds=0, by_type={}, last=None, quests=0, weapon_secs={}, sessions=[],
                 endurance_last=None, endurance_stats=None)

def load_weapons():
    return json.load(open(WEAPON_FILE)) if os.path.exists(WEAPON_FILE) else {}

def save_weapons(lib):
    json.dump(lib, open(WEAPON_FILE, "w"))

def known_missions(cfg, state):
    return list(dict.fromkeys(cfg["mission_types"] + state.get("learned", [])))


# ---------- screen, window, OCR ----------
def foreground_title():
    """Title of the active window (Windows only). None if it can't be read."""
    try:
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        n = u.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value
    except Exception:
        return None

def grab(sct, cfg):
    shot = sct.grab(sct.monitors[cfg["monitor"]])
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")

def ocr_lines(img, box, psm=6, scale=3):
    """OCR one region of the screen. Returns the non-empty lines as read."""
    ensure_language_data()
    w, h = img.size
    c = img.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)))
    c = ImageOps.grayscale(c).resize((c.width * scale, c.height * scale), Image.LANCZOS)
    text = pytesseract.image_to_string(ImageOps.autocontrast(c), config=f"--psm {psm}")
    return [l.strip() for l in text.splitlines() if l.strip()]

def read_lines(img, scale=0.5):
    """OCR the whole screen (calibration view only). Lines are lowercased/simplified."""
    ensure_language_data()
    if scale != 1:
        img = img.resize((int(img.width * scale), int(img.height * scale)))
    gray = ImageOps.autocontrast(ImageOps.grayscale(img))
    text = pytesseract.image_to_string(gray, config="--psm 11")
    return [re.sub(r"[^a-z0-9 ]", "", l.lower()).strip() for l in text.splitlines() if l.strip()]

def fuzzy_find(lines, phrases, threshold):
    for phrase in phrases:
        p = re.sub(r"[^a-z0-9 ]", "", phrase.lower())
        for line in lines:
            if p in line:
                return phrase
            if len(line) >= len(p) * 0.7 and \
               difflib.SequenceMatcher(None, p, line[: len(p) + 4]).ratio() >= threshold:
                return phrase
    return None


# ---------- parsing what was read ----------
SMALL = {"the", "of", "and", "a", "an", "to", "in", "on"}

def _cap(word):
    for i, ch in enumerate(word):
        if ch.isalpha():
            return word[:i] + ch.upper() + word[i + 1:]
    return word

def smart_title(s):
    words = s.lower().split()
    return " ".join(w if (i and w in SMALL) else _cap(w) for i, w in enumerate(words))

def valid_mission(name, known):
    """A real mission name is a known one, or at least two words (so hero/survivor names like 'Neal' are refused)."""
    return bool(name) and (name in known or len(name.split()) >= 2)

def normalize_mission(raw, known):
    name = re.sub(r"[^A-Za-z0-9'!? \-]", " ", raw or "")
    tokens = name.split()
    while len(tokens) > 1 and len(re.sub(r"\W", "", tokens[0])) <= 2:   # drop stray icon junk like "i" / "fy"
        tokens.pop(0)
    name = " ".join(tokens).strip()
    if len(name) < 3:
        return None
    m = difflib.get_close_matches(name.lower(), [k.lower() for k in known], n=1, cutoff=0.8)
    if m:
        return next(k for k in known if k.lower() == m[0])
    return smart_title(name)

def match_known(lines, known, cutoff=0.8):
    """First OCR line that is (approximately) a known mission name."""
    for line in lines:
        t = re.sub(r"[^a-z0-9 ]", "", line.lower()).strip()
        if len(t) >= 5:
            m = difflib.get_close_matches(t, [k.lower() for k in known], n=1, cutoff=cutoff)
            if m:
                return next(k for k in known if k.lower() == m[0])
    return None

def match_hints(lines, hints):
    """Subtitle text -> mission, if all words of a hint phrase appear in the subtitle."""
    words = set(re.sub(r"[^a-z0-9 ]", " ", " ".join(lines).lower()).split())
    for phrase, mission in hints.items():
        if phrase and all(w in words for w in phrase.lower().split()):
            return mission
    return None

def parse_level(lines):
    m = re.search(r"(?:lv|level)\.?\s*(\d{1,3})", " ".join(lines).lower())
    if m and 1 <= int(m.group(1)) <= 999:
        return int(m.group(1))
    return None

def parse_menu_mission(lines, known, zones):
    """The line just above the 'Suburbs - Stonewood' line is the mission name (the part after '-' must be a zone)."""
    for i, line in enumerate(lines):
        if i >= 1 and "-" in line and any(z.lower() in line.lower().split("-", 1)[1] for z in zones):
            name = normalize_mission(lines[i - 1], known)
            return name if valid_mission(name, known) else None
    return None

def clean_hero(lines):
    """Hero name from a line like '~ — ® ~CASSIE "CLIP" LIPMAN' (stray icon marks removed)."""
    if not lines:
        return None
    tokens = [t for t in lines[0].split() if any(c.isalpha() for c in t)]
    tokens = [re.sub(r"^[^A-Za-z\"']+", "", t) for t in tokens]
    name = re.sub(r"[^A-Za-z'\" ]", "", " ".join(tokens)).strip()
    return smart_title(name) if len(name) >= 3 else None

# ---------- hero role icon (the small white symbol in front of the hero name) ----------
ROLES = ("constructor", "outlander", "soldier", "ninja")
_role_icons = None

def _whiteness(img):
    """1.0 where a pixel is white, 0.0 where it is coloured or dark, so the card colour does not matter."""
    a = np.asarray(img.convert("RGB"), dtype=np.float32).min(axis=2)
    return np.clip((a - 130) / 90, 0, 1)

def role_icons():
    """The four example icons in assets/roles, cut down to the symbol itself."""
    global _role_icons
    if _role_icons is None:
        _role_icons = {}
        for role in ROLES:
            path = os.path.join(RES, "assets", "roles", role + ".png")
            if os.path.isfile(path):
                m = _whiteness(Image.open(path))
                ys, xs = np.where(m > 0.5)
                _role_icons[role] = Image.fromarray((m[ys.min():ys.max() + 1, xs.min():xs.max() + 1] * 255).astype(np.uint8))
    return _role_icons

def find_role(img, box, threshold=0.77):
    """Look for a role icon inside `box`. Returns (role, right edge as a fraction of the width) or (None, None)."""
    w, h = img.size
    left, top = int(box[0] * w), int(box[1] * h)
    area = _whiteness(img.crop((left, top, int(box[2] * w), int(box[3] * h))))
    best = (threshold, None, None)
    for role, icon in role_icons().items():
        for size in range(16, 35):                                # symbol height in pixels at 1080p
            th = round(size * h / 1080)
            tw = round(icon.width * th / icon.height)
            if th > area.shape[0] or tw > area.shape[1]:
                continue
            t = np.asarray(icon.resize((tw, th), Image.LANCZOS), dtype=np.float32) / 255
            t = t - t.mean()
            win = np.lib.stride_tricks.sliding_window_view(area, t.shape)
            var = (win ** 2).sum(axis=(2, 3)) - win.sum(axis=(2, 3)) ** 2 / t.size
            score = (win * t).sum(axis=(2, 3)) / np.sqrt(np.maximum(var, 1e-3) * (t ** 2).sum())
            y, x = np.unravel_index(score.argmax(), score.shape)
            if score[y, x] > best[0]:
                best = (float(score[y, x]), role, (left + x + tw) / w)
    return best[1], best[2]

def read_hero_name(img, box, icon_area):
    """Read a hero name, starting after the role icon so the icon is not read as a letter."""
    role, right = find_role(img, icon_area)
    if role:
        box = (right + 3 / 1920, box[1], box[2], box[3])
    return clean_hero(ocr_lines(img, box)[:1]), role

def parse_timer(lines):
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", " ".join(lines))
    return m.group(0) if m else None

def parse_results_header(lines, cfg, known):
    """'VICTORY!' + 'Rescue the Survivors  Stonewood | 5'  ->  (result, mission, zone, level) or None."""
    if not lines:
        return None
    first = re.sub(r"[^a-z0-9 ]", "", lines[0].lower())
    result = "win" if fuzzy_find([first], cfg["win_words"], 0.8) else \
             "loss" if fuzzy_find([first], cfg["loss_words"], 0.8) else None
    mission = zone = level = None
    for line in lines[1:]:
        for z in cfg["zones"]:
            i = line.lower().find(z.lower())
            if i >= 0:
                zone = z
                mission = normalize_mission(line[:i], known)
                mission = mission if valid_mission(mission, known) else None
                m = re.search(r"\|\s*(\d{1,3})", line[i:])
                level = int(m.group(1)) if m else None
                break
        if zone:
            break
    if result is None and zone is None:
        return None                  # not a results screen
    return (result or "unknown"), mission, zone, level

def parse_objectives_menu(lines, cfg, known):
    """In-game menu > Objectives tab: the big mission name, then 'Twine Peaks | 76   Day 1'."""
    for i, line in enumerate(lines):
        for z in cfg["zones"]:
            j = line.lower().find(z.lower())
            if i >= 1 and j >= 0 and "|" in line[j:]:
                name = normalize_mission(lines[i - 1], known)
                if valid_mission(name, known):
                    m = re.search(r"\|\s*(\d{1,3})", line[j:])
                    return {"name": name, "zone": z, "level": int(m.group(1)) if m else None}
    return None

def _nice(text):
    text = re.sub(r"^[^A-Za-z0-9]+", "", text).strip()
    return smart_title(text) if text.isupper() and "." not in text else text    # keep names like T.E.D.D.Y.

def read_loadout(img, cfg):
    """In-game menu > Loadout tab: hero, rarity/class, three abilities, two gadgets."""
    R = cfg["regions"]
    head = " ".join(ocr_lines(img, R["ld_card"])).lower()
    cls = next((c for c in ("outlander", "soldier", "ninja", "constructor") if c in head), None)
    hero, role = read_hero_name(img, R["ld_name"], R["ld_icon"])
    cls = role or cls                     # the icon decides; the card text is the fallback
    if not cls or not hero or len(hero) < 5:
        return None
    rarity = next((r for r in ("mythic", "legendary", "epic", "rare", "uncommon", "common") if r in head), None)
    abilities = [_nice(" ".join(ocr_lines(img, R[k])[:1])).replace(".S.LE.", ".S.I.E.") for k in ("ld_ab1", "ld_ab2", "ld_ab3")]
    gadgets = [_nice(" ".join(ocr_lines(img, R[k]))) for k in ("ld_g1", "ld_g2")]
    return {"hero": hero, "class": cls.title(), "rarity": rarity.title() if rarity else None,
            "abilities": [a for a in abilities if len(a) >= 3], "gadgets": [g for g in gadgets if len(g) >= 3]}

def parse_banner(lines):
    """Big centred titles: QUEST COMPLETE! / MISSION ALERT REWARDS! / MISSION REWARDS! / YOU RECEIVED."""
    comp = [re.sub(r"[^a-z]", "", l.lower()) for l in lines]
    for i, c in enumerate(comp):
        sub = re.sub(r"[^\w ()'!?&:/\-]", "", lines[i + 1]).strip() if i + 1 < len(lines) else None
        if "questcomplete" in c:
            return "quest", sub
        if "alertrewards" in c:
            return "alert", None
        if "missionrewards" in c:
            return "rewards", sub
        if "received" in c:
            return "received", None
    return None, None


# ---------- weapons (hotbar) ----------
def hotbar_box(cfg, slot, img):
    x1, y1, x2, y2 = cfg["hotbar"][slot]
    sx, sy = img.width / 1920, img.height / 1080
    return int(x1 * sx), int(y1 * sy), int(x2 * sx), int(y2 * sy)

def slot_art(img, box, dy=0, dx=0, size=32):
    """Normalised grayscale fingerprint of a weapon icon (None if the area is flat)."""
    x1, y1, x2, y2 = box
    c = img.crop((x1 + dx, y1 + dy, x2 + dx, y2 + dy))
    w, h = c.size
    c = c.crop((int(.12 * w), int(.20 * h), int(.88 * w), int(.70 * h)))   # skip power level + ammo text
    g = np.asarray(ImageOps.grayscale(c).resize((size, size), Image.LANCZOS)).astype(float)
    if g.std() < 8:
        return None
    g -= g.mean()
    return g / g.std()

def selected_slot(img, cfg):
    """Which hotbar slot is selected: the one with the bright white outline (None = no hotbar visible)."""
    counts = {}
    for s in cfg["hotbar"]:
        x1, y1, x2, y2 = hotbar_box(cfg, s, img)
        a = np.asarray(img.crop((x1 - 5, y1 - 9, x2 + 5, y2 + 5))).astype(int)
        counts[s] = int((a.min(axis=2) > 235).sum())
    (best, bv), (_, sv) = sorted(counts.items(), key=lambda kv: -kv[1])[:2]
    return best if bv >= 600 and bv >= 1.4 * sv else None

def match_weapon(img, slot, lib, cfg):
    """Best learned weapon for this slot: (name, score). name is None below 0.8."""
    box = hotbar_box(cfg, slot, img)
    a0 = slot_art(img, box)
    if a0 is None or not lib:
        return None, 0.0
    shifted = [a for dy in range(-6, 7, 2) for dx in range(-4, 5, 2)
               if (a := slot_art(img, box, dy, dx)) is not None]
    best = (None, 0.0)
    for name, fps in lib.items():
        for fp in fps:
            ref = np.array(fp)
            score = float((a0 * ref).mean())
            if score < 0.9:
                score = max([score] + [float((a * ref).mean()) for a in shifted])
            if score > best[1]:
                best = (name, score)
    return (best[0], best[1]) if best[1] >= 0.8 else (None, best[1])

def learn_weapons(sct, cfg):
    lib = load_weapons()
    print("Get into a mission with your weapons visible in slots 1-3, then click the Fortnite window.")
    print("Capturing in 5 seconds...")
    time.sleep(5)
    img = grab(sct, cfg)
    print("Captured. Come back to this window and name your weapons.\n")
    for s in ("1", "2", "3"):
        art = slot_art(img, hotbar_box(cfg, s, img))
        if art is None:
            print(f"Slot {s}: looks empty, skipped.")
            continue
        cur, score = match_weapon(img, s, lib, cfg)
        hint = f" (already known as '{cur}')" if cur else ""
        name = input(f"Name of the weapon in slot {s}{hint}. Press Enter to skip: ").strip()
        if name:
            lib.setdefault(name, []).append(art.tolist())
            lib[name] = lib[name][-6:]
    save_weapons(lib)
    print(f"\nSaved {len(lib)} weapon(s) to weapons.json: {', '.join(lib) or 'none'}")


# ---------- reading one frame ----------
def read_ident(img, cfg, known, with_timer):
    """One look at the objectives bar (and the timer, and subtitles if the bar didn't say)."""
    R = cfg["regions"]
    out = {"timer": parse_timer(ocr_lines(img, R["hud_timer"])) if with_timer else None,
           "box_name": match_known(ocr_lines(img, R["hud_box"]), known), "subtitle_name": None}
    if not out["box_name"]:
        out["subtitle_name"] = match_hints(ocr_lines(img, R["subtitles"]), cfg["subtitle_hints"])
    return out

def observe(img, cfg, state, now):
    """Read the current frame into a small dict of facts. What gets read depends on the tracker's phase,
    so a mission is only looked at when it is needed (identification happens once per mission)."""
    R, known, phase = cfg["regions"], known_missions(cfg, state), state["phase"]
    obs = {"menu": False, "level": None, "menu_mission": None, "hero_screen": False, "hero": None,
           "loading_name": None, "hud": False, "hud_strong": False, "fast_start": False, "evidence": None,
           "ident": None, "ingame_menu": False, "objectives": None, "loadout": None, "result": None,
           "res_mission": None, "res_zone": None, "res_level": None, "banner": None, "banner_text": None}

    tabs = " ".join(ocr_lines(img, R["tabs"])).lower()
    obs["menu"] = sum(k in tabs for k in ("quests", "comm", "armory", "locker", "exchange", "shop", "bucks")) >= 3
    if obs["menu"]:
        obs["level"] = parse_level(ocr_lines(img, R["level"]))
        obs["menu_mission"] = parse_menu_mission(ocr_lines(img, R["menu_mission"]), known, cfg["zones"])
        obs["hero_screen"] = "loadout" in " ".join(ocr_lines(img, R["hero_label"])).lower()
        if obs["hero_screen"]:
            obs["hero"] = read_hero_name(img, R["hero_name"], R["hero_icon"])[0]
        return obs

    igm = " ".join(ocr_lines(img, R["igm_tabs"])).lower()                        # the Tab menu inside a mission
    if sum(k in igm for k in ("inventory", "loadout", "objectives", "quests")) >= 3:
        obs["ingame_menu"] = True
        obs["objectives"] = parse_objectives_menu(ocr_lines(img, R["igm_panel"]), cfg, known)
        if obs["objectives"]:                                                      # name + zone + level: a mission is running
            obs["hud"] = obs["hud_strong"] = True
            obs["evidence"] = "objectives menu"
            obs["ident"] = {"timer": None, "box_name": obs["objectives"]["name"], "subtitle_name": None}
        else:
            obs["loadout"] = read_loadout(img, cfg)
        return obs

    if phase == "mission":
        res = parse_results_header(ocr_lines(img, R["res_header"]), cfg, known)   # VICTORY! = mission over
        if res:
            obs["result"], obs["res_mission"], obs["res_zone"], obs["res_level"] = res
            return obs
        obs["hud"] = selected_slot(img, cfg) is not None                          # cheap: no text reading
        idt = state["ident"]
        if not idt["done"] and now >= idt["next_at"]:                             # identification still due
            obs["ident"] = read_ident(img, cfg, known, with_timer=(idt["timer"] is None and idt["tries"] < 2))
        return obs

    # no mission in progress: watch for a new mission, results screens and reward banners
    if "mission" in " ".join(ocr_lines(img, R["load_header"])).lower():           # "Your Mission is ..."
        lines = ocr_lines(img, R["load_name"])
        name = normalize_mission(lines[0], known) if lines else None
        name = name if valid_mission(name, known) else None
        obs["loading_name"] = name or ""
        obs["hud"] = obs["hud_strong"] = True
        obs["fast_start"] = bool(name and name in known)
        obs["evidence"] = "loading screen"
        obs["ident"] = {"timer": None, "box_name": name, "subtitle_name": None}
        return obs
    timer = parse_timer(ocr_lines(img, R["hud_timer"]))
    if timer:                                                                     # a timer = a mission is running
        obs["hud"] = obs["hud_strong"] = True
        obs["evidence"] = "timer"
        obs["ident"] = read_ident(img, cfg, known, with_timer=False)
        obs["ident"]["timer"] = timer
        return obs
    box_name = match_known(ocr_lines(img, R["hud_box"]), known)                   # mission name on top of the objectives
    if box_name:
        obs["hud"] = obs["hud_strong"] = True
        obs["evidence"] = "objectives bar"
        obs["ident"] = {"timer": None, "box_name": box_name, "subtitle_name": None}
        return obs
    if phase == "menu":
        res = parse_results_header(ocr_lines(img, R["res_header"]), cfg, known)
        if res:
            obs["result"], obs["res_mission"], obs["res_zone"], obs["res_level"] = res
            return obs
    obs["banner"], obs["banner_text"] = parse_banner(ocr_lines(img, R["banner"]))
    if obs["banner"] is None and selected_slot(img, cfg) is not None:            # HUD in a mission with no timer
        obs["hud"] = True
        obs["evidence"] = "hotbar"
        obs["ident"] = read_ident(img, cfg, known, with_timer=False)
    return obs


# ---------- screenshot folder ----------
def save_shot(img, cfg, tag):
    os.makedirs(SHOT_DIR, exist_ok=True)
    w = cfg["screenshot_width"]
    if img.width > w:
        img = img.resize((w, int(img.height * w / img.width)))
    path = os.path.join(SHOT_DIR, f"{tag}_{time.strftime('%Y%m%d_%H%M%S')}.jpg")
    img.convert("RGB").save(path, "JPEG", quality=80)
    return path

def cleanup(cfg):
    """Delete our screenshots older than cleanup_after_minutes. Only touches .jpg/.png in SHOT_DIR."""
    if not os.path.isdir(SHOT_DIR):
        return 0
    cutoff = time.time() - cfg["cleanup_after_minutes"] * 60
    removed = 0
    for f in os.listdir(SHOT_DIR):
        p = os.path.join(SHOT_DIR, f)
        if f.lower().endswith((".jpg", ".png", ".mp4")) and os.path.isfile(p) and os.path.getmtime(p) < cutoff:
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass
    return removed


# ---------- mission tracking: every mission is a "session" with an id ----------
def fmt_dur(sec):
    sec = int(sec)
    return f"{sec // 60}m {sec % 60:02d}s"

def stable(state, key, value, need=2):
    """True once the same reading has been seen `need` times in a row (filters OCR noise)."""
    c = state["cand"].get(key)
    c = [c[0], c[1] + 1] if c and c[0] == value else [value, 1]
    state["cand"][key] = c
    return c[1] >= need

def note(text):
    """A line for the Log only (never posted to Discord)."""
    return {"type": "note", "text": text, "color": 0, "shot": None}

def active_session(state):
    sid = state.get("session")
    return next((x for x in state["sessions"] if x["id"] == sid), None) if sid else None

def set_name(state, name):
    state["cur_type"] = name
    sess = active_session(state)
    if sess:
        sess["name"] = name

def apply_ident(state, ident, cfg, now):
    """Use one look at the objectives bar/timer/subtitles. Naming happens at most a few times per mission."""
    s = state["ident"]
    s["tries"] += 1
    if ident.get("timer"):
        s["timer"] = ident["timer"]
    name = ident.get("box_name") or ident.get("subtitle_name")
    if name:
        set_name(state, name)
        s["done"] = True                         # named: never look again for this mission
    elif s["tries"] >= cfg["ident_max_tries"]:
        s["done"] = True                         # give up: the results screen will name it
    elif s["timer"] is None and s["tries"] < 2:
        s["next_at"] = now + cfg["timer_wait_seconds"]   # no timer yet: wait a minute, look once more
    else:
        s["next_at"] = now + cfg["check_every_seconds"]  # timer gave up: objectives/subtitles only

def open_session(state, cfg, now, start=None, name=None, ident=None, why=""):
    """A mission has started: give it the next id."""
    sid = state["next_id"]
    state["next_id"] = sid + 1
    sess = {"id": sid, "name": name, "zone": None, "level": None, "start": start or now, "end": None,
            "status": "active", "result": None, "dur": 0, "why": why}
    state["sessions"].append(sess)
    del state["sessions"][:-30]
    state.update(session=sid, phase="mission", cur_type=name, cur_start=sess["start"], menu_streak=0, need_lobby=False)
    state["hud_run"] = {"since": None, "n": 0}
    state["ident"] = {"done": bool(name), "tries": 0, "next_at": now, "timer": None}
    if ident:
        apply_ident(state, ident, cfg, now)
    return sess

def close_session(state, cfg, now, result=None, name=None, zone=None, level=None):
    """Close the mission in progress, once. result=None means it ended by going back to the menus."""
    sess = active_session(state)
    if sess is None or sess["status"] != "active":
        return []                                # already closed: nothing can be counted twice
    by_result = result is not None
    state.update(phase="results" if by_result else "menu", session=None, cur_type=None, cur_start=None,
                 menu_streak=0, pending=None, need_lobby=by_result, last_end=now)   # leaving via the lobby = lobby already seen
    state["hud_run"] = {"since": None, "n": 0}
    known = known_missions(cfg, state)
    name = name or sess["name"] or "Unknown mission"
    zone, level = zone or sess["zone"], level or sess["level"]
    dur = now - sess["start"]
    sess.update(end=now, name=name, zone=zone, level=level, dur=dur)
    tag = f"#{sess['id']}"
    if dur > cfg["max_mission_minutes"] * 60:
        if not by_result:
            sess["status"] = "dropped"
            return [note(f"Dropped {tag}: it was open for more than {cfg['max_mission_minutes']} minutes.")]
        dur = sess["dur"] = 0                    # a real results screen, but the start time was stale
    need = cfg["min_result_seconds"] if by_result else cfg["min_unknown_seconds"]
    if 0 < dur < need:
        sess["status"] = "discarded"
        return [note(f"Ignored {tag} ({name}): only {fmt_dur(dur)} after it was first seen, too short to be a real mission.")]
    window = cfg["duplicate_window_minutes"] * 60
    if by_result and name != "Unknown mission" and any(
            o is not sess and o["status"] == "completed" and o["end"] and now - o["end"] < window
            and o["name"] == name and o.get("zone") == zone for o in state["sessions"]):
        sess["status"] = "duplicate"
        return [note(f"Ignored {tag}: that {name} was already counted a moment ago.")]
    result = result or "unknown"
    sess.update(status="completed" if by_result else "finished", result=result)
    state[{"win": "wins", "loss": "losses"}.get(result, "unknown")] += 1
    state["seconds"] += dur
    state["by_type"][name] = state["by_type"].get(name, 0) + 1
    state["last"] = {"id": sess["id"], "mission": name, "zone": zone, "level": level, "result": result,
                     "duration": dur, "ts": int(now)}
    if by_result and name != "Unknown mission" and name not in known and len(name.split()) >= 2:
        state["learned"].append(name)            # remember new mission names for next time
    icon, word, color = {"win": ("✅", "Mission complete", 0x2ECC71),
                         "loss": ("❌", "Mission failed", 0xE74C3C),
                         "unknown": ("🏁", "Mission finished", 0x7B5CFF)}[result]
    where = (f" · {zone}" if zone else "") + (f" ({level})" if zone and level else "")
    took = f" ({fmt_dur(dur)})" if dur else ""
    return [{"type": "end", "id": sess["id"], "result": result, "color": color,
             "shot": "current" if by_result else None, "text": f"{icon} **{word}** {tag}: {name}{where}{took}"}]

def process(obs, state, cfg, now):
    """Update state from one observation. Returns events: feed messages (posted) and notes (log only)."""
    ev = []
    sess = active_session(state)
    if sess and now - sess["start"] > cfg["max_mission_minutes"] * 60:             # leftover: forget it quietly
        sess.update(status="dropped", end=now)
        state.update(phase="menu", session=None, cur_type=None, cur_start=None, menu_streak=0)
        ev.append(note(f"Dropped #{sess['id']}: it was open for more than {cfg['max_mission_minutes']} minutes."))
        sess = None
    if obs.get("menu"):
        state["need_lobby"] = False              # back in the lobby: the next mission is allowed to start
    lvl = obs.get("level")
    if lvl and stable(state, "level", lvl) and lvl != state["level"]:
        old, state["level"] = state["level"], lvl
        if old and 0 < lvl - old <= 5:
            ev.append({"type": "level", "color": 0xF1C40F, "shot": None,
                       "text": f"⬆️ Account level **{old} → {lvl}**"})
    hero = obs.get("hero")
    if hero and stable(state, "hero", hero):
        state["hero"] = hero
        if state.get("loadout") and state["loadout"]["hero"] != hero:
            state["loadout"] = None              # the lobby shows a different hero now: the saved loadout is out of date
    if obs.get("loadout"):                       # from the in-game Loadout tab
        state["loadout"] = obs["loadout"]
        state["hero"] = obs["loadout"]["hero"]
        ev.append(note(f"Read your loadout: {obs['loadout']['hero']}"))
    if obs.get("hero_screen") and obs.get("menu_mission"):
        state["pending"] = obs["menu_mission"]   # mission shown on the launch screen

    banner = obs.get("banner")                   # quest / mission-alert reward screens
    if banner in ("quest", "alert"):
        key = f"{banner}:{obs.get('banner_text') or ''}"
        last = state["last_banner"]
        if not last or last[0] != key or now - last[1] > 120:
            if banner == "quest":
                state["quests"] += 1
                ev.append({"type": "quest", "color": 0xF1C40F, "shot": None,
                           "text": f"📜 **Quest complete**: {obs.get('banner_text') or 'Unknown quest'}"})
            else:
                ev.append({"type": "alert", "color": 0xE67E22, "shot": None,
                           "text": "🚨 **Mission alert** rewards collected"})
        state["last_banner"] = [key, now]

    if sess:                                     # ---- a mission is in progress
        ob = obs.get("objectives")
        if ob:                                   # the in-game Objectives tab names it for certain
            sess["zone"], sess["level"] = ob["zone"], ob["level"]
            set_name(state, ob["name"])
            state["ident"]["done"] = True
        if obs.get("result"):                    # VICTORY!/DEFEAT: this closes the mission, once
            ev += close_session(state, cfg, now, obs["result"], obs.get("res_mission"), obs.get("res_zone"),
                                obs.get("res_level"))
        else:
            if obs.get("ident") and not ob:
                apply_ident(state, obs["ident"], cfg, now)
            state["menu_streak"] = state["menu_streak"] + 1 if obs.get("menu") else 0
            if state["menu_streak"] >= 2:        # back in the menus without a results screen
                ev += close_session(state, cfg, now)
        return ev

    # ---- no mission in progress
    if obs.get("result") and state["phase"] != "results" and not state["need_lobby"] \
            and now - state["last_end"] > cfg["recount_guard_minutes"] * 60:
        # a results screen although no start was seen (tracker started late): count it, but only if it isn't a repeat
        open_session(state, cfg, now, name=obs.get("res_mission"), why="results screen only")
        ev += close_session(state, cfg, now, obs["result"], obs.get("res_mission"), obs.get("res_zone"), obs.get("res_level"))
        return ev
    if state["phase"] == "results" and not obs.get("hud"):
        state["menu_streak"] = state["menu_streak"] + 1 if obs.get("menu") else 0
        if state["menu_streak"] >= 2:
            state.update(phase="menu", menu_streak=0)

    run = state["hud_run"]
    if obs.get("hud"):                           # evidence that a mission may have started
        strong = bool(obs.get("hud_strong"))
        if run["since"] is None:
            run.update(since=now, n=1, strong=strong)
        else:
            run["n"] += 1
            run["strong"] = run.get("strong", False) or strong
        need = 1 if obs.get("fast_start") else cfg["start_confirm_checks"] + (0 if run["strong"] else 1)
        # after a mission the lobby has to be seen first, unless the evidence has been solid for a long time
        blocked = state["need_lobby"] and not (run["strong"] and now - run["since"] >= cfg["bypass_seconds"])
        if run["n"] >= need and not blocked:
            ident = obs.get("ident") or {}
            name = ident.get("box_name") or ident.get("subtitle_name") or state["pending"]
            why = obs.get("evidence") or "hotbar"
            sess = open_session(state, cfg, now, start=run["since"], name=name, ident=ident or None, why=why)
            ev.append(note(f"Mission #{sess['id']} started"
                           f"{': ' + sess['name'] if sess['name'] else ''} (seen from the {why})."))
    else:
        state["hud_run"] = {"since": None, "n": 0}
    return ev


# ---------- Discord ----------
def loadout_fields(state):
    lo = state.get("loadout")
    if not lo:
        return []
    head = " ".join(x for x in (lo.get("rarity"), lo.get("class")) if x)
    lines = [f"{lo['hero']}" + (f" · {head}" if head else "")]
    if lo.get("abilities"):
        lines.append("Abilities: " + ", ".join(lo["abilities"]))
    if lo.get("gadgets"):
        lines.append("Gadgets: " + ", ".join(lo["gadgets"]))
    return [{"name": "Hero Loadout", "value": "\n".join(lines), "inline": False}]

def dashboard_embed(state):
    played = state["wins"] + state["losses"] + state["unknown"]
    top = sorted(state["by_type"].items(), key=lambda x: -x[1])[:5]
    top_txt = "\n".join(f"`{i}.` {n} ×{c}" for i, (n, c) in enumerate(top, 1)) or "No data yet"
    weap = sorted(state["weapon_secs"].items(), key=lambda x: -x[1])[:3]
    weap_txt = "\n".join(f"`{i}.` {n} · {fmt_dur(s)}" for i, (n, s) in enumerate(weap, 1)) \
        or "Nothing yet (name your weapons with --learn-weapons)"
    last = state["last"]
    if last:
        res = {"win": "✅ Complete", "loss": "❌ Failed"}.get(last["result"], "🏁 Finished")
        where = f" · {last['zone']}" if last.get("zone") else ""
        d = f" · {fmt_dur(last['duration'])}" if last["duration"] else ""
        tag = f" #{last['id']}" if last.get("id") else ""
        last_txt = f"{res}{tag}: {last['mission']}{where}{d} — <t:{last['ts']}:R>"
    else:
        last_txt = "Nothing yet"
    if state["phase"] == "mission" and state["cur_start"]:
        sid = f"#{state['session']} " if state.get("session") else ""
        now_txt = f"▶️ {sid}{state['cur_type'] or 'Mission in progress'} — started <t:{int(state['cur_start'])}:R>"
    elif state["phase"] == "results":
        now_txt = "🏁 On the results screens"
    else:
        now_txt = "In menus"
    fields = [
        {"name": "Account Level", "value": str(state["level"] or "reading..."), "inline": True},
        {"name": "Hero", "value": state["hero"] or "not seen yet", "inline": True},
        {"name": "Missions Played", "value": str(played), "inline": True},
        {"name": "Results", "value": f"✅ {state['wins']} · ❌ {state['losses']} · ❔ {state['unknown']}", "inline": True},
        {"name": "Time in Missions", "value": fmt_dur(state["seconds"]), "inline": True},
        {"name": "Quests Completed", "value": str(state["quests"]), "inline": True},
        {"name": "Now", "value": now_txt, "inline": False},
    ] + loadout_fields(state) + [
        {"name": "Most Played Missions", "value": top_txt, "inline": False},
        {"name": "Weapons Held Longest", "value": weap_txt, "inline": False},
        {"name": "Latest Mission", "value": last_txt, "inline": False},
    ]
    extra = endurance.dashboard_text(state)
    if extra:
        fields.insert(7, {"name": "Endurance", "value": extra, "inline": False})
    return {"title": "📈 STW Progress", "color": 0x7B5CFF, "fields": fields,
            "footer": {"text": "Auto-updated from screen"},
            "timestamp": datetime.now(timezone.utc).isoformat()}

SILENT = 4096   # Discord's "don't notify" message flag

def upsert_dashboard(webhook, state, bottom=False):
    """Edit the dashboard where it is, or with bottom=True repost it (silently) as the newest message."""
    body = {"embeds": [dashboard_embed(state)], "allowed_mentions": {"parse": []}}
    mid = state.get("dashboard_id")
    if mid and not bottom:
        r = requests.patch(f"{webhook}/messages/{mid}", json=body, timeout=15)
        if r.status_code != 404:
            r.raise_for_status()
            return
    r = requests.post(f"{webhook}?wait=true", json={**body, "flags": SILENT}, timeout=15)  # returns the message ID
    r.raise_for_status()
    state["dashboard_id"] = r.json()["id"]
    if mid and bottom:                              # delete the old one only once the new one is up
        requests.delete(f"{webhook}/messages/{mid}", timeout=15)

def mention(ping):
    """The text and Discord permission for one ping setting. Anything unrecognised pings nobody."""
    ping = str(ping or "").strip()
    if ping in ("@everyone", "everyone"):
        return "@everyone", {"parse": ["everyone"]}
    user = re.sub(r"\D", "", ping)
    if len(user) >= 15:
        return f"<@{user}>", {"users": [user]}
    return "", {"parse": []}

def send(webhook, payload, path=None):
    """Post one message and return its ID."""
    url = f"{webhook}?wait=true"
    if path:
        kind = "video/mp4" if path.endswith(".mp4") else "image/jpeg"
        with open(path, "rb") as fh:
            r = requests.post(url, data={"payload_json": json.dumps(payload)},
                              files={"files[0]": (os.path.basename(path), fh, kind)}, timeout=120)
    else:
        r = requests.post(url, json=payload, timeout=15)
    r.raise_for_status()
    return r.json()["id"]

def publish(webhook, state, cfg, text="", embed=None, path=None, ping=False):
    """Post a message. With ping=True it pings, and the ping is removed from the one that pinged before."""
    who, allowed = mention(cfg["ping"]) if ping else ("", {"parse": []})
    payload = {"content": " ".join(x for x in (who, text) if x), "allowed_mentions": allowed}
    if embed:
        embed = dict(embed)
        if path:
            embed["image"] = {"url": f"attachment://{os.path.basename(path)}"}
        payload["embeds"] = [embed]
    mid = send(webhook, payload, path)
    if ping:
        old = state.get("last_ping")
        state["last_ping"] = {"id": mid, "text": text} if who else None
        if old:
            try:
                requests.patch(f"{webhook}/messages/{old['id']}",
                               json={"content": old["text"], "allowed_mentions": {"parse": []}}, timeout=15)
            except requests.RequestException:
                pass

def urgent_key(obs, state):
    """What on this frame can't wait for the next mission check (it may be gone by then). "" = nothing."""
    parts = []
    if obs.get("result") and state["phase"] != "results":
        parts.append(f"result:{obs['result']}")
    if obs.get("banner") in ("quest", "alert"):
        parts.append(f"banner:{obs['banner']}:{obs.get('banner_text')}")
    if obs.get("fast_start") and not state.get("session"):
        parts.append(f"loading:{obs.get('loading_name')}")
    if obs.get("loadout"):
        parts.append(f"loadout:{obs['loadout']}")
    if obs.get("objectives"):
        parts.append(f"objectives:{obs['objectives']}")
    return "|".join(parts)

# ---------- calibration output ----------
def describe(img, cfg):
    state = load_state()
    state.update(phase="menu")
    known = known_missions(cfg, state)
    obs = observe(img, cfg, state, time.time())
    R = cfg["regions"]
    print(f"Menu bar visible       : {obs['menu']}   (account level read: {obs['level']})")
    print(f"Mission shown in menu  : {obs['menu_mission']}   hero screen: {obs['hero_screen']}  hero: {obs['hero']}")
    print(f"Loading screen mission : {obs['loading_name']!r}  (None = not a loading screen)")
    print(f"Looks like a mission   : {obs['hud']}  (evidence: {obs['evidence']})")
    print(f"In-game menu (Tab)     : {obs['ingame_menu']}  objectives: {obs['objectives']}  loadout: {obs['loadout']}")
    idt = obs["ident"] or read_ident(img, cfg, known, with_timer=True)
    print(f"Mission identification : objectives bar says {idt['box_name']!r}, subtitles say {idt['subtitle_name']!r}, timer {idt['timer']!r}")
    print(f"Subtitles read as      : {ocr_lines(img, R['subtitles'])}")
    print(f"Results screen         : {obs['result']}  mission: {obs['res_mission']}  zone: {obs['res_zone']}  level: {obs['res_level']}")
    print(f"Reward/quest banner    : {obs['banner']}  {obs['banner_text'] or ''}")
    sel = selected_slot(img, cfg)
    lib = load_weapons()
    if obs["hud"] or sel:
        names = {s: match_weapon(img, s, lib, cfg)[0] for s in ("1", "2", "3")}
        print(f"Selected hotbar slot   : {sel}   known weapons by slot: {names}")
    print("\nEverything readable on screen (send me this for screens that aren't detected):")
    print("\n".join(read_lines(img, cfg["scale"])[:60]) or "(nothing readable)")


# ---------- desktop notifications and global hotkeys (Windows) ----------
def toast_xml(title, message):
    return ('<toast><visual><binding template="ToastGeneric"><text>%s</text><text>%s</text>'
            '</binding></visual><audio silent="true"/></toast>' % (escape(title), escape(message)))

def toast_script(title, message):
    xml = toast_xml(title, message).replace("'", "''")      # PowerShell single-quote escaping
    return (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null\n"
        "[Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null\n"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null\n"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument\n"
        "$x.LoadXml('" + xml + "')\n"
        "$t = New-Object Windows.UI.Notifications.ToastNotification $x\n"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
        "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($t)\n")

def notify(title, message, cfg):
    """Quiet desktop notification (toast, no sound). Does nothing off Windows or if turned off."""
    if not cfg.get("notifications", True) or os.name != "nt":
        return
    try:
        enc = base64.b64encode(toast_script(title, message).encode("utf-16-le")).decode()
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                          "-EncodedCommand", enc], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        pass

MODS = {"ctrl": 0x0002, "alt": 0x0001, "shift": 0x0004, "win": 0x0008}

def parse_hotkey(combo):
    """'ctrl+alt+shift+p' -> (modifier flags, virtual-key code)."""
    parts = [p.strip().lower() for p in combo.split("+")]
    if len(parts) < 2:
        raise ValueError("needs at least one modifier")
    mods = 0x4000                                           # MOD_NOREPEAT
    for p in parts[:-1]:
        mods |= MODS[p]
    key = parts[-1]
    if re.fullmatch(r"[a-z0-9]", key):
        return mods, ord(key.upper())
    m = re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", key)
    if m:
        return mods, 0x6F + int(m.group(1))
    raise ValueError(f"unsupported key '{key}'")

def pretty_hotkey(combo):
    return "+".join(p.capitalize() if len(p) > 1 else p.upper() for p in combo.lower().split("+"))

def start_hotkeys(cfg, cmds):
    """Register global hotkeys in a background thread; presses are put on `cmds`.
    Returns (names that registered, combos that failed). Uses the normal Windows RegisterHotKey call,
    so it only reacts to those exact combos (it does not watch your other keys)."""
    if os.name != "nt":
        return [], []
    result = queue.Queue()

    def run():
        user32 = ctypes.windll.user32
        user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        ids, failed = {}, []
        for i, (name, combo) in enumerate(cfg["hotkeys"].items(), 1):
            try:
                mods, vk = parse_hotkey(combo)
                if user32.RegisterHotKey(None, i, mods, vk):
                    ids[i] = name
                else:
                    failed.append(combo)                    # already used by another program
            except Exception:
                failed.append(combo)
        result.put((list(ids.values()), failed))
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and msg.wParam in ids:  # WM_HOTKEY
                cmds.put(ids[msg.wParam])

    threading.Thread(target=run, daemon=True).start()
    try:
        return result.get(timeout=5)
    except queue.Empty:
        return [], list(cfg["hotkeys"].values())

def hotkey_summary(cfg):
    labels = {"pause": "pause/resume", "screenshot": "screenshot now", "dashboard": "refresh dashboard",
              "status": "status", "scan": "check the screen now", "quit": "quit"}
    return " · ".join(f"{pretty_hotkey(cfg['hotkeys'][k])} {v}" for k, v in labels.items() if k in cfg["hotkeys"])

def status_line(state, focused, paused):
    played = state["wins"] + state["losses"] + state["unknown"]
    if state["phase"] == "mission" and state["cur_start"]:
        now_txt = f"in {state['cur_type'] or 'a mission'} for {fmt_dur(time.time() - state['cur_start'])}"
    elif state["phase"] == "results":
        now_txt = "on the results screens"
    else:
        now_txt = "in menus"
    return (f"{'Paused' if paused else 'Running'} · {played} missions · {state['quests']} quests · "
            f"{now_txt} · Fortnite {'active' if focused else 'not in focus'}")


# ---------- the tracker (used by the command line and by the app) ----------
class Tracker:
    """The screen-checking loop. Call run() (it blocks) from a thread; control it with command() / stop()."""

    def __init__(self, cfg, webhook, cmds=None, log=print, debug=False):
        self.cfg, self.webhook, self.debug, self.log = cfg, webhook, debug, log
        self.cmds = cmds if cmds is not None else queue.Queue()
        self.state = load_state()
        reset_transient(self.state)
        self.lib = load_weapons()
        self.paused, self.running, self.focused, self.stop_requested = False, False, False, False
        self.status = "stopped"                 # stopped / running / paused / waiting for Fortnite
        self.last_sig, self.last_shot, self.last_clean = "", 0.0, 0.0
        self.last_hud, self.last_status, self.hud_now, self.seen_fortnite = None, time.time(), True, False
        self.next_logic, self.last_urgent, self.recorder = 0.0, "", None
        self.window, self.discord = None, threading.RLock()
        self.problem, self.logged_problem = "", None

    def command(self, name):
        self.cmds.put(name)

    def stop(self):
        self.stop_requested = True
        self.running = False
        self.cmds.put("wake")                    # wakes the wait so it stops right away

    def reload_weapons(self):
        self.lib = load_weapons()

    def run(self):
        self.running, self.paused, self.status = True, False, "running"
        try:
            if self.cfg["track_when_tabbed_out"] and os.name == "nt":
                try:
                    self.window = wincap.GameWindow()
                except Exception as e:
                    self.log(f"Can't track while tabbed out ({e}). Tracking only while Fortnite is in front.")
            if self.cfg["record_clips"]:
                self.recorder = Recorder(self.cfg, self._picture, self.log)
                self.recorder.start()
            with (getattr(mss, "MSS", None) or mss.mss)() as sct:
                self._loop(sct)
        finally:
            if self.recorder:
                self.recorder.stop()
            if self.window:
                self.window.stop()
            self.running, self.status = False, "stopped"
            save_state(self.state)
            notify("STW Tracker stopped", "No longer tracking.", self.cfg)
            self.log("Stopped.")

    def _picture(self, sct):
        """The game's picture, or None when there is nothing that may be read or recorded."""
        if self.paused:
            return None
        if os.name == "nt":
            hwnd = wincap.find_fortnite()
            front = wincap.is_in_front(hwnd)
        else:
            hwnd, front = None, "fortnite" in (foreground_title() or "").lower()
        if self.window:                              # the Fortnite window itself, tabbed out or not
            img = self.window.grab(hwnd)
            self.problem = self.window.problem
            if img is not None and not (front and img.getbbox() is None):
                return img
            if not front:
                return None
            return grab(sct, self.cfg)               # backup: the game is in front, so the screen is the game
        if not front and (self.cfg["only_when_fortnite_focused"] or self.cfg["track_when_tabbed_out"]):
            self.problem = "Fortnite isn't the active window"
            return None
        self.problem = ""
        return grab(sct, self.cfg)

    def _endurance(self, img, now):
        """Follow an Endurance run. Returns True while one is on screen or just ended."""
        cfg, state, webhook = self.cfg, self.state, self.webhook
        was = state.get("endurance")
        r = endurance.read(img, ocr_lines, bool(was))
        last = state.get("endurance_last")
        if not was and r["wave"] is None:
            if not (last and not last.get("score") and now - last["end"] < 180):
                return False
            r = endurance.read(img, ocr_lines, True)          # the score screen follows the splash
            r.update(wave=None, knocked=False, completed=None)
        menu = False
        if was and r["wave"] is None:
            tabs = " ".join(ocr_lines(img, cfg["regions"]["tabs"])).lower()
            menu = sum(k in tabs for k in ("quests", "armory", "locker", "shop", "exchange")) >= 3
        events = endurance.update(state, r, menu, cfg, now)
        run = state.get("endurance")
        sess = active_session(state)
        if run and sess:                                      # seen first as a normal mission: not one
            sess.update(status="dropped", end=now)
        if run or events:
            state.update(phase="results" if not run else "menu", session=None, cur_type=None, cur_start=None,
                         menu_streak=0, need_lobby=not run)
        for e in events:
            path = save_shot(img, cfg, "endurance") if e["shot"] else None
            with self.discord:
                publish(webhook, state, cfg, embed={"description": e["text"], "color": e["color"]},
                        path=path, ping=e["ping"])
            self.log(e["text"])
            if e["ping"] and not e["end"]:
                notify("Endurance", e["text"].replace("*", ""), cfg)
            if e["end"] and self.recorder and path:
                threading.Thread(target=self._clip, args=(e["text"],), daemon=True).start()
        if run and cfg["screenshot_every_minutes"] > 0 and now - self.last_shot >= cfg["screenshot_every_minutes"] * 60:
            path = save_shot(img, cfg, "progress")
            with self.discord:
                publish(webhook, state, cfg, embed={"description": f"📸 Endurance · wave {run['wave']}/30",
                                                    "color": 0x7B5CFF}, path=path, ping=True)
            self.last_shot, events = now, events + [None]
        sig = endurance.dashboard_text(state)
        if events or sig != self.last_sig:
            with self.discord:
                upsert_dashboard(webhook, state, bottom=bool(events))
            self.last_sig = sig
            save_state(state)
        cleanup(cfg)
        return bool(run or events)

    def _clip(self, text):
        """Wait for the end of the clip, encode it, post it and delete it. Runs beside the tracker."""
        rec = self.recorder
        if rec.stopping.wait(self.cfg["clip_after_seconds"]):
            return
        try:
            path = write_clip(rec.snapshot(), os.path.join(SHOT_DIR, f"clip_{time.strftime('%Y%m%d_%H%M%S')}.mp4"))
            if not path:
                self.log("No clip to send.")
                return
            with self.discord:
                publish(self.webhook, self.state, self.cfg, f"🎬 {text}", path=path, ping=True)
                upsert_dashboard(self.webhook, self.state, bottom=True)
            os.remove(path)
            self.log("Mission clip sent.")
        except Exception as e:                   # a failed upload stays on disk until the normal cleanup
            self.log(f"Couldn't send the clip: {e}")

    def _loop(self, sct):
        cfg, state = self.cfg, self.state
        try:
            upsert_dashboard(self.webhook, state, bottom=True)
        except Exception as e:
            self.log(f"Couldn't reach Discord with that webhook: {e}")
            return
        self.last_sig = json.dumps(dashboard_embed(state)["fields"], sort_keys=True)
        save_state(state)
        self.last_status = time.time()
        while self.running:
            try:
                began = time.time()
                self._tick(sct)
                self._wait(max(0.1, self.cfg["live_check_seconds"] - (time.time() - began)), sct)
            except KeyboardInterrupt:
                self.running = False
            except Exception as e:               # keep running through hiccups (network, OCR)
                self.log(f"Error: {e}")
                self._wait(cfg["check_every_seconds"], sct)

    def _interval(self):
        fast = self.state["phase"] == "results" or (self.state["phase"] == "mission" and not self.hud_now)
        return self.cfg["fast_check_every_seconds"] if fast else self.cfg["check_every_seconds"]

    def _tick(self, sct):
        cfg, state, webhook, log = self.cfg, self.state, self.webhook, self.log
        now = time.time()
        full = self._picture(sct)                               # check frame: held in memory only
        self.focused = focused = full is not None
        problem = "" if focused or self.paused else self.problem
        if problem != self.logged_problem:                      # say why, once per change
            if problem:
                log(f"Not tracking: {problem}.")
            elif focused:
                log(f"Reading Fortnite ({full.width}x{full.height}).")
            self.logged_problem = problem
        if self.paused:
            self.status = "paused"
        elif focused:
            self.status = "running"
            if not self.seen_fortnite:
                notify("Fortnite detected", "Tracking is active.", cfg)
                self.seen_fortnite = True
            if cfg["endurance_watch"] and self._endurance(full, now):
                return                               # a run is followed here, not by the mission logic
            obs = observe(full, cfg, state, now)
            # The screen is read all the time, but the mission logic counts checks ("seen twice in a row"),
            # so it keeps its own slower pace unless something short-lived is on screen.
            key = urgent_key(obs, state)
            urgent = bool(key) and key != self.last_urgent
            self.last_urgent = key
            if not urgent and now < self.next_logic:
                return
            self.hud_now = obs["hud"]
            if self.debug:
                log(f"{time.strftime('%H:%M:%S')} {state['phase']} {({k: v for k, v in obs.items() if v})}")
            events = process(obs, state, cfg, now)
            if obs["hud"] and state["phase"] == "mission":          # time-held per weapon
                sel = selected_slot(full, cfg)
                if sel in ("1", "2", "3") and self.last_hud:
                    name, _ = match_weapon(full, sel, self.lib, cfg)
                    name = name or f"Unnamed weapon (slot {sel})"
                    dt = min(now - self.last_hud, cfg["check_every_seconds"] * 3 + 5)
                    state["weapon_secs"][name] = state["weapon_secs"].get(name, 0) + dt
                self.last_hud = now
            else:
                self.last_hud = None
            dirty = False                                           # True: the dashboard is no longer last
            for e in events:
                if e["type"] == "note":                             # log only, never posted
                    log(e["text"])
                    continue
                path = save_shot(full, cfg, "result") \
                    if e.get("shot") == "current" and cfg["attach_result_screenshot"] else None
                with self.discord:
                    publish(webhook, state, cfg, embed={"description": e["text"], "color": e["color"]}, path=path)
                    dirty = True
                log(e["text"])
                if e["type"] == "end" and e.get("shot") == "current" and self.recorder:
                    threading.Thread(target=self._clip, args=(e["text"],), daemon=True).start()
            every = cfg["screenshot_every_minutes"]
            if every and now - self.last_shot >= every * 60:        # the only periodic screenshot that is posted
                path = save_shot(full, cfg, "progress")
                played = state["wins"] + state["losses"] + state["unknown"]
                with self.discord:
                    publish(webhook, state, cfg, embed={"description": f"📸 Progress snapshot · {played} missions played",
                                                        "color": 0x7B5CFF}, path=path, ping=True)
                    dirty = True
                self.last_shot = now
            sig = json.dumps(dashboard_embed(state)["fields"], sort_keys=True)
            if dirty or sig != self.last_sig:
                with self.discord:
                    upsert_dashboard(webhook, state, bottom=dirty)
                self.last_sig = sig
            save_state(state)
            self.next_logic = now + self._interval()
        else:
            self.status = "waiting for Fortnite"
            if self.debug:
                log("Skipping: Fortnite is closed, minimised or not visible.")
        if now - self.last_clean >= 60:
            n = cleanup(cfg)
            if n and self.debug:
                log(f"Cleaned up {n} old screenshot(s)")
            self.last_clean = now
        every_min = cfg["status_toast_every_minutes"]
        if every_min and now - self.last_status >= every_min * 60:
            notify("STW Tracker is " + ("paused" if self.paused else "running"),
                   status_line(state, focused, self.paused), cfg)
            self.last_status = now

    def _wait(self, interval, sct):
        """Wait for the next check; commands (hotkeys / buttons) are handled at once without an extra check."""
        deadline = time.time() + interval
        while self.running:
            remaining = deadline - time.time()
            if remaining <= 0:
                break
            try:
                cmd = self.cmds.get(timeout=remaining)
            except queue.Empty:
                break
            try:
                self._handle(cmd, sct)
            except Exception as e:
                self.log(f"Error: {e}")

    def _handle(self, cmd, sct):
        cfg, state, webhook = self.cfg, self.state, self.webhook
        if cmd == "pause":
            self.paused = not self.paused
            self.last_hud = None
            self.status = "paused" if self.paused else "running"
            notify("STW Tracker " + ("paused" if self.paused else "resumed"),
                   "Not reading the screen." if self.paused else "Tracking again.", cfg)
        elif cmd == "screenshot":
            img = self._picture(sct)
            if img is None:
                self.log("No snapshot: Fortnite isn't visible, or the tracker is paused.")
                return
            path = save_shot(img, cfg, "manual")
            with self.discord:
                publish(webhook, state, cfg, embed={"description": "📸 Manual snapshot", "color": 0x7B5CFF},
                        path=path, ping=True)
                upsert_dashboard(webhook, state, bottom=True)
            self.log("Manual snapshot sent.")
            notify("Snapshot sent", "Posted to your Discord channel.", cfg)
        elif cmd == "dashboard":
            upsert_dashboard(webhook, state)
            self.last_sig = json.dumps(dashboard_embed(state)["fields"], sort_keys=True)
            self.log("Dashboard refreshed.")
            notify("Dashboard refreshed", "Updated in Discord.", cfg)
        elif cmd == "status":
            notify("STW Tracker is " + ("paused" if self.paused else "running"),
                   status_line(state, self.focused, self.paused), cfg)
        elif cmd == "scan" and not self.paused:
            self.log("Checking the screen now.")
            self.next_logic = 0
            self._tick(sct)
        elif cmd == "reset_stats":
            reset_stats(state)
            upsert_dashboard(webhook, state)
            self.last_sig = json.dumps(dashboard_embed(state)["fields"], sort_keys=True)
            self.log("Stats reset.")
        elif cmd == "quit":
            self.stop_requested = True
            self.running = False


def startup_message(cfg, registered, failed):
    msg = hotkey_summary(cfg) if registered else "No hotkeys available."
    if failed:
        msg += "  (Couldn't register: " + ", ".join(pretty_hotkey(c) for c in failed) + " - already used by another program)"
    return msg


# ---------- main (command line) ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--image")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--learn-weapons", action="store_true")
    ap.add_argument("--notify-test", action="store_true")
    ap.add_argument("--set-level", type=int)
    ap.add_argument("--reset-stats", action="store_true")
    args = ap.parse_args()
    cfg = load_config()
    state = load_state()

    if args.set_level is not None:
        state["level"] = args.set_level
        save_state(state)
        print(f"Level set to {args.set_level}. It shows on the dashboard at the next update.")
        return
    if args.reset_stats:
        reset_stats(state)
        reset_transient(state)
        save_state(state)
        print("Stats reset (level and hero are kept).")
        return
    if args.image:
        describe(Image.open(args.image).convert("RGB"), cfg)
        return
    if args.notify_test:
        notify("STW Tracker test", "If you can see this, desktop notifications work.", cfg)
        print("Sent a test notification (Windows only). Hotkeys:", hotkey_summary(cfg))
        print("If you saw nothing, check Windows Focus assist / Do not disturb and notification settings.")
        return
    if args.learn_weapons or args.test:
        with (getattr(mss, "MSS", None) or mss.mss)() as sct:
            if args.learn_weapons:
                learn_weapons(sct, cfg)
                return
            print("Switch to Fortnite now. Capturing in 5 seconds...")
            time.sleep(5)
            img = grab(sct, cfg)
            img.save(os.path.join(BASE, "test_frame.png"))
            print(f"Active window title: {foreground_title()!r}  (should contain 'Fortnite')")
            print(f"Screen size: {img.size}  (this is tuned for 1920x1080)\n")
            describe(img, cfg)
            return

    webhook = (cfg.get("webhook_url") or os.environ.get("DISCORD_WEBHOOK_URL", "")).strip().rstrip("/")
    if not webhook:
        print("No webhook set. Put it in config.json (\"webhook_url\") or set DISCORD_WEBHOOK_URL.")
        return
    tracker = Tracker(cfg, webhook, debug=args.debug)
    registered, failed = start_hotkeys(cfg, tracker.cmds)
    notify("STW Tracker is running", startup_message(cfg, registered, failed), cfg)
    print("Running. Press Ctrl+C to stop.\nHotkeys:", hotkey_summary(cfg))
    print(f"Checking the screen every {cfg['check_every_seconds']}s (check frames are never saved or posted).")
    if failed:
        print("Couldn't register (used by another program):", ", ".join(failed))
    tracker.run()


if __name__ == "__main__":
    main()
