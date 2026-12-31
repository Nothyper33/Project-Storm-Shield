import updater


def test_picks_the_app_from_the_newest_release():
    releases = [{"tag_name": "v3", "draft": True, "assets": [{"name": "Storm.Shield.exe"}]},
                {"tag_name": "v2", "assets": [{"name": "Update.exe"}, {"name": "Storm.Shield.exe"}]},
                {"tag_name": "v1", "assets": [{"name": "Storm.Shield.exe"}]}]
    tag, asset = updater.newest(releases)
    assert tag == "v2" and asset["name"] == "Storm.Shield.exe"
