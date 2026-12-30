import copy

import endurance
import screen_tracker as st


def reading(**kw):
    return {"wave": None, "completed": None, "knocked": False, "lives": None, "survived": None, "score": None, **kw}


def test_a_run_from_wave_14_to_the_score_screen():
    state, cfg = copy.deepcopy(st.DEFAULT_STATE), st.DEFAULT_CONFIG
    step = lambda now, **kw: [e["text"] for e in endurance.update(state, reading(**kw), False, cfg, now)]
    first = step(0, wave=14)
    assert "started" in first[0] and "Wave 15 is next" in first[1]
    assert step(1, wave=14) == []
    assert "14/30" in step(100, wave=15, completed=14)[0]
    assert "knocked down" in step(200, knocked=True, lives=5)[0]
    assert step(201, knocked=True) == []                       # same knock-down
    assert "14/30 waves survived" in step(260, survived=14)[0]
    assert "137,448" in step(270, score="137,448")[0]
    assert state["endurance"] is None and step(280, score="137,448") == []
