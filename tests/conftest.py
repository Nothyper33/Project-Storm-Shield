import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import screen_tracker as st  # noqa: E402

BASE_OBS = {
    "menu": False, "level": None, "menu_mission": None, "hero_screen": False, "hero": None, "loading_name": None,
    "hud": False, "hud_strong": False, "fast_start": False, "evidence": None, "ident": None, "ingame_menu": False,
    "objectives": None, "loadout": None, "result": None, "res_mission": None, "res_zone": None, "res_level": None,
    "banner": None, "banner_text": None,
}


def obs(**kw):
    """What the screen reader reports for one check (everything off unless given)."""
    return {**BASE_OBS, **kw}


def timer(name="Resupply"):
    """A check that sees the mission timer and the mission name in the objectives bar."""
    return obs(hud=True, hud_strong=True, evidence="timer",
               ident={"timer": "9:58", "box_name": name, "subtitle_name": None})


def win(mission="Resupply", zone="Twine Peaks", level=76):
    return obs(result="win", res_mission=mission, res_zone=zone, res_level=level)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    """Default settings, with every file the tracker writes redirected into a temporary folder."""
    monkeypatch.setattr(st, "CONFIG_FILE", str(tmp_path / "config.json"))
    monkeypatch.setattr(st, "STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setattr(st, "WEAPON_FILE", str(tmp_path / "weapons.json"))
    return st.load_config()


class Sim:
    """Feeds the mission tracker one check at a time with a fake clock."""

    def __init__(self, cfg):
        self.cfg, self.state, self.t = cfg, st.load_state(), 1_000_000.0
        self.posted, self.notes = [], []

    def step(self, observation, seconds=5):
        self.t += seconds
        events = st.process(observation, self.state, self.cfg, self.t)
        self.posted += [e["text"] for e in events if e["type"] != "note"]
        self.notes += [e["text"] for e in events if e["type"] == "note"]
        return events

    @property
    def counted(self):
        s = self.state
        return s["wins"] + s["losses"] + s["unknown"]

    def completed_ids(self):
        return [x["id"] for x in self.state["sessions"] if x["status"] == "completed"]


@pytest.fixture
def sim(cfg):
    return Sim(cfg)
