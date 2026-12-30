import screen_tracker as st


class Reply:
    status_code = 200

    def __init__(self, mid):
        self.mid = mid

    def raise_for_status(self):
        pass

    def json(self):
        return {"id": self.mid}


def fake_discord(monkeypatch):
    calls, ids = [], iter(range(1, 100))
    for verb in ("post", "patch", "delete"):
        def call(url, verb=verb, **kw):
            calls.append((verb, url, kw.get("json")))
            return Reply(str(next(ids)))
        monkeypatch.setattr(st.requests, verb, call)
    return calls


def test_only_the_newest_message_pings(monkeypatch):
    calls, state = fake_discord(monkeypatch), {"last_ping": None}
    st.publish("hook", state, {"ping": "@everyone"}, "first", ping=True)
    st.publish("hook", state, {"ping": "@everyone"}, "second", ping=True)
    assert calls[1][2]["content"] == "@everyone second"
    assert calls[2] == ("patch", "hook/messages/1", {"content": "first", "allowed_mentions": {"parse": []}})


def test_dashboard_moves_to_the_bottom_silently(monkeypatch):
    calls = fake_discord(monkeypatch)
    state = {**st.DEFAULT_STATE, "dashboard_id": "old"}
    st.upsert_dashboard("hook", state, bottom=True)
    assert [c[:2] for c in calls] == [("post", "hook?wait=true"), ("delete", "hook/messages/old")]
    assert calls[0][2]["flags"] == st.SILENT and state["dashboard_id"] == "1"


def test_user_id_and_off():
    assert st.mention("123456789012345678")[0] == "<@123456789012345678>"
    assert st.mention("")[0] == "" and st.mention("@someone")[0] == ""
