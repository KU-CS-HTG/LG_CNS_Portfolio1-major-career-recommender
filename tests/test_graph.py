import json

import pytest

from src.graph import build
from src.graph.score import Graph, match, strength


def job(id, requires, prefers=(), career="신입"):
    return {"id": id, "company": "가상", "role": id, "career": career, "source": "예시", "url": "", "seen": "",
            "requires": dict.fromkeys(requires, "구절"), "prefers": dict.fromkeys(prefers, "구절")}


def graph(jobs=()):
    majors = {
        "통계학과": {"Statistics": ["가", "나", "다"], "Data Analysis": ["라", "마", "바"]},
        "심리학과": {"Statistics": ["심리통계"]},
        "컴퓨터공학과": {"Programming": ["가", "나", "다"], "Database": ["데이터베이스", "DB설계", "DB실습"]},
        "부동산학과": {"Real Estate": ["가", "나", "다"]},
        "국어국문학과": {},
    }
    return Graph({"source": "예시", "majors": [{"name": n, "develops": d} for n, d in majors.items()], "jobs": list(jobs)})


def test_strength():
    assert [strength(["과목"] * n) for n in (1, 2, 3, 9)] == [pytest.approx(1 / 3), pytest.approx(2 / 3), 1, 1]


def test_match_goes_up_only():
    assert match(["SQL"], {"Database"}) == {"SQL": "Database"}
    assert match(["Database"], {"SQL"}) == {}


def test_major_without_skills_is_not_recommended():
    assert "국어국문학과" not in graph().majors


def test_rank_majors():
    ranked = graph().rank_majors(["Statistics", "Data Analysis"])
    assert [m["name"] for m in ranked] == ["통계학과", "심리학과"]
    assert ranked[0]["score"] == pytest.approx(1) and ranked[1]["score"] < 1 / 3
    assert ranked[1]["courses"] == {"Statistics": ["심리통계"]}


def test_rare_skill_counts_more():
    g = graph()
    assert g.weight("Real Estate") > g.weight("Statistics")
    assert g.rank_majors(["Statistics", "Real Estate"])[0]["name"] == "부동산학과"


def test_parent_counts_half():
    assert graph().rank_majors(["SQL"])[0]["score"] == pytest.approx(0.5)


def test_interest_no_major_teaches_is_ignored():
    g = graph()
    assert g.weight("Fashion") is None and g.rank_majors(["Fashion"]) == []


def test_rank_jobs():
    g = graph([job("맞음", ["Statistics", "Data Analysis"]), job("일부", ["Statistics", "Accounting", "Law"]),
               job("다름", ["Fashion"]), job("경력직", ["Statistics"], career="경력")])
    ranked = g.rank_jobs("통계학과")
    assert [j["job"]["id"] for j in ranked] == ["맞음", "일부"]
    assert ranked[0]["score"] == pytest.approx(1) and ranked[1]["to_prepare"] == ["Accounting", "Law"]
    assert "경력직" in [j["job"]["id"] for j in g.rank_jobs("통계학과", career=None)]


def test_one_shared_course_or_one_skill_is_not_a_perfect_match():
    g = graph([job("한 가지", ["Statistics"])])
    assert g.rank_jobs("심리학과")[0]["score"] < 0.3
    assert g.rank_jobs("통계학과")[0]["score"] < 0.6


def test_build_and_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(build, "major_nodes", lambda: graph().data["majors"])
    monkeypatch.setattr(build.job_extract, "sources", lambda: {"예시": [{}]})
    monkeypatch.setattr(build.job_extract, "extract", lambda source, rows: [job("통계 담당", ["Statistics"])])
    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "OUTPUT", {"예시": tmp_path / "data" / "그래프.json"})
    build.main()
    saved = json.loads((tmp_path / "data" / "그래프.json").read_text(encoding="utf-8"))
    assert saved["jobs"][0]["requires"] == {"Statistics": "구절"}
    assert "이어지는 신입 직무가 없는 전공 2개: 컴퓨터공학과, 부동산학과" in capsys.readouterr().out


def test_why(tmp_path, monkeypatch, capsys):
    build.save(graph([job("통계 담당", ["Statistics"])]).data, tmp_path / "g.json")
    monkeypatch.setattr(build, "OUTPUT", {"예시": tmp_path / "g.json", "고용24": tmp_path / "없음.json"})
    build.why(["통계학과", "국어국문학과"])
    out = capsys.readouterr().out
    assert "Statistics | 공고: 구절 | 과목: 가, 나, 다" in out and "국어국문학과: 이어지는 신입 직무가 없습니다" in out
