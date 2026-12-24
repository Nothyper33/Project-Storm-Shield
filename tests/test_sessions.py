"""Every mission is a session with an id: it is counted once, when it ends."""
from conftest import obs, timer, win
import screen_tracker as st


def start_mission(sim, name="Resupply"):
    sim.step(obs(menu=True), 30)
    sim.step(timer(name), 30)
    sim.step(timer(name), 30)


def test_missions_get_ids_and_are_counted_once(sim):
    start_mission(sim)
    assert sim.state["session"] == 1 and sim.state["phase"] == "mission"
    assert sim.state["sessions"][0]["start"] == sim.t - 30          # start = the first time it was seen
    sim.step(obs(hud=True), 600)
    sim.step(win(), 30)
    assert sim.counted == 1 and "#1" in sim.posted[-1]
    for _ in range(6):                                              # more victory screens: still one
        sim.step(win(), 5)
    assert sim.counted == 1

    sim.step(obs(menu=True), 30)
    sim.step(timer("Rescue the Survivors"), 30)
    sim.step(timer("Rescue the Survivors"), 30)
    assert sim.state["session"] == 2
    sim.step(obs(hud=True), 600)
    sim.step(win("Rescue the Survivors", "Stonewood", 5), 30)
    assert sim.completed_ids() == [1, 2]


def test_false_mission_signals_after_a_victory_are_ignored(sim):
    """The reported bug: reward screens produced fake mission starts and extra 'complete' messages."""
    start_mission(sim)
    sim.step(obs(hud=True), 600)
    sim.step(win(), 30)
    assert sim.counted == 1
    for i in range(14):
        sim.step(timer() if i % 3 == 0 else obs(hud=True, hud_strong=True, evidence="objectives bar",
                                                ident={"timer": None, "box_name": "Resupply", "subtitle_name": None}))
        sim.step(win() if i % 2 else obs(banner="rewards"))
        sim.step(obs(loading_name="Neal", hud=True, hud_strong=True, evidence="loading screen",
                     ident={"timer": None, "box_name": None, "subtitle_name": None}))
    assert sim.counted == 1
    assert sim.state["session"] is None and sim.state["need_lobby"] is True
    assert len(sim.posted) == 1

    sim.step(obs(menu=True), 30)                                    # lobby seen: the next mission may start
    sim.step(timer("Ride the Lightning"), 30)
    sim.step(timer("Ride the Lightning"), 30)
    assert sim.state["session"] == 2


def test_solid_evidence_for_two_minutes_starts_a_mission_without_the_lobby(sim):
    start_mission(sim)
    sim.step(obs(hud=True), 600)
    sim.step(win(), 30)
    for _ in range(4):
        sim.step(timer("Fight the Storm"), 30)
    assert sim.state["session"] is None                             # still blocked
    sim.step(timer("Fight the Storm"), 30)
    assert sim.state["session"] == 2


def test_a_victory_seconds_after_a_start_is_a_false_start(sim):
    start_mission(sim)
    sim.step(win(), 5)
    assert sim.counted == 0
    assert sim.state["sessions"][-1]["status"] == "discarded"


def test_results_screen_without_a_seen_start_counts_once(sim):
    sim.step(win(), 30)
    assert sim.counted == 1
    sim.step(win(), 5)
    sim.step(obs(menu=True), 30)
    sim.step(win(), 60)
    sim.step(win(), 700)                                            # even much later: needs a new mission first
    assert sim.counted == 1


def test_leaving_a_mission_early_is_not_counted(sim):
    start_mission(sim)
    sim.step(obs(hud=True), 60)
    sim.step(obs(menu=True), 30)
    sim.step(obs(menu=True), 30)
    assert sim.counted == 0 and sim.state["sessions"][-1]["status"] == "discarded"
    assert sim.state["need_lobby"] is False                         # the lobby was just seen


def test_leaving_a_long_mission_counts_it_as_finished_once(sim):
    start_mission(sim)
    sim.step(obs(hud=True), 400)
    sim.step(obs(menu=True), 30)
    sim.step(obs(menu=True), 30)
    assert sim.counted == 1 and sim.state["unknown"] == 1
    sim.step(obs(menu=True), 30)
    assert sim.counted == 1


def test_hotbar_alone_needs_three_checks_and_a_known_loading_screen_only_one(sim):
    sim.step(obs(menu=True), 5)
    weak = obs(hud=True, evidence="hotbar", ident={"timer": None, "box_name": None, "subtitle_name": None})
    sim.step(weak, 30)
    sim.step(weak, 30)
    assert sim.state["session"] is None
    sim.step(weak, 30)
    assert sim.state["session"] == 1

    other = type(sim)(sim.cfg)
    other.step(obs(menu=True), 5)
    other.step(obs(loading_name="Resupply", hud=True, hud_strong=True, fast_start=True, evidence="loading screen",
                   ident={"timer": None, "box_name": "Resupply", "subtitle_name": None}), 5)
    assert other.state["session"] == 1 and other.state["cur_type"] == "Resupply"


def test_the_objectives_menu_names_the_mission(sim):
    sim.step(obs(menu=True), 5)
    weak = obs(hud=True, evidence="hotbar", ident={"timer": None, "box_name": None, "subtitle_name": None})
    for _ in range(3):
        sim.step(weak, 30)
    sim.step(obs(ingame_menu=True, hud=True, hud_strong=True,
                 objectives={"name": "Resupply", "zone": "Twine Peaks", "level": 76},
                 ident={"timer": None, "box_name": "Resupply", "subtitle_name": None}), 10)
    s = sim.state["sessions"][-1]
    assert (s["name"], s["zone"], s["level"]) == ("Resupply", "Twine Peaks", 76)


def test_the_loadout_tab_updates_the_hero(sim):
    loadout = {"hero": 'Cassie "Clip" Lipman', "class": "Outlander", "rarity": "Legendary",
               "abilities": ["Phase Shift"], "gadgets": ["Supply Drop"]}
    sim.step(obs(ingame_menu=True, loadout=loadout), 10)
    assert sim.state["hero"] == 'Cassie "Clip" Lipman' and sim.state["loadout"]["class"] == "Outlander"
    sim.step(obs(menu=True, hero_screen=True, hero="Steel Wool Syd"), 5)
    sim.step(obs(menu=True, hero_screen=True, hero="Steel Wool Syd"), 5)
    assert sim.state["hero"] == "Steel Wool Syd" and sim.state["loadout"] is None   # stale loadout cleared


def test_old_leftovers_are_dropped_and_closing_twice_counts_once(sim, cfg):
    st.open_session(sim.state, cfg, sim.t - 17 * 3600, name="Resupply")
    sim.step(obs(menu=True), 5)
    assert sim.counted == 0 and sim.state["phase"] == "menu"        # a 17-hour-old "mission" is forgotten

    st.open_session(sim.state, cfg, sim.t, name="Resupply")
    first = st.close_session(sim.state, cfg, sim.t + 200, "win")
    second = st.close_session(sim.state, cfg, sim.t + 201, "win")
    assert len(first) == 1 and second == [] and sim.counted == 1


def test_restarting_the_tracker_drops_a_mission_that_was_open(cfg):
    state = st.load_state()
    st.open_session(state, cfg, 1000.0, name="Resupply")
    st.reset_transient(state)
    assert state["session"] is None and state["sessions"][0]["status"] == "dropped"


def test_reset_stats_keeps_level_and_hero(cfg):
    state = st.load_state()
    state.update(level=237, hero="Syd", wins=3, quests=2, seconds=500)
    st.reset_stats(state)
    assert (state["level"], state["hero"]) == (237, "Syd") and state["wins"] == 0 and state["quests"] == 0
