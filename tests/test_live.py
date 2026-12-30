import screen_tracker as st
from conftest import obs, win


def test_only_short_lived_screens_jump_the_queue():
    state = {"phase": "mission", "session": 1}
    assert st.urgent_key(obs(), state) == ""
    assert st.urgent_key(obs(menu=True), state) == ""          # menus keep the slower pace
    assert st.urgent_key(win(), state)
    assert st.urgent_key(win(), {"phase": "results", "session": None}) == ""
