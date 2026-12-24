import pytest
import screen_tracker as st


@pytest.fixture
def empty(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "_language_ready", False)
    monkeypatch.setattr(st, "LOCAL_TESSDATA", str(tmp_path / "tessdata"))
    monkeypatch.setattr(st, "TESS", str(tmp_path / "tesseract.exe"))
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path / "nowhere"))
    return tmp_path / "tessdata"


def test_existing_file_is_used_without_downloading(empty, monkeypatch):
    empty.mkdir()
    (empty / "eng.traineddata").write_bytes(b"data")
    monkeypatch.setattr(st.requests, "get", lambda *a, **k: pytest.fail("downloaded"))
    st.ensure_language_data()
    assert st.os.environ["TESSDATA_PREFIX"] == str(empty)


def test_failed_download_explains_what_to_do(empty, monkeypatch):
    def offline(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(st.requests, "get", offline)
    with pytest.raises(RuntimeError, match="put it in"):
        st.ensure_language_data()
    assert not (empty / "eng.traineddata").exists()
