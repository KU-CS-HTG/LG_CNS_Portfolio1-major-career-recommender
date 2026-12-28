"""Neo4j에서 계산한 결과가 파일로 계산한 결과와 같은지 본다. .env 에 Neo4j가 설정되어 있을 때만 실행한다."""
import json

import pytest

from src.app.recommend import recommend
from src.graph import db
from src.graph.build import OUTPUT
from src.graph.score import Graph
from src.skills.dictionary import load

pytestmark = pytest.mark.skipif(not db.configured(), reason=".env 에 NEO4J_URI 가 없음")


@pytest.fixture(scope="module")
def data():
    return {**json.loads(OUTPUT["예시"].read_text(encoding="utf-8")), "source": "테스트"}


@pytest.fixture(scope="module")
def both(data):
    db.save(data)
    yield Graph(data), db.Neo4jGraph("테스트")
    db.run(db.CLEAR, graph="테스트")


def same(a, b):
    assert [{**x, "score": 0} for x in a] == [{**x, "score": 0} for x in b]
    assert [list(x["matched"]) for x in a] == [list(x["matched"]) for x in b]
    assert [x["score"] for x in a] == pytest.approx([x["score"] for x in b])


def test_graph_comes_back_unchanged(both, data):
    assert both[1].data == data
    for a, b in zip(both[0].jobs, both[1].jobs):
        assert list(a["requires"]) == list(b["requires"]) and list(a["prefers"]) == list(b["prefers"])


def test_same_major_ranking(both):
    skills = list(load())
    for interests in [[s] for s in skills] + [skills[i:i + 3] for i in range(len(skills))] + [["SQL", "Database"], ["Python", "Python"], []]:
        same(both[0].rank_majors(interests), both[1].rank_majors(interests))


def test_same_job_ranking(both):
    for major in both[0].majors:
        for career in ("신입", "경력", None):
            same(both[0].rank_jobs(major, career), both[1].rank_jobs(major, career))


def test_same_recommendation(both):
    for skills in (["Data Analysis", "Statistics"], ["Food Science"], ["Python", "Machine Learning"], ["Optics"]):
        assert recommend(both[0], skills, [1], ["음악"]) == recommend(both[1], skills, [1], ["음악"])


def test_same_graph_is_not_saved_twice(both, data):
    assert db.save(data) is False


def test_other_graphs_are_untouched(both, data):
    db.save({**data, "source": "테스트2", "jobs": []})
    try:
        assert db.Neo4jGraph("테스트2").jobs == [] and len(db.Neo4jGraph("테스트").jobs) == len(data["jobs"])
    finally:
        db.run(db.CLEAR, graph="테스트2")
