"""
Project Storm Shield: a desktop window around the screen tracker (live stats, settings, weapons, log).

Run it with:   python stw_app.py      (or double-click start_app.bat)
screen_tracker.py must sit in the same folder.
"""
import copy
import os
import queue
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import font as tkfont
from tkinter import messagebox, ttk

import mss
import requests
from PIL import ImageTk

import screen_tracker as st

APP_TITLE = "Project Storm Shield"
APP_VERSION = "1.3.1"

PALETTES = {
    "dark": dict(bg="#12101c", side="#0c0a14", card="#1b1829", card2="#252135", hover="#2f2a45", border="#2d2944",
                 text="#ece9f7", muted="#9a96b4", accent="#7b5cff", accent_hover="#957cff", on_accent="#ffffff",
                 good="#3ddc97", warn="#ffb454", bad="#ff6b6b", entry="#14121f"),
    "light": dict(bg="#f2f1f9", side="#ffffff", card="#ffffff", card2="#ecebf6", hover="#e1dff0", border="#dbd8ec",
                  text="#1d1b2b", muted="#6b6884", accent="#6c4cf0", accent_hover="#5a3ae0", on_accent="#ffffff",
                  good="#1f9d6b", warn="#c97800", bad="#d64545", entry="#ffffff"),
}

PAGES = [("Dashboard", "Live progress from your game"),
         ("Endurance", "Your Storm Shield Endurance runs"),
         ("Settings", "Everything the tracker can do, in one place"),
         ("Advanced", "Screen areas the tracker reads"),
         ("Weapons", "Teach the tracker your weapons"),
         ("Log", "What the tracker is doing")]

# ---------------------------------------------------------------- settings layout
# (config key, label, kind, options)   kinds: int float bool text secret csv lines map hotkey choice
SETTINGS = [
    ("Discord", [
        ("webhook_url", "Webhook URL", "secret",
         {"help": "Where the tracker posts. Anyone with this link can post in your channel, so keep it private. "
                  "Applies the next time you press Start."}),
    ]),
    ("Checking the screen", [
        ("check_every_seconds", "Check the screen every (seconds)", "int",
         {"min": 5, "help": "Check screenshots are kept in memory only: never saved, never posted."}),
        ("fast_check_every_seconds", "Check faster while a mission may be ending (seconds)", "int",
         {"min": 2, "help": "Used when the in-mission screen disappears and on the results screens. Set it equal to the "
                            "normal value to turn this off."}),
        ("live_check_seconds", "Live watching: read the screen every (seconds)", "float",
         {"min": 0.3, "help": "Results and reward screens are caught at this speed. Higher = less CPU."}),
        ("track_when_tabbed_out", "Keep tracking while tabbed out", "bool",
         {"help": "Captures only the Fortnite window. It can't be minimised."}),
        ("only_when_fortnite_focused", "If that is off: only check while Fortnite is the active window", "bool", {}),
        ("monitor", "Monitor number", "int", {"min": 1, "help": "1 = your main monitor."}),
        ("max_mission_minutes", "A mission can't last longer than (minutes)", "int",
         {"min": 10, "help": "Anything older is treated as left over from an earlier session and is not counted."}),
        ("timer_wait_seconds", "No timer found: wait this long, then look once more (seconds)", "int", {"min": 0}),
        ("ident_max_tries", "Give up naming a mission after (tries)", "int",
         {"min": 1, "help": "The results screen names the mission anyway."}),
    ]),
    ("Counting missions once", [
        ("start_confirm_checks", "Checks in a row that must show a mission before it counts as started", "int",
         {"min": 1, "max": 6, "help": "Every mission gets an id (#1, #2...) when it starts and is counted once, when it ends."}),
        ("min_result_seconds", "Ignore a victory screen sooner than this after a mission was first seen (seconds)", "int",
         {"min": 0, "help": "A victory screen a few seconds after a \"start\" means the start was false."}),
        ("min_unknown_seconds", "A mission that ends without a results screen must last at least (seconds)", "int", {"min": 0}),
        ("duplicate_window_minutes", "Don't count the same mission in the same zone twice within (minutes)", "int", {"min": 0}),
        ("bypass_seconds", "After a mission, allow a new one without seeing the lobby after this much solid evidence (seconds)", "int",
         {"min": 30, "help": "Normally the lobby has to be seen between two missions."}),
        ("recount_guard_minutes", "Ignore a results screen if a mission was counted less than this long ago (minutes)", "int",
         {"min": 0, "help": "Only used if a mission start was never seen."}),
    ]),
    ("Endurance", [
        ("endurance_watch", "Watch Storm Shield Endurance runs", "bool",
         {"help": "Wave progress, wargame warnings and knocked-down pings. It only reads the screen."}),
    ]),
    ("Mission clips", [
        ("record_clips", "Post a short video when a mission ends", "bool",
         {"help": "The last seconds are held in memory. The file is deleted once it is sent."}),
        ("clip_seconds", "Clip length (seconds)", "int", {"min": 5}),
        ("clip_after_seconds", "Seconds recorded after the results screen appears", "int", {"min": 0}),
        ("clip_fps", "Frames per second", "int", {"min": 2}),
        ("clip_width", "Clip width (pixels)", "int", {"min": 320}),
    ]),
    ("Screenshots", [
        ("ping", "Newest screenshot or clip pings", "text",
         {"help": "@everyone, your Discord user ID (a long number), or empty for no pings."}),
        ("screenshot_every_minutes", "Post a progress screenshot every (minutes)", "int",
         {"min": 0, "help": "0 = off. These are the only periodic screenshots posted to Discord."}),
        ("attach_result_screenshot", "Attach the results screen to the mission-complete message", "bool", {}),
        ("screenshot_width", "Width of posted screenshots (pixels)", "int", {"min": 320, "help": "Smaller = lighter."}),
        ("cleanup_after_minutes", "Delete saved screenshots older than (minutes)", "int", {"min": 1}),
    ]),
    ("Notifications and appearance", [
        ("notifications", "Show desktop notifications", "bool", {"help": "Running / paused / stopped. No sound."}),
        ("status_toast_every_minutes", "\"Still running\" reminder every (minutes)", "int", {"min": 0, "help": "0 = off."}),
        ("theme", "Window theme", "choice", {"choices": ["dark", "light"], "help": "Applies after restarting the app."}),
    ]),
    ("Keyboard shortcuts", [
        ("hotkeys.pause", "Pause / resume", "hotkey", {"help": "Like ctrl+alt+shift+p. Changes apply after restarting the app."}),
        ("hotkeys.screenshot", "Send a screenshot now", "hotkey", {}),
        ("hotkeys.dashboard", "Refresh the Discord dashboard", "hotkey", {}),
        ("hotkeys.status", "Show a status notification", "hotkey", {}),
        ("hotkeys.scan", "Check the screen right now", "hotkey",
         {"help": "Handy while the in-game menu (Tab) is open: it reads your mission and hero loadout."}),
        ("hotkeys.quit", "Stop tracking", "hotkey", {}),
    ]),
    ("What to look for", [
        ("win_words", "Words on a won mission (comma separated)", "csv", {}),
        ("loss_words", "Words on a lost mission (comma separated)", "csv",
         {"help": "Not confirmed yet. A mission with an unrecognised result is counted as finished."}),
        ("zones", "Zones (comma separated)", "csv", {}),
        ("mission_types", "Mission names (one per line)", "lines",
         {"height": 7, "help": "Used to read the objectives bar. Unknown missions are still recorded from the results screen."}),
        ("subtitle_hints", "Subtitle hints (one per line: words = Mission)", "map",
         {"height": 4, "help": "Backup for naming a mission when there is no timer, e.g.  evacuate the survivors = Rescue the Survivors"}),
    ]),
]
REGION_NAMES = {
    "tabs": "Menu tab bar", "level": "Account level (menus)", "menu_mission": "Mission name (map / lobby)",
    "hero_label": "Hero loadout label", "hero_name": "Hero name", "hero_icon": "Hero role icon", "load_header": "Loading screen title",
    "load_name": "Loading screen mission name", "hud_timer": "Mission timer", "hud_box": "Objectives bar",
    "subtitles": "Subtitles", "res_header": "Results header (VICTORY!)", "banner": "Reward / quest banner",
    "igm_tabs": "In-game menu tabs (Tab)", "igm_panel": "Objectives tab: mission panel",
    "ld_card": "Loadout tab: hero rarity / class", "ld_name": "Loadout tab: hero name", "ld_icon": "Loadout tab: role icon",
    "ld_ab1": "Loadout tab: ability 1", "ld_ab2": "Loadout tab: ability 2", "ld_ab3": "Loadout tab: ability 3",
    "ld_g1": "Loadout tab: gadget 1", "ld_g2": "Loadout tab: gadget 2",
}
HOTBAR_NAMES = {"F": "Pickaxe slot", "1": "Weapon slot 1", "2": "Weapon slot 2", "3": "Weapon slot 3"}
SHORTCUT_LABELS = [("pause", "Pause / resume"), ("scan", "Check the screen now"), ("screenshot", "Send a screenshot"),
                   ("dashboard", "Refresh the Discord dashboard"), ("status", "Show status"), ("quit", "Stop tracking")]
RESULT_WORDS = {"win": "Won", "loss": "Lost", "unknown": "Finished"}


def short_dur(sec):
    sec = int(sec)
    return f"{sec // 3600}h {sec % 3600 // 60:02d}m" if sec >= 3600 else st.fmt_dur(sec)


def now_text(state):
    if state["phase"] == "mission" and state["cur_start"]:
        sid = f"#{state['session']} " if state.get("session") else ""
        return f"In a mission: {sid}{state['cur_type'] or 'not named yet'} (since {datetime.fromtimestamp(state['cur_start']):%H:%M})"
    if state["phase"] == "results":
        return "On the results screens"
    return "In menus"


def last_text(state):
    last = state["last"]
    if not last:
        return "Nothing yet"
    res = {"win": "Complete", "loss": "Failed"}.get(last["result"], "Finished")
    where = f" · {last['zone']}" if last.get("zone") else ""
    dur = f" · {st.fmt_dur(last['duration'])}" if last.get("duration") else ""
    tag = f" #{last['id']}" if last.get("id") else ""
    return f"{res}{tag}: {last['mission']}{where}{dur} (at {datetime.fromtimestamp(last['ts']):%H:%M})"


def loadout_text(state):
    lo = state.get("loadout")
    if not lo:
        return state["hero"] or "Not read yet. Open the in-game menu (Tab) > Loadout while the tracker runs, then press Check screen now."
    head = " ".join(x for x in (lo.get("rarity"), lo.get("class")) if x)
    lines = [lo["hero"] + (f"  ·  {head}" if head else "")]
    if lo.get("abilities"):
        lines.append("Abilities: " + ", ".join(lo["abilities"]))
    if lo.get("gadgets"):
        lines.append("Gadgets: " + ", ".join(lo["gadgets"]))
    return "\n".join(lines)


# ---------------------------------------------------------------- one settings row
class Field:
    def __init__(self, parent, key, label, kind, c, fonts, **opts):
        self.key, self.label, self.kind, self.opts = key, label, kind, opts
        bg = c["card"]
        self.frame = f = tk.Frame(parent, bg=bg)
        f.columnconfigure(0, minsize=330)
        f.columnconfigure(1, weight=1)
        tk.Label(f, text=label, bg=bg, fg=c["text"], font=fonts["base"], anchor="nw", justify="left",
                 wraplength=310).grid(row=0, column=0, sticky="nw", padx=(0, 16), pady=(12, 0))
        self.var = None
        if kind == "bool":
            self.var = tk.BooleanVar()
            ttk.Checkbutton(f, variable=self.var, style="Card.TCheckbutton").grid(row=0, column=1, sticky="w", pady=(12, 0))
        elif kind in ("lines", "map"):
            self.widget = tk.Text(f, height=opts.get("height", 5), width=44, wrap="none", relief="flat", bg=c["entry"],
                                  fg=c["text"], insertbackground=c["text"], highlightthickness=1,
                                  highlightbackground=c["border"], highlightcolor=c["accent"], font=fonts["base"], padx=8, pady=6)
            self.widget.grid(row=0, column=1, sticky="ew", pady=(12, 0))
        elif kind == "choice":
            self.var = tk.StringVar()
            ttk.Combobox(f, textvariable=self.var, values=opts["choices"], state="readonly", width=14).grid(
                row=0, column=1, sticky="w", pady=(12, 0))
        else:
            self.var = tk.StringVar()
            narrow = kind in ("int", "float", "hotkey")
            e = ttk.Entry(f, textvariable=self.var, width=22 if narrow else 44, show="•" if kind == "secret" else "")
            e.grid(row=0, column=1, sticky="w" if narrow else "ew", pady=(12, 0))
            if kind == "secret":
                self.show = tk.BooleanVar(value=False)
                ttk.Checkbutton(f, text="Show", variable=self.show, style="Card.TCheckbutton",
                                command=lambda: e.config(show="" if self.show.get() else "•")).grid(row=0, column=2, padx=(8, 0), pady=(12, 0))
        if opts.get("help"):
            tk.Label(f, text=opts["help"], bg=bg, fg=c["muted"], font=fonts["small"], wraplength=680, justify="left",
                     anchor="w").grid(row=1, column=0, columnspan=3, sticky="w", pady=(3, 0))

    def set(self, value):
        k = self.kind
        if k == "bool":
            self.var.set(bool(value))
        elif k == "csv":
            self.var.set(", ".join(value))
        elif k == "lines":
            self.widget.delete("1.0", "end"); self.widget.insert("1.0", "\n".join(value))
        elif k == "map":
            self.widget.delete("1.0", "end"); self.widget.insert("1.0", "\n".join(f"{a} = {b}" for a, b in value.items()))
        else:
            self.var.set("" if value is None else str(value))

    def get(self):
        k, lab = self.kind, self.label
        if k == "bool":
            return bool(self.var.get())
        if k in ("text", "secret", "choice"):
            return self.var.get().strip()
        if k in ("int", "float"):
            try:
                v = int(self.var.get().strip()) if k == "int" else float(self.var.get().strip())
            except ValueError:
                raise ValueError(f"\"{lab}\" must be a whole number.")
            if self.opts.get("min") is not None and v < self.opts["min"]:
                raise ValueError(f"\"{lab}\" must be at least {self.opts['min']}.")
            if self.opts.get("max") is not None and v > self.opts["max"]:
                raise ValueError(f"\"{lab}\" must be at most {self.opts['max']}.")
            return v
        if k == "csv":
            return [x.strip() for x in self.var.get().split(",") if x.strip()]
        lines = [l.strip() for l in self.widget.get("1.0", "end").splitlines() if l.strip()] if k in ("lines", "map") else []
        if k == "lines":
            return lines
        if k == "map":
            out = {}
            for l in lines:
                if "=" not in l:
                    raise ValueError(f"\"{lab}\": each line needs the form  words = Mission  (problem: \"{l}\").")
                a, b = l.split("=", 1)
                if a.strip() and b.strip():
                    out[a.strip().lower()] = b.strip()
            return out
        if k == "hotkey":
            v = self.var.get().strip().lower().replace(" ", "")
            try:
                st.parse_hotkey(v)
            except Exception as e:
                raise ValueError(f"\"{lab}\": {e}. Use something like ctrl+alt+shift+p.")
            return v
        raise ValueError(f"unknown field kind {k}")


# ---------------------------------------------------------------- the window
class App(tk.Tk):
    def _set_icon(self):
        folder = os.path.join(st.RES, "assets")
        try:
            if sys.platform == "win32":
                self.iconbitmap(default=os.path.join(folder, "icon.ico"))       # default= covers dialogs too
            else:
                self._icon = tk.PhotoImage(file=os.path.join(folder, "icon.png"))
                self.iconphoto(True, self._icon)
        except tk.TclError:
            pass                                                                # missing icon: keep the standard one

    def __init__(self):
        super().__init__()
        self.cfg = st.load_config()
        self.c = PALETTES.get(self.cfg.get("theme"), PALETTES["dark"])
        self.title(APP_TITLE)
        self._set_icon()
        self.geometry("1120x740")
        self.minsize(1040, 640)
        self.configure(bg=self.c["bg"])
        self._setup_fonts()
        self._setup_style()

        self.cmds = queue.Queue()
        self.log_q = queue.Queue()
        self.tracker = None
        self.thread = None
        self._state_cache, self._state_at = st.load_state(), 0.0
        self._thumbs = []
        self.hk_registered, self.hk_failed = st.start_hotkeys(self.cfg, self.cmds)

        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self._build_sidebar()
        main = tk.Frame(self, bg=self.c["bg"])
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        self._build_header(main)
        self.nb = ttk.Notebook(main, style="Hidden.TNotebook")
        self.nb.grid(row=1, column=0, sticky="nsew", padx=(24, 12), pady=(6, 14))
        self._build_dashboard()
        self._build_endurance()
        self._build_settings()
        self._build_advanced()
        self._build_weapons()
        self._build_log()
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self._page_changed())

        self._fill_all(self.cfg)
        self._render_shortcuts()
        self.refresh_weapons()
        self._page_changed()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        if self.hk_failed:
            self.log("Couldn't register these shortcuts (already used by another program): " + ", ".join(self.hk_failed))
        self.after(500, self.poll)

    # ---- look
    def _setup_fonts(self):
        fam = "Segoe UI" if "Segoe UI" in set(tkfont.families(self)) else tkfont.nametofont("TkDefaultFont").actual("family")
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            tkfont.nametofont(name).configure(family=fam, size=10)
        self.f = {"base": (fam, 10), "small": (fam, 9), "bold": (fam, 10, "bold"), "h1": (fam, 19, "bold"),
                  "h2": (fam, 11, "bold"), "tile": (fam, 22, "bold"), "brand": (fam, 15, "bold"), "pill": (fam, 10, "bold")}

    def _setup_style(self):
        c, f = self.c, self.f
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=c["bg"], foreground=c["text"], fieldbackground=c["entry"], bordercolor=c["border"],
                    lightcolor=c["border"], darkcolor=c["border"], troughcolor=c["card2"], focuscolor=c["card2"],
                    font=f["base"], relief="flat")
        s.configure("TFrame", background=c["bg"])
        s.configure("TLabel", background=c["bg"], foreground=c["text"])
        # buttons: flat "ghost" by default, filled accent for the main action
        s.configure("TButton", background=c["card2"], foreground=c["text"], padding=(16, 9), borderwidth=0, focusthickness=0,
                    focuscolor=c["card2"], font=f["bold"])
        s.map("TButton", background=[("disabled", c["card2"]), ("pressed", c["hover"]), ("active", c["hover"])],
              foreground=[("disabled", c["muted"])])
        s.configure("Accent.TButton", background=c["accent"], foreground=c["on_accent"], focuscolor=c["accent"])
        s.map("Accent.TButton", background=[("disabled", c["card2"]), ("pressed", c["accent_hover"]), ("active", c["accent_hover"])],
              foreground=[("disabled", c["muted"])])
        s.configure("Small.TButton", padding=(10, 5), font=f["small"])
        # inputs
        s.configure("TEntry", fieldbackground=c["entry"], foreground=c["text"], insertcolor=c["text"], padding=7,
                    bordercolor=c["border"], lightcolor=c["border"], darkcolor=c["border"])
        s.map("TEntry", bordercolor=[("focus", c["accent"])], lightcolor=[("focus", c["accent"])], darkcolor=[("focus", c["accent"])])
        s.configure("TCombobox", fieldbackground=c["entry"], foreground=c["text"], background=c["card2"], arrowcolor=c["muted"],
                    padding=6, bordercolor=c["border"], lightcolor=c["border"], darkcolor=c["border"])
        s.map("TCombobox", fieldbackground=[("readonly", c["entry"])], foreground=[("readonly", c["text"])],
              bordercolor=[("focus", c["accent"])])
        self.option_add("*TCombobox*Listbox.background", c["entry"])
        self.option_add("*TCombobox*Listbox.foreground", c["text"])
        self.option_add("*TCombobox*Listbox.selectBackground", c["accent"])
        self.option_add("*TCombobox*Listbox.selectForeground", c["on_accent"])
        s.configure("Card.TCheckbutton", background=c["card"], foreground=c["text"], focuscolor=c["card"],
                    indicatorbackground=c["entry"], indicatorcolor=c["entry"], upperbordercolor=c["border"],
                    lowerbordercolor=c["border"], indicatorforeground=c["on_accent"])
        s.map("Card.TCheckbutton", indicatorcolor=[("selected", c["accent"]), ("pressed", c["accent"])],
              background=[("active", c["card"])], indicatorbackground=[("selected", c["accent"])])
        # table, scrollbars, hidden notebook tabs
        s.configure("Treeview", background=c["card"], fieldbackground=c["card"], foreground=c["text"], rowheight=30,
                    borderwidth=0, font=f["base"])
        s.map("Treeview", background=[("selected", c["accent"])], foreground=[("selected", c["on_accent"])])
        s.configure("Treeview.Heading", background=c["card2"], foreground=c["muted"], relief="flat", padding=(8, 7),
                    font=f["small"])
        s.map("Treeview.Heading", background=[("active", c["card2"])])
        s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("Vertical.TScrollbar", background=c["card2"], troughcolor=c["bg"], bordercolor=c["bg"],
                    lightcolor=c["card2"], darkcolor=c["card2"], arrowcolor=c["muted"], gripcount=0, arrowsize=14)
        s.map("Vertical.TScrollbar", background=[("active", c["hover"])])
        s.layout("Hidden.TNotebook.Tab", [])
        s.configure("Hidden.TNotebook", background=c["bg"], borderwidth=0, tabmargins=0, padding=0, bordercolor=c["bg"],
                    lightcolor=c["bg"], darkcolor=c["bg"])
        s.configure("Hidden.TNotebook.Client", background=c["bg"], bordercolor=c["bg"], lightcolor=c["bg"], darkcolor=c["bg"])

    def card(self, parent, title=None, subtitle=None, pad=(18, 14)):
        """A bordered panel. Returns (outer frame, body frame to put things in)."""
        c = self.c
        outer = tk.Frame(parent, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
        body = tk.Frame(outer, bg=c["card"])
        body.pack(fill="both", expand=True, padx=pad[0], pady=pad[1])
        if title:
            tk.Label(body, text=title, bg=c["card"], fg=c["text"], font=self.f["h2"], anchor="w").pack(fill="x")
            if subtitle:
                tk.Label(body, text=subtitle, bg=c["card"], fg=c["muted"], font=self.f["small"], anchor="w",
                         justify="left", wraplength=720).pack(fill="x", pady=(2, 0))
            tk.Frame(body, bg=c["card"], height=8).pack()
        return outer, body

    def label(self, parent, text="", muted=False, font=None, **kw):
        c = self.c
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=c["muted"] if muted else c["text"],
                        font=font or self.f["base"], anchor=kw.pop("anchor", "w"), justify="left", **kw)

    # ---- sidebar + header
    def _build_sidebar(self):
        c = self.c
        side = tk.Frame(self, bg=c["side"], width=220)
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.pack_propagate(False)
        brand = tk.Frame(side, bg=c["side"])
        brand.pack(fill="x", padx=20, pady=(26, 22))
        tk.Label(brand, text="⚡ Storm Shield", bg=c["side"], fg=c["text"], font=self.f["brand"], anchor="w").pack(fill="x")
        tk.Label(brand, text="STW progress tracker", bg=c["side"], fg=c["muted"], font=self.f["small"], anchor="w").pack(fill="x")
        self.nav = []
        for i, (name, _) in enumerate(PAGES):
            row = tk.Frame(side, bg=c["side"], height=42, cursor="hand2")
            row.pack(fill="x")
            row.pack_propagate(False)
            bar = tk.Frame(row, bg=c["side"], width=4)
            bar.pack(side="left", fill="y")
            lab = tk.Label(row, text=name, bg=c["side"], fg=c["muted"], font=self.f["bold"], anchor="w", padx=18, cursor="hand2")
            lab.pack(side="left", fill="both", expand=True)
            for w in (row, lab, bar):
                w.bind("<Button-1>", lambda e, i=i: self.nb.select(i))
                w.bind("<Enter>", lambda e, i=i: self._nav_paint(i, hover=True))
                w.bind("<Leave>", lambda e, i=i: self._nav_paint(i, hover=False))
            self.nav.append((row, bar, lab))
        tk.Label(side, text=f"v{APP_VERSION}", bg=c["side"], fg=c["muted"], font=self.f["small"]).pack(side="bottom", pady=16)

    def _nav_paint(self, i, hover=False):
        c = self.c
        row, bar, lab = self.nav[i]
        active = self.nb.index("current") == i if self.nb.tabs() else False
        bg = c["card2"] if active else (c["card"] if hover else c["side"])
        row.config(bg=bg); lab.config(bg=bg, fg=c["text"] if (active or hover) else c["muted"])
        bar.config(bg=c["accent"] if active else bg)

    def _page_changed(self):
        idx = self.nb.index("current")
        for i in range(len(self.nav)):
            self._nav_paint(i)
        self.page_title.config(text=PAGES[idx][0])
        self.page_sub.config(text=PAGES[idx][1])

    def _build_header(self, parent):
        c = self.c
        bar = tk.Frame(parent, bg=c["bg"])
        bar.grid(row=0, column=0, sticky="ew", padx=(24, 24), pady=(22, 6))
        bar.columnconfigure(0, weight=1)
        left = tk.Frame(bar, bg=c["bg"])
        left.grid(row=0, column=0, sticky="w")
        self.page_title = tk.Label(left, text="", bg=c["bg"], fg=c["text"], font=self.f["h1"], anchor="w")
        self.page_title.pack(anchor="w")
        self.page_sub = tk.Label(left, text="", bg=c["bg"], fg=c["muted"], font=self.f["small"], anchor="w")
        self.page_sub.pack(anchor="w")
        right = tk.Frame(bar, bg=c["bg"])
        right.grid(row=0, column=1, sticky="e")
        pill = tk.Frame(right, bg=c["card2"])
        pill.pack(side="left", padx=(0, 14))
        self.dot = tk.Canvas(pill, width=14, height=14, highlightthickness=0, bd=0, bg=c["card2"])
        self.dot.pack(side="left", padx=(14, 6), pady=10)
        self.dot_id = self.dot.create_oval(2, 2, 12, 12, fill=c["muted"], outline="")
        self.status_lbl = tk.Label(pill, text="Stopped", bg=c["card2"], fg=c["text"], font=self.f["pill"])
        self.status_lbl.pack(side="left", padx=(0, 16))
        self.btn_start = ttk.Button(right, text="▶  Start", style="Accent.TButton", command=self.start)
        self.btn_pause = ttk.Button(right, text="⏸  Pause", command=lambda: self.send("pause"))
        self.btn_stop = ttk.Button(right, text="■  Stop", command=self.stop)
        for b in (self.btn_start, self.btn_pause, self.btn_stop):
            b.pack(side="left", padx=(0, 8))

    # ---- scrollable pages
    def _scroll_page(self, title, bottom_bar=False):
        c = self.c
        outer = tk.Frame(self.nb, bg=c["bg"])
        self.nb.add(outer, text=title)
        bottom = None
        if bottom_bar:
            bottom = tk.Frame(outer, bg=c["bg"])
            bottom.pack(side="bottom", fill="x", pady=(10, 0))
        canvas = tk.Canvas(outer, highlightthickness=0, bd=0, bg=c["bg"])
        bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=c["bg"])
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True, padx=(0, 10))

        def wheel(e):
            canvas.yview_scroll(int(-1 * (e.delta / 120)) if e.delta else (1 if e.num == 5 else -1), "units")
        canvas.bind("<Enter>", lambda e: (canvas.bind_all("<MouseWheel>", wheel), canvas.bind_all("<Button-4>", wheel),
                                          canvas.bind_all("<Button-5>", wheel)))
        canvas.bind("<Leave>", lambda e: (canvas.unbind_all("<MouseWheel>"), canvas.unbind_all("<Button-4>"),
                                          canvas.unbind_all("<Button-5>")))
        outer.canvas = canvas
        return outer, inner, bottom

    # ---- dashboard
    def _build_dashboard(self):
        c = self.c
        tab, inner, _ = self._scroll_page("Dashboard")
        self.tab_dashboard = tab
        tiles = tk.Frame(inner, bg=c["bg"])
        tiles.pack(fill="x", pady=(0, 14))
        self.stat, self.cap = {}, {}
        for i, (key, caption) in enumerate([("level", "Account level"), ("played", "Missions played"), ("results", "Missions won"),
                                            ("time", "Time in missions"), ("quests", "Quests completed")]):
            tiles.columnconfigure(i, weight=1, uniform="tile")
            outer, body = self.card(tiles, pad=(14, 12))
            outer.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 7, 0 if i == 4 else 7))
            val = tk.Label(body, text="-", bg=c["card"], fg=c["text"], font=self.f["tile"], anchor="w")
            val.pack(fill="x")
            tk.Label(body, text=caption, bg=c["card"], fg=c["muted"], font=self.f["small"], anchor="w").pack(fill="x")
            cap = tk.Label(body, text=" ", bg=c["card"], fg=c["muted"], font=self.f["small"], anchor="w")
            cap.pack(fill="x")
            self.stat[key], self.cap[key] = val, cap
        row = tk.Frame(inner, bg=c["bg"])
        row.pack(fill="x", pady=(0, 14))
        row.columnconfigure(0, weight=3, uniform="r")
        row.columnconfigure(1, weight=2, uniform="r")
        outer, body = self.card(row, "Right now")
        outer.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self.stat["now"] = self.label(body, "-", font=self.f["base"], wraplength=520)
        self.stat["now"].pack(fill="x")
        tk.Frame(body, bg=c["card"], height=8).pack()
        self.label(body, "Latest mission", muted=True, font=self.f["small"]).pack(fill="x")
        self.stat["last"] = self.label(body, "-", font=self.f["base"], wraplength=520)
        self.stat["last"].pack(fill="x")
        outer, body = self.card(row, "Quick actions")
        outer.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.btn_scan = ttk.Button(body, text="Check screen now", command=lambda: self.send("scan"))
        self.btn_shot = ttk.Button(body, text="Send screenshot now", command=lambda: self.send("screenshot"))
        self.btn_dash = ttk.Button(body, text="Refresh Discord dashboard", command=lambda: self.send("dashboard"))
        for b in (self.btn_scan, self.btn_shot, self.btn_dash):
            b.pack(fill="x", pady=(0, 6))
        outer, body = self.card(inner, "Hero loadout", "Read from the in-game menu (Tab > Loadout) while the tracker is running.")
        outer.pack(fill="x", pady=(0, 14))
        self.loadout_lbl = self.label(body, "-", font=self.f["base"], wraplength=800)
        self.loadout_lbl.pack(fill="x")
        outer, body = self.card(inner, "Recent missions", "Every mission has an id and is counted once.")
        outer.pack(fill="x", pady=(0, 14))
        cols = ("id", "mission", "zone", "result", "time")
        self.recent = ttk.Treeview(body, columns=cols, show="headings", height=7)
        for col, text, w in (("id", "#", 50), ("mission", "Mission", 260), ("zone", "Zone", 170), ("result", "Result", 110), ("time", "Time", 100)):
            self.recent.heading(col, text=text, anchor="w")
            self.recent.column(col, width=w, anchor="w")
        self.recent.tag_configure("odd", background=c["card2"])
        self.recent.pack(fill="x")
        two = tk.Frame(inner, bg=c["bg"])
        two.pack(fill="x", pady=(0, 14))
        two.columnconfigure((0, 1), weight=1, uniform="w")
        outer, body = self.card(two, "Weapons held longest")
        outer.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        self.weap_lbl = self.label(body, "Nothing yet", font=self.f["base"])
        self.weap_lbl.pack(fill="x")
        outer, body = self.card(two, "Most played missions")
        outer.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self.miss_lbl = self.label(body, "Nothing yet", font=self.f["base"])
        self.miss_lbl.pack(fill="x")
        outer, body = self.card(inner, "Keyboard shortcuts", "They work inside Fortnite. Change them under Settings.")
        outer.pack(fill="x", pady=(0, 14))
        self.shortcuts_body = body
        foot = tk.Frame(inner, bg=c["bg"])
        foot.pack(fill="x", pady=(0, 18))
        ttk.Button(foot, text="Reset stats…", command=self.reset_stats).pack(side="right")

    # ---- endurance
    def _build_endurance(self):
        c = self.c
        tab, inner, _ = self._scroll_page("Endurance")
        self.end_stat = {}
        rows = [[("runs", "Runs"), ("completed", "Completed (30/30)"), ("time", "Time watched"), ("best_wave", "Best wave")],
                [("waves", "Waves survived"), ("knocks", "Times knocked down"), ("best_score", "Best team score"),
                 ("rewards", "Rewards earned (WIP)")]]
        for tiles_in_row in rows:
            tiles = tk.Frame(inner, bg=c["bg"])
            tiles.pack(fill="x", pady=(0, 14))
            for i, (key, caption) in enumerate(tiles_in_row):
                tiles.columnconfigure(i, weight=1, uniform="etile")
                outer, body = self.card(tiles, pad=(14, 12))
                outer.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 7, 0 if i == 3 else 7))
                val = tk.Label(body, text="-", bg=c["card"], fg=c["text"], font=self.f["tile"], anchor="w")
                val.pack(fill="x")
                tk.Label(body, text=caption, bg=c["card"], fg=c["muted"], font=self.f["small"], anchor="w").pack(fill="x")
                self.end_stat[key] = val
        outer, body = self.card(inner, "Current run")
        outer.pack(fill="x", pady=(0, 14))
        self.end_now = self.label(body, "-", font=self.f["base"])
        self.end_now.pack(fill="x")
        outer, body = self.card(inner, "Recent runs", "The last 10 runs the tracker watched.")
        outer.pack(fill="x", pady=(0, 14))
        cols = ("date", "waves", "time", "knocks", "score")
        self.end_recent = ttk.Treeview(body, columns=cols, show="headings", height=10)
        for col, text, w in (("date", "Ended", 170), ("waves", "Waves", 90), ("time", "Time", 110),
                             ("knocks", "Knocked down", 120), ("score", "Team score", 130)):
            self.end_recent.heading(col, text=text, anchor="w")
            self.end_recent.column(col, width=w, anchor="w")
        self.end_recent.pack(fill="x")

    def _show_endurance(self, s):
        data = s.get("endurance_stats") or {}
        for key in ("runs", "completed", "best_wave", "waves", "knocks"):
            self.end_stat[key].config(text=str(data.get(key, 0)))
        self.end_stat["time"].config(text=short_dur(data.get("seconds", 0)))
        self.end_stat["best_score"].config(text=data.get("best_score") or "-")
        self.end_stat["rewards"].config(text="Soon")
        run = s.get("endurance")
        self.end_now.config(text=f"Wave {run['wave']}/30 · {run['done']} completed · knocked down {run['knocks']}×"
                            if run else "No run in progress.")
        self.end_recent.delete(*self.end_recent.get_children())
        for h in reversed(data.get("history", [])):
            self.end_recent.insert("", "end", values=(time.strftime("%d %b %H:%M", time.localtime(h["end"])),
                                                      f"{h['waves']}/30", st.fmt_dur(h["seconds"]), h["knocks"],
                                                      h["score"] or "-"))

    def _render_shortcuts(self):
        c = self.c
        if hasattr(self, "shortcut_grid"):
            self.shortcut_grid.destroy()
        self.shortcut_grid = tk.Frame(self.shortcuts_body, bg=c["card"])
        self.shortcut_grid.pack(fill="x")
        self.footer = self.shortcut_grid
        for i, (key, label) in enumerate(SHORTCUT_LABELS):
            combo = self.cfg["hotkeys"].get(key)
            if not combo:
                continue
            tk.Label(self.shortcut_grid, text=label, bg=c["card"], fg=c["text"], font=self.f["base"], anchor="w", width=30).grid(
                row=i // 2, column=(i % 2) * 2, sticky="w", pady=2)
            tk.Label(self.shortcut_grid, text=st.pretty_hotkey(combo), bg=c["card2"], fg=c["text"], font=self.f["small"],
                     padx=8, pady=2).grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="w", padx=(0, 28), pady=2)

    # ---- settings
    def _build_settings(self):
        c = self.c
        outer, inner, bottom = self._scroll_page("Settings", bottom_bar=True)
        self.tab_settings = outer
        self.fields = []
        for title, items in SETTINGS:
            box, body = self.card(inner, title)
            box.pack(fill="x", pady=(0, 14))
            for key, label, kind, opts in items:
                fld = Field(body, key, label, kind, c, self.f, **opts)
                fld.frame.pack(fill="x")
                self.fields.append(fld)
        ttk.Button(bottom, text="Save settings", style="Accent.TButton", command=self.save_settings).pack(side="left")
        ttk.Button(bottom, text="Reset to defaults", command=self.reset_defaults).pack(side="left", padx=8)
        ttk.Button(bottom, text="Test webhook", command=self.test_webhook).pack(side="left")
        self.settings_msg = tk.Label(bottom, text="", bg=c["bg"], fg=c["good"], font=self.f["bold"])
        self.settings_msg.pack(side="left", padx=14)

    # ---- advanced
    def _build_advanced(self):
        c = self.c
        outer, inner, bottom = self._scroll_page("Advanced", bottom_bar=True)
        note = tk.Label(inner, bg=c["bg"], fg=c["muted"], font=self.f["small"], justify="left", anchor="w", wraplength=800,
                        text="Screen areas the tracker reads, as fractions of the screen (0 to 1) for regions and pixels at "
                             "1920x1080 for the hotbar. Only change these if your HUD size or resolution is different.")
        note.pack(fill="x", pady=(0, 12))
        box, body = self.card(inner, "Screen regions", "left, top, right, bottom")
        box.pack(fill="x", pady=(0, 14))
        self.region_vars = {}
        grid = tk.Frame(body, bg=c["card"])
        grid.pack(fill="x")
        for i, key in enumerate(st.DEFAULT_REGIONS):
            tk.Label(grid, text=REGION_NAMES.get(key, key), bg=c["card"], fg=c["text"], font=self.f["base"], anchor="w",
                     width=34).grid(row=i, column=0, sticky="w", pady=3)
            vs = [tk.StringVar() for _ in range(4)]
            for j, v in enumerate(vs):
                ttk.Entry(grid, textvariable=v, width=8).grid(row=i, column=1 + j, padx=4)
            self.region_vars[key] = vs
        hbox, hbody = self.card(inner, "Hotbar slots", "left, top, right, bottom in pixels")
        hbox.pack(fill="x", pady=(0, 14))
        self.hotbar_vars = {}
        hgrid = tk.Frame(hbody, bg=c["card"])
        hgrid.pack(fill="x")
        for i, key in enumerate(st.DEFAULT_HOTBAR):
            tk.Label(hgrid, text=HOTBAR_NAMES.get(key, key), bg=c["card"], fg=c["text"], font=self.f["base"], anchor="w",
                     width=34).grid(row=i, column=0, sticky="w", pady=3)
            vs = [tk.StringVar() for _ in range(4)]
            for j, v in enumerate(vs):
                ttk.Entry(hgrid, textvariable=v, width=8).grid(row=i, column=1 + j, padx=4)
            self.hotbar_vars[key] = vs
        obox, obody = self.card(inner, "Other")
        obox.pack(fill="x", pady=(0, 14))
        self.scale_field = Field(obody, "scale", "Size of the calibration view (0.1 to 1)", "float", c, self.f, min=0.1, max=1,
                                 help="Only used by the --test / --image commands.")
        self.scale_field.frame.pack(fill="x")
        ttk.Button(bottom, text="Save settings", style="Accent.TButton", command=self.save_settings).pack(side="left")
        ttk.Button(bottom, text="Reset areas to defaults", command=self.reset_areas).pack(side="left", padx=8)

    # ---- weapons
    def _build_weapons(self):
        c = self.c
        tab = tk.Frame(self.nb, bg=c["bg"])
        self.nb.add(tab, text="Weapons")
        box, body = self.card(tab, "Teach the tracker your weapons",
                              "Start a mission with your weapons in slots 1-3, press the button, and click on Fortnite within "
                              "5 seconds. Then name what it saw. After that the dashboard shows which weapons you hold the longest.")
        box.pack(fill="both", expand=True)
        row = tk.Frame(body, bg=c["card"])
        row.pack(fill="both", expand=True)
        self.weap_list = tk.Listbox(row, height=12, relief="flat", bg=c["entry"], fg=c["text"], selectbackground=c["accent"],
                                    selectforeground=c["on_accent"], highlightthickness=1, highlightbackground=c["border"],
                                    highlightcolor=c["accent"], activestyle="none", font=self.f["base"])
        self.weap_list.pack(side="left", fill="both", expand=True)
        side = tk.Frame(row, bg=c["card"])
        side.pack(side="left", padx=(14, 0), anchor="n")
        self.btn_learn = ttk.Button(side, text="Learn from the game…", style="Accent.TButton", command=self.learn_weapons)
        self.btn_learn.pack(fill="x")
        ttk.Button(side, text="Remove selected", command=self.remove_weapon).pack(fill="x", pady=(8, 0))

    # ---- log
    def _build_log(self):
        c = self.c
        tab = tk.Frame(self.nb, bg=c["bg"])
        self.nb.add(tab, text="Log")
        top = tk.Frame(tab, bg=c["bg"])
        top.pack(fill="x", pady=(0, 10))
        ttk.Button(top, text="Clear", command=lambda: (self.log_box.config(state="normal"), self.log_box.delete("1.0", "end"),
                                                       self.log_box.config(state="disabled"))).pack(side="left")
        ttk.Button(top, text="Open screenshots folder", command=self.open_shots).pack(side="left", padx=8)
        self.log_box = tk.Text(tab, state="disabled", wrap="word", relief="flat", bg=c["card"], fg=c["text"],
                               insertbackground=c["text"], highlightthickness=1, highlightbackground=c["border"],
                               font=("Consolas" if "Consolas" in set(tkfont.families(self)) else "TkFixedFont", 10), padx=14, pady=12)
        self.log_box.pack(fill="both", expand=True)

    # ---------------------------------------------------------------- settings logic
    def _all_fields(self):
        return self.fields + [self.scale_field]

    def _fill_all(self, cfg):
        for f in self._all_fields():
            if "." in f.key:
                a, b = f.key.split(".")
                f.set(cfg[a][b])
            else:
                f.set(cfg[f.key])
        for key, vs in self.region_vars.items():
            for v, x in zip(vs, cfg["regions"][key]):
                v.set(str(x))
        for key, vs in self.hotbar_vars.items():
            for v, x in zip(vs, cfg["hotbar"][key]):
                v.set(str(x))

    def _collect(self):
        new = copy.deepcopy(dict(self.cfg))
        new["hotkeys"] = dict(new["hotkeys"])
        for f in self._all_fields():
            val = f.get()
            if "." in f.key:
                a, b = f.key.split(".")
                new[a][b] = val
            else:
                new[f.key] = val
        if new["fast_check_every_seconds"] > new["check_every_seconds"]:
            raise ValueError("The fast check time can't be longer than the normal check time.")
        regions = {}
        for key, vs in self.region_vars.items():
            try:
                nums = tuple(float(v.get()) for v in vs)
            except ValueError:
                raise ValueError(f"Screen region \"{REGION_NAMES.get(key, key)}\" needs four numbers.")
            if not all(0 <= n <= 1 for n in nums) or nums[0] >= nums[2] or nums[1] >= nums[3]:
                raise ValueError(f"Screen region \"{REGION_NAMES.get(key, key)}\": values must be between 0 and 1, "
                                 f"with left < right and top < bottom.")
            regions[key] = nums
        new["regions"] = regions
        hotbar = {}
        for key, vs in self.hotbar_vars.items():
            try:
                nums = tuple(int(float(v.get())) for v in vs)
            except ValueError:
                raise ValueError(f"Hotbar \"{HOTBAR_NAMES.get(key, key)}\" needs four whole numbers.")
            if min(nums) < 0 or nums[0] >= nums[2] or nums[1] >= nums[3]:
                raise ValueError(f"Hotbar \"{HOTBAR_NAMES.get(key, key)}\": left < right and top < bottom, no negatives.")
            hotbar[key] = nums
        new["hotbar"] = hotbar
        combos = list(new["hotkeys"].values())
        if len(set(combos)) != len(combos):
            raise ValueError("Two keyboard shortcuts are the same. Each one needs its own keys.")
        return new

    def _flash(self, text, color=None):
        self.settings_msg.config(text=text, fg=color or self.c["good"])
        self.after(4000, lambda: self.settings_msg.config(text=""))

    def save_settings(self):
        try:
            new = self._collect()
        except ValueError as e:
            messagebox.showerror(APP_TITLE, str(e))
            return
        st.save_config(new)
        self.cfg.update(new)                         # a running tracker sees the new values straight away
        self._render_shortcuts()
        self._flash("Saved ✓")

    def reset_defaults(self):
        if not messagebox.askyesno(APP_TITLE, "Put every setting back to its default? (Your webhook is kept. "
                                              "Nothing is saved until you press Save.)"):
            return
        d = copy.deepcopy(st.DEFAULT_CONFIG)
        d["webhook_url"] = self.cfg.get("webhook_url", "")
        self._fill_all(d)

    def reset_areas(self):
        d = copy.deepcopy(st.DEFAULT_CONFIG)
        self._fill_all({**self.cfg, "regions": d["regions"], "hotbar": d["hotbar"]})

    def test_webhook(self):
        url = self._field("webhook_url").var.get().strip().rstrip("/")
        if not url:
            messagebox.showinfo(APP_TITLE, "Paste your webhook URL first.")
            return
        self.settings_msg.config(text="Sending…", fg=self.c["muted"])

        def work():
            try:
                r = requests.post(url, json={"content": "✅ Project Storm Shield test message"}, timeout=15)
                ok, msg = r.status_code in (200, 204), f"Discord answered {r.status_code}"
            except Exception as e:
                ok, msg = False, str(e)
            self.after(0, lambda: self.settings_msg.config(text="Webhook works ✓" if ok else f"Failed: {msg}",
                                                            fg=self.c["good"] if ok else self.c["bad"]))
        threading.Thread(target=work, daemon=True).start()

    def _field(self, key):
        return next(f for f in self.fields if f.key == key)

    # ---------------------------------------------------------------- tracker control
    def log(self, msg):
        self.log_q.put(msg.replace("**", ""))        # the Log shows plain text (Discord uses ** for bold)

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        webhook = (self.cfg.get("webhook_url") or os.environ.get("DISCORD_WEBHOOK_URL", "")).strip().rstrip("/")
        if not webhook:
            messagebox.showinfo(APP_TITLE, "Paste your Discord webhook URL in Settings first.")
            self.nb.select(self.tab_settings)
            return
        while not self.cmds.empty():                  # forget shortcuts pressed while it was stopped
            self.cmds.get_nowait()
        self.tracker = st.Tracker(self.cfg, webhook, cmds=self.cmds, log=self.log)
        self.thread = threading.Thread(target=self._run_tracker, daemon=True)
        self.thread.start()
        st.notify("Storm Shield is running", st.startup_message(self.cfg, self.hk_registered, self.hk_failed), self.cfg)
        self.log("Started. Checking the screen every %ss." % self.cfg["check_every_seconds"])

    def _run_tracker(self):
        try:
            self.tracker.run()
        except Exception as e:
            self.log(f"Tracker stopped with an error: {e}")

    def stop(self):
        if self.tracker and self.thread and self.thread.is_alive():
            self.tracker.stop()

    def send(self, cmd):
        if self.tracker and self.thread and self.thread.is_alive():
            self.tracker.command(cmd)

    def running(self):
        return bool(self.thread and self.thread.is_alive())

    # ---------------------------------------------------------------- weapons logic
    def refresh_weapons(self):
        lib = st.load_weapons()
        self.weap_list.delete(0, "end")
        for name, fps in sorted(lib.items()):
            self.weap_list.insert("end", f"  {name}   ({len(fps)} sample{'s' if len(fps) != 1 else ''})")
        self._weap_names = sorted(lib)
        if not lib:
            self.weap_list.insert("end", "  No weapons learned yet")
        if self.tracker:
            self.tracker.reload_weapons()

    def remove_weapon(self):
        sel = self.weap_list.curselection()
        if not sel or sel[0] >= len(self._weap_names):
            return
        name = self._weap_names[sel[0]]
        if messagebox.askyesno(APP_TITLE, f"Forget \"{name}\"?"):
            lib = st.load_weapons()
            lib.pop(name, None)
            st.save_weapons(lib)
            self.refresh_weapons()

    def learn_weapons(self):
        self.btn_learn.config(state="disabled")
        self._countdown(5)

    def _countdown(self, n):
        if n > 0:
            self.btn_learn.config(text=f"Capturing in {n}…  switch to Fortnite")
            self.after(1000, lambda: self._countdown(n - 1))
        else:
            self.btn_learn.config(text="Capturing…")
            threading.Thread(target=self._capture_for_learning, daemon=True).start()

    def _capture_for_learning(self):
        try:
            with (getattr(mss, "MSS", None) or mss.mss)() as sct:
                img = st.grab(sct, self.cfg)
        except Exception as e:
            self.after(0, lambda: self._learn_dialog(None, str(e)))
            return
        self.after(0, lambda: self._learn_dialog(img, None))

    def _learn_dialog(self, img, error):
        c = self.c
        self.btn_learn.config(state="normal", text="Learn from the game…")
        if img is None:
            messagebox.showerror(APP_TITLE, f"Couldn't capture the screen: {error}")
            return
        lib = st.load_weapons()
        dlg = tk.Toplevel(self)
        dlg.title("Name your weapons")
        dlg.configure(bg=c["bg"])
        dlg.transient(self)
        dlg.resizable(False, False)
        tk.Label(dlg, text="Type the name of each weapon (leave blank to skip).", bg=c["bg"], fg=c["text"],
                 font=self.f["h2"], anchor="w").pack(fill="x", padx=20, pady=(18, 8))
        self._thumbs = []
        entries = {}
        for slot in ("1", "2", "3"):
            box = st.hotbar_box(self.cfg, slot, img)
            art = st.slot_art(img, box)
            row = tk.Frame(dlg, bg=c["card"], highlightbackground=c["border"], highlightthickness=1)
            row.pack(fill="x", padx=20, pady=5)
            thumb = ImageTk.PhotoImage(img.crop(box).resize(((box[2] - box[0]) * 2, (box[3] - box[1]) * 2)))
            self._thumbs.append(thumb)
            tk.Label(row, image=thumb, bg=c["card"]).pack(side="left", padx=10, pady=10)
            col = tk.Frame(row, bg=c["card"])
            col.pack(side="left", padx=(4, 18))
            tk.Label(col, text=f"Slot {slot}", bg=c["card"], fg=c["muted"], font=self.f["small"], anchor="w").pack(fill="x")
            if art is None:
                tk.Label(col, text="Looks empty", bg=c["card"], fg=c["muted"], font=self.f["base"]).pack(anchor="w")
                continue
            known, _ = st.match_weapon(img, slot, lib, self.cfg)
            var = tk.StringVar(value=known or "")
            ttk.Entry(col, textvariable=var, width=34).pack(anchor="w", pady=(2, 0))
            if known:
                tk.Label(col, text="Already known", bg=c["card"], fg=c["good"], font=self.f["small"]).pack(anchor="w")
            entries[slot] = (var, art)

        def save():
            for slot, (var, art) in entries.items():
                name = var.get().strip()
                if name:
                    lib.setdefault(name, []).append(art.tolist())
                    lib[name] = lib[name][-6:]
            st.save_weapons(lib)
            self.refresh_weapons()
            dlg.destroy()
        btns = tk.Frame(dlg, bg=c["bg"])
        btns.pack(fill="x", padx=20, pady=16)
        ttk.Button(btns, text="Save", style="Accent.TButton", command=save).pack(side="right")
        ttk.Button(btns, text="Cancel", command=dlg.destroy).pack(side="right", padx=8)
        dlg.grab_set()

    def reset_stats(self):
        if not messagebox.askyesno(APP_TITLE, "Set missions, results, time, quests and weapon time back to zero? "
                                              "(Your level and hero are kept.)"):
            return
        if self.running():
            self.tracker.command("reset_stats")
        else:
            s = st.load_state()
            st.reset_stats(s)
            st.reset_transient(s)
            st.save_state(s)
            self._state_at = 0

    # ---------------------------------------------------------------- misc
    def open_shots(self):
        os.makedirs(st.SHOT_DIR, exist_ok=True)
        try:
            os.startfile(st.SHOT_DIR)                 # Windows
        except AttributeError:
            messagebox.showinfo(APP_TITLE, f"Screenshots are saved in:\n{st.SHOT_DIR}")

    def poll(self):
        """Runs twice a second: moves log lines to the Log page and refreshes status and stats."""
        c = self.c
        try:
            lines = []
            while True:
                lines.append(self.log_q.get_nowait())
        except queue.Empty:
            pass
        if lines:
            self.log_box.config(state="normal")
            for l in lines:
                self.log_box.insert("end", f"{time.strftime('%H:%M:%S')}  {l}\n")
            self.log_box.see("end")
            self.log_box.config(state="disabled")

        alive = self.running()
        t = self.tracker
        stopping = alive and t.stop_requested          # finishing the check it is in the middle of
        if not alive:
            text, color = "Stopped", c["muted"]
        elif stopping:
            text, color = "Stopping…", c["warn"]
        elif t.paused:
            text, color = "Paused", c["warn"]
        elif t.status == "waiting for Fortnite":
            text, color = "Waiting for Fortnite", c["warn"]
        else:
            text, color = "Running", c["good"]
        self.status_lbl.config(text=text)
        self.dot.itemconfigure(self.dot_id, fill=color)
        self.btn_start.config(state="disabled" if alive else "normal")
        for b in (self.btn_pause, self.btn_stop, self.btn_shot, self.btn_dash, self.btn_scan):
            b.config(state="normal" if alive and not stopping else "disabled")
        self.btn_pause.config(text="▶  Resume" if alive and t.paused else "⏸  Pause")

        if alive:
            state = t.state
        else:
            if time.time() - self._state_at > 3:
                self._state_cache, self._state_at = st.load_state(), time.time()
            state = self._state_cache
        self._show_state(state)
        self.after(500, self.poll)

    def _show_state(self, s):
        self._show_endurance(s)
        played = s["wins"] + s["losses"] + s["unknown"]
        self.stat["level"].config(text=str(s["level"] or "-"))
        self.stat["played"].config(text=str(played))
        self.stat["results"].config(text=str(s["wins"]))
        self.cap["results"].config(text=f"{s['losses']} lost · {s['unknown']} unknown")
        self.stat["time"].config(text=short_dur(s["seconds"]))
        self.stat["quests"].config(text=str(s["quests"]))
        self.stat["now"].config(text=now_text(s))
        self.stat["last"].config(text=last_text(s))
        self.loadout_lbl.config(text=loadout_text(s))
        self.recent.delete(*self.recent.get_children())
        shown = [x for x in s["sessions"] if x["status"] in ("completed", "finished", "active")][-8:]
        for n, x in enumerate(reversed(shown)):
            res = "In progress" if x["status"] == "active" else RESULT_WORDS.get(x["result"], "Finished")
            dur = st.fmt_dur(x["dur"]) if x.get("dur") else ("" if x["status"] != "active" else "…")
            zone = (x["zone"] or "") + (f" ({x['level']})" if x.get("zone") and x.get("level") else "")
            self.recent.insert("", "end", values=(x["id"], x["name"] or "Unknown", zone, res, dur), tags=("odd",) if n % 2 else ())
        weap = sorted(s["weapon_secs"].items(), key=lambda x: -x[1])[:3]
        self.weap_lbl.config(text="\n".join(f"{i}.  {n}  ·  {st.fmt_dur(sec)}" for i, (n, sec) in enumerate(weap, 1))
                             or "Nothing yet. Name your weapons on the Weapons page.")
        top = sorted(s["by_type"].items(), key=lambda x: -x[1])[:5]
        self.miss_lbl.config(text="\n".join(f"{i}.  {n}  ×{c}" for i, (n, c) in enumerate(top, 1)) or "Nothing yet")

    def on_close(self):
        if self.running():
            if not messagebox.askyesno(APP_TITLE, "The tracker is running. Stop it and close the app?"):
                return
            self.tracker.stop()
            self.thread.join(timeout=5)
        self.destroy()


def main():
    try:                                              # crisp text on high-DPI screens (Windows)
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    try:                                              # own taskbar icon instead of Python's (Windows)
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Nothyper33.ProjectStormShield")
    except Exception:
        pass
    App().mainloop()


if __name__ == "__main__":
    main()
