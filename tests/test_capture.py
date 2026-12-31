import pytest
from PIL import Image

import screen_tracker as st
import wincap

PICTURE, SCREEN = Image.new("RGB", (8, 8), "red"), Image.new("RGB", (8, 8), "blue")


def test_only_the_game_counts_as_fortnite():
    assert wincap.is_game("Fortnite  ", "UnrealWindow", "fortniteclient-win64-shipping.exe")
    assert wincap.is_game("Fortnite  ", "UnrealWindow", "")          # program name unreadable
    assert not wincap.is_game("Fortnite", "Chrome_WidgetWin_1", "chrome.exe")
    assert not wincap.is_game("Fortnite - Discord", "Chrome_WidgetWin_1", "")


class Window:
    def __init__(self, img):
        self.img, self.problem = img, "" if img else "no picture"

    def grab(self, hwnd):
        return self.img


@pytest.mark.parametrize("image,front,expected", [
    (PICTURE, False, PICTURE),                      # tabbed out: the window capture
    (None, True, SCREEN),                           # capture failed, game in front: the screen
    (Image.new("RGB", (8, 8)), True, SCREEN),       # black capture: the screen
    (None, False, None),                            # capture failed, tabbed out: never the desktop
])
def test_picture(cfg, monkeypatch, image, front, expected):
    monkeypatch.setattr(st.os, "name", "nt")
    monkeypatch.setattr(wincap, "find_fortnite", lambda: 1)
    monkeypatch.setattr(wincap, "is_in_front", lambda hwnd: front)
    monkeypatch.setattr(st, "grab", lambda sct, cfg: SCREEN)
    tracker = st.Tracker.__new__(st.Tracker)
    tracker.cfg, tracker.paused, tracker.problem, tracker.window = cfg, False, "", Window(image)
    assert tracker._picture(None) is expected
