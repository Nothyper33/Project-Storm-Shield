import copy

import endurance
import screen_tracker as st


def reading(**kw):
    return {"wave": None, "completed": None, "knocked": False, "lives": None, "survived": None, "score": None, **kw}


def test_a_run_from_wave_14_to_the_score_screen():
    state, cfg = copy.deepcopy(st.DEFAULT_STATE), st.DEFAULT_CONFIG
    step = lambda now, **kw: [e["text"] for e in endurance.update(state, reading(**kw), False, cfg, now)]
    assert step(-1, wave=14) == []                             # one read is not enough
    first = step(0, wave=14)
    assert "started" in first[0] and "Wave 15 is next" in first[1]
    assert step(1, wave=14) == []
    step(99, wave=15)
    assert "14/30" in step(100, wave=15, completed=14)[0]
    assert "knocked down" in step(200, knocked=True, lives=5)[0]
    assert step(201, knocked=True) == []                       # same knock-down
    assert "14/30 waves survived" in step(260, survived=14)[0]
    assert "137,448" in step(270, score="137,448")[0]
    assert state["endurance"] is None and step(280, score="137,448") == []


def test_stats_after_a_run():
    state, cfg = copy.deepcopy(st.DEFAULT_STATE), st.DEFAULT_CONFIG
    endurance.update(state, reading(wave=30), False, cfg, 0)
    endurance.update(state, reading(wave=30), False, cfg, 1)
    endurance.update(state, reading(survived=30), False, cfg, 600)
    endurance.update(state, reading(score="137,448"), False, cfg, 610)
    s = state["endurance_stats"]
    assert (s["runs"], s["completed"], s["seconds"], s["best_wave"], s["best_score"]) == (1, 1, 599, 30, "137,448")
    assert s["history"][0]["score"] == "137,448"


def test_a_misread_wave_does_not_stick():
    state, cfg = copy.deepcopy(st.DEFAULT_STATE), st.DEFAULT_CONFIG
    step = lambda now, wave: endurance.update(state, reading(wave=wave), False, cfg, now)
    step(0, 1), step(1, 1)
    step(2, 11)                                                # a single bad read changes nothing
    assert state["endurance"]["wave"] == 1
    for now in range(3, 7):                                    # even if a wrong number gets in...
        step(now, 11)
    for now in range(7, 11):                                   # ...the real one takes over again
        step(now, 2)
    assert state["endurance"]["wave"] == 2
