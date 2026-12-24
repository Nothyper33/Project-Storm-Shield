"""Reading text from the screen, and the helpers around it (no screenshots needed)."""
import xml.dom.minidom

import pytest

import screen_tracker as st


def test_results_header_gives_result_mission_zone_and_level(cfg):
    got = st.parse_results_header(["VICTORY!", "Resupply Twine Peaks | 76"], cfg, cfg["mission_types"])
    assert got == ("win", "Resupply", "Twine Peaks", 76)


def test_an_unrecognised_results_header_is_a_finished_mission(cfg):
    got = st.parse_results_header(["SOMETHING ELSE", "Rescue the Survivors Stonewood | 5"], cfg, cfg["mission_types"])
    assert got[0] == "unknown" and got[1:] == ("Rescue the Survivors", "Stonewood", 5)
    assert st.parse_results_header(["Just some text"], cfg, cfg["mission_types"]) is None


def test_objectives_menu(cfg):
    lines = ["_ :", "US RESUPPLY", "Twine Peaks | 76 Day 1", "Defender Limit : 0/0"]
    assert st.parse_objectives_menu(lines, cfg, cfg["mission_types"]) == {"name": "Resupply", "zone": "Twine Peaks", "level": 76}
    assert st.parse_objectives_menu(["Inventory", "Backpack 154 / 200"], cfg, cfg["mission_types"]) is None


def test_mission_names_must_be_known_or_two_words(cfg):
    known = cfg["mission_types"]
    assert st.valid_mission("Resupply", known)
    assert st.valid_mission("Hunt The Titan", known)
    assert not st.valid_mission("Neal", known)
    assert not st.valid_mission(None, known)


def test_menu_mission_needs_a_zone_after_the_dash(cfg):
    known = cfg["mission_types"]
    assert st.parse_menu_mission(["RIDE THE LIGHTNING", "Grasslands - Stonewood"], known, cfg["zones"]) == "Ride the Lightning"
    assert st.parse_menu_mission(["Neal", "Soldier - Ninja"], known, cfg["zones"]) is None


def test_hero_name_cleanup():
    assert st.clean_hero(['~ — ® ~CASSIE "CLIP" LIPMAN']) == 'Cassie "Clip" Lipman'
    assert st.clean_hero([]) is None


def test_timer_and_level_parsing():
    assert st.parse_timer(["Time Until Extraction", "19:54"]) == "19:54"
    assert st.parse_timer(["nothing here"]) is None
    assert st.parse_level(["Lv 236"]) == 236
    assert st.parse_level(["Lv"]) is None


def test_banners():
    assert st.parse_banner(["QUEST COMPLETE!", "Daily Destroy (TVs)"]) == ("quest", "Daily Destroy (TVs)")
    assert st.parse_banner(["MISSION ALERT REWARDS!"])[0] == "alert"
    assert st.parse_banner(["something else"]) == (None, None)


def test_subtitle_hints():
    hints = {"evacuate the survivors": "Rescue the Survivors"}
    assert st.match_hints(["We've got twenty minutes to evacuate the survivors!"], hints) == "Rescue the Survivors"
    assert st.match_hints(["unrelated"], hints) is None


@pytest.mark.parametrize("combo,ok", [("ctrl+alt+shift+p", True), ("ctrl+alt+shift+f9", True), ("p", False),
                                      ("ctrl+alt+shift+enter", False), ("ctrl+foo+p", False)])
def test_hotkeys(combo, ok):
    if ok:
        mods, vk = st.parse_hotkey(combo)
        assert mods & 0x4000 and vk
    else:
        with pytest.raises(Exception):
            st.parse_hotkey(combo)


def test_notification_text_is_escaped():
    doc = xml.dom.minidom.parseString(st.toast_xml("Storm Shield", "it's R&D <test> \"quotes\""))
    texts = [n.firstChild.data for n in doc.getElementsByTagName("text")]
    assert texts == ["Storm Shield", "it's R&D <test> \"quotes\""]
    assert "it''s here" in st.toast_script("Storm Shield", "it's here")      # PowerShell single-quote escaping


def test_config_roundtrip_and_old_areas_are_refreshed(cfg, tmp_path):
    cfg["check_every_seconds"] = 45
    st.save_config(cfg)
    assert st.load_config()["check_every_seconds"] == 45
    # an old settings file (before screen areas were improved) keeps its settings but gets the new areas
    (tmp_path / "config.json").write_text('{"check_every_seconds": 12, "regions": {"hud_box": [0.005, 0.125, 0.21, 0.27]}}')
    fresh = st.load_config()
    assert fresh["check_every_seconds"] == 12
    assert fresh["regions"]["hud_box"][3] == 0.58
