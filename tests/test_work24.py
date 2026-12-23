import json

import pytest

from src.collect import work24


def save(folder, day, *notices):
    rows = [{"empSeqno": seq, "empWantedTitle": title, "recruits": []} for seq, title in notices]
    (folder / f"raw_{day}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


def test_load_merges_days(tmp_path):
    save(tmp_path, "20261222", ("1", "처음 제목"), ("2", "그날만 있던 공고"))
    save(tmp_path, "20261229", ("1", "고친 제목"), ("3", "새 공고"))
    found = {n["empSeqno"]: n for n in work24.load(tmp_path)}
    assert set(found) == {"1", "2", "3"}
    assert found["1"]["empWantedTitle"] == "고친 제목"
    assert (found["1"]["first_seen"], found["1"]["last_seen"]) == ("20261222", "20261229")


def test_key_is_never_shown(monkeypatch):
    import requests
    monkeypatch.setenv("WORK24_API_KEY", "SECRET")
    monkeypatch.setattr(work24.time, "sleep", lambda s: None)

    def fail(*args, **kwargs):
        raise requests.ConnectionError("https://example.com?authKey=SECRET")
    monkeypatch.setattr(requests, "get", fail)
    with pytest.raises(SystemExit) as e:
        work24.call("210L21")
    assert "SECRET" not in str(e.value)
