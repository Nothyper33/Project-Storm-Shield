"""Endurance Watch: follows a Storm Shield Endurance run from the screen. It only reads; it never plays."""
import re

import numpy as np
import pytesseract
from PIL import Image

# fractions of the screen: left, top, right, bottom
BOXES = {
    "wave":    (0.38, 0.055, 0.62, 0.095),   # "Endurance: Wave 14" above the timer
    "panel":   (0.01, 0.160, 0.19, 0.192),   # "[ 3:57 ] Endurance: Wave 14" in the objectives
    "popup":   (0.36, 0.195, 0.64, 0.320),   # "Endurance - Completed Wave 14"
    "knocked": (0.38, 0.275, 0.62, 0.345),   # "KNOCKED DOWN!"
    "lives":   (0.37, 0.385, 0.60, 0.425),   # "5 Lives remaining"
    "splash":  (0.00, 0.340, 1.00, 0.580),   # the huge "Waves Survived:14"
    "header":  (0.36, 0.015, 0.64, 0.090),   # "WAVES SURVIVED:14" on the score screen
    "score":   (0.40, 0.165, 0.60, 0.255),   # team score
}
TOTAL = 30


def white_text(img, box, height=90):
    """Read white lettering over a busy background: keep only the near-white pixels."""
    w, h = img.size
    a = np.asarray(img.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h))))
    mask = Image.fromarray(np.where(a.min(axis=2) > 200, 0, 255).astype(np.uint8))
    mask = mask.resize((max(1, int(mask.width * height / mask.height)), height))
    return pytesseract.image_to_string(mask, config="--psm 7").strip()


def read(img, ocr, active):
    """What this frame says about an Endurance run. Outside a run only the two wave labels are read."""
    def text(name, **kw):
        return " ".join(ocr(img, BOXES[name], **kw))

    r = {"wave": None, "completed": None, "knocked": False, "lives": None, "survived": None, "score": None,
         "attack": None}
    for name, reader in (("wave", text), ("panel", text), ("panel", lambda n: white_text(img, BOXES[n]))):
        m = re.search(r"endurance.{0,12}?wave\s*(\d{1,2})", reader(name), re.I)
        if m and 1 <= int(m.group(1)) <= TOTAL:
            r["wave"] = int(m.group(1))
            break
    if not active:
        return r
    popup = text("popup")
    a = re.search(r"\b([A-D])\s*is about to be attacked(?: from the (North|South|East|West)([ -]?(?:East|West))?)?", popup)
    if a:
        side = f" from the {a.group(2)}{a.group(3) or ''}" if a.group(2) else ""
        r["attack"] = f"{a.group(1)}{side}"
    m = re.search(r"completed\s*wave\s*(\d{1,2})", popup, re.I)
    if m:
        r["completed"] = int(m.group(1))
    if re.search(r"knocked\s*down", text("knocked"), re.I):
        r["knocked"] = True
        m = re.search(r"(\d+)\s*li(?:ves|fe)", text("lives"), re.I)
        r["lives"] = int(m.group(1)) if m else None
    if r["wave"] is None:                                    # results screens have no wave label
        for name, reader in (("header", lambda n: text(n, scale=2)),
                             ("splash", lambda n: white_text(img, BOXES[n]))):
            m = re.search(r"survived\s*[:;.]?\s*(\d{1,2})", reader(name), re.I)
            if m:
                r["survived"] = int(m.group(1))
                if name == "header":
                    s = re.search(r"\d{1,3}(?:[,.]\d{3})+", white_text(img, BOXES["score"]))
                    r["score"] = s.group(0).replace(".", ",") if s else None
                break
    return r


def event(text, color, ping=False, shot=False, end=False):
    return {"text": text, "color": color, "ping": ping, "shot": shot, "end": end}


def stats(state):
    """Lifetime Endurance numbers (created on first use)."""
    if not state.get("endurance_stats"):
        state["endurance_stats"] = {"runs": 0, "completed": 0, "seconds": 0, "waves": 0, "best_wave": 0,
                                    "knocks": 0, "best_score": None, "history": []}
    return state["endurance_stats"]


def record(state, run, waves, end, score=None):
    s = stats(state)
    seconds = max(0, int(end - run["start"]))
    s["runs"] += 1
    s["completed"] += waves >= TOTAL
    s["seconds"] += seconds
    s["waves"] += waves
    s["best_wave"] = max(s["best_wave"], waves)
    s["knocks"] += run["knocks"]
    s["history"] = (s["history"] + [{"end": end, "waves": waves, "seconds": seconds,
                                     "knocks": run["knocks"], "score": None}])[-10:]
    if score:
        add_score(state, score)


def add_score(state, score):
    s = stats(state)
    if s["history"]:
        s["history"][-1]["score"] = score
    if not s["best_score"] or int(score.replace(",", "")) > int(s["best_score"].replace(",", "")):
        s["best_score"] = score


def confirmed(state, wave, current, now):
    """Believe a new wave number only after it is read several times running: one misread must not stick.
    The next wave needs 2 reads; a jump or a lower number needs 4."""
    seen = state.get("endurance_seen")
    n = seen[1] + 1 if seen and seen[0] == wave and now - seen[2] < 10 else 1
    state["endurance_seen"] = [wave, n, now]
    return n >= (2 if current is None or wave == current + 1 else 4)


def update(state, r, menu, cfg, now):
    """Move the run forward by one reading. Returns the messages to post."""
    run, ev = state.get("endurance"), []
    if run and now - run["seen"] > 1800:                     # nothing for half an hour: a leftover
        record(state, run, run["done"], run["seen"])
        run = state["endurance"] = None
    if not run:
        last = state.get("endurance_last")
        if last and r["score"] and not last.get("score") and now - last["end"] < 180:
            last["score"] = r["score"]
            add_score(state, r["score"])
            ev.append(event(f"🏆 Endurance team score: **{r['score']}**", 0xF1C40F))
        if r["wave"] is None or not confirmed(state, r["wave"], None, now):
            return ev
        run = state["endurance"] = {"start": now, "seen": now, "wave": 0, "done": 0, "down": 0,
                                    "knocks": 0, "warned": [], "menu_since": None}
        ev.append(event(f"🛡️ **Endurance watch started** at wave {r['wave']}/{TOTAL}", 0x7B5CFF))

    wave_read = r["wave"]
    if wave_read and wave_read != run["wave"] and (not run["wave"] or confirmed(state, wave_read, run["wave"], now)):
        if wave_read < run["wave"]:                          # the old number was wrong: forget what it caused
            run["done"] = min(run["done"], wave_read - 1)
            run["warned"] = [w for w in run["warned"] if w <= wave_read + 1]
            ev.append(event(f"✏️ Wave corrected to **{wave_read}/{TOTAL}**", 0x95A5A6))
        run["wave"] = wave_read
    if wave_read and wave_read == run["wave"]:
        run["seen"] = now
        for wave in (run["wave"], run["wave"] + 1):
            what = cfg["endurance_wargames"].get(str(wave))
            if what and wave not in run["warned"]:
                run["warned"].append(wave)
                when = "now" if wave == run["wave"] else "next"
                ev.append(event(f"⚠️ **Wave {wave} is {when}: {what}**", 0xE67E22, ping=True))
    if r.get("attack") and (r["attack"] != run.get("attack") or now - run.get("attack_at", 0) > 60):
        run["attack"], run["attack_at"] = r["attack"], now
        ev.append(event(f"🎯 Amplifier **{r['attack']}**: about to be attacked", 0xE67E22))
    done = r["completed"]
    if done and done > run["done"] and done <= run["wave"]:
        run["done"], run["seen"] = done, now
        ev.append(event(f"🌊 Wave **{done}/{TOTAL}** completed", 0x2ECC71))
    if r["knocked"]:
        run["seen"] = now
        if now - run["down"] > 15:                           # one ping per knock-down, not per frame
            run["knocks"] += 1
            lives = f" · {r['lives']} lives left" if r["lives"] is not None else ""
            ev.append(event(f"🚑 **You are knocked down** on wave {run['wave']}{lives}", 0xE74C3C,
                            ping=True, shot=True))
        run["down"] = now

    run["menu_since"] = (run["menu_since"] or now) if menu else None
    left = run["menu_since"] is not None and now - run["menu_since"] > 30
    if r["survived"] is not None or left:
        waves = r["survived"] if r["survived"] is not None else run["done"]
        mins = int((now - run["start"]) // 60)
        score = f" · team score **{r['score']}**" if r["score"] else ""
        word = "complete" if waves >= TOTAL else "over"
        ev.append(event(f"🏁 **Endurance {word}**: {waves}/{TOTAL} waves survived · watched {mins} min · "
                        f"knocked down {run['knocks']}×{score}", 0x2ECC71 if waves >= TOTAL else 0xE67E22,
                        ping=True, shot=not left, end=True))
        record(state, run, waves, now, r["score"])
        state["endurance_last"] = {"waves": waves, "score": r["score"], "end": now}
        state["endurance"] = None
    return ev


def dashboard_text(state):
    run, last = state.get("endurance"), state.get("endurance_last")
    if run:
        return f"▶️ Wave {run['wave']}/{TOTAL} · {run['done']} completed · started <t:{int(run['start'])}:R>"
    if last:
        return f"Last run: {last['waves']}/{TOTAL} waves — <t:{int(last['end'])}:R>"
    return None
