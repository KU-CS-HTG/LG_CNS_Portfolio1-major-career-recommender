import json

import pytest

from src.app import check, explain, service, student, web
from src.app.recommend import pick_courses, rank_majors, recommend
from src.graph.score import Graph

WORDS = {  # 점검용 학생의 답에서 LLM이 옮겨 적을 말
    1: (["식품", "건강"], ["화학 실험", "빵 만들기"], []), 2: (["법", "사회 문제"], ["모의재판 동아리"], []),
    3: (["기계", "로봇"], ["로봇팔"], []), 4: (["생명과학", "약"], ["미생물 관찰"], []),
    5: (["그림 그리는 거", "포스터 만들기"], ["축제 포스터"], []), 6: (["주식", "경제 뉴스"], ["동아리 회계"], []),
    7: (["배터리", "신소재"], ["전지 만드는 실험"], []), 8: (["안전", "소방"], ["학교 안전 지킴이 활동"], []),
    9: (["유튜브 영상 만들기"], ["영상 편집"], []), 10: (["인공지능", "게임"], ["파이썬", "게임"], []),
    11: (["음악", "환경"], ["밴드부"], []), 12: (["잘 모르겠어"], ["딱히 없어"], []), 13: (["패션"], ["옷"], ["기계"]),
}
CASES = json.loads(check.STUDENTS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def graph():
    from src.graph.build import OUTPUT
    return Graph.read(OUTPUT["예시"])


def use(monkeypatch, likes=(), activities=(), dislikes=()):
    monkeypatch.setattr(student.llm, "ask", lambda *a: {"likes": list(likes), "activities": list(activities), "dislikes": list(dislikes)})


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["설명"][:10])
def test_check_students(case, graph, monkeypatch):
    use(monkeypatch, *WORDS[case["id"]])
    assert check.problems(case, service.answer(graph, *case["답"])) == []


def test_words_the_student_did_not_say_are_dropped():
    words = {"likes": ["기계", "반도체"], "activities": [], "dislikes": []}
    assert student.to_skills(words, "기계가 좋아") | {"words": {}} == {"skills": ["Mechanical Engineering"], "missed": [], "words": {}}


def test_shortened_words_are_accepted():
    text = "동아리 회계를 맡아서 장부를 정리했어. 옷을 직접 만들어 봤어"
    assert student.is_said("회계 장부 정리", text) and student.is_said("옷 만들기", text)
    assert student.from_student("장부 정리") == ["Accounting"]
    assert not student.is_said("회계 자격증", text) and not student.is_said("빵 만들기", text) and not student.is_said("", text)
    words = {"likes": [], "activities": ["회계 장부 정리", "옷 만들기"], "dislikes": []}
    assert student.to_skills(words, text)["skills"] == ["Accounting", "Fashion"]


def test_tool_the_llm_missed_is_read_from_the_answer():
    words = {"likes": ["게임"], "activities": ["간단한 게임"], "dislikes": []}
    assert student.to_skills(words, "게임\n파이썬으로 간단한 게임을 만들어 봤어")["skills"] == ["Python"]
    words = {"likes": ["게임"], "activities": [], "dislikes": ["파이썬"]}
    assert student.to_skills(words, "게임은 좋은데 파이썬은 싫어")["skills"] == []


def test_disliked_field_is_removed_even_if_llm_also_lists_it_as_liked():
    words = {"likes": ["기계", "패션"], "activities": [], "dislikes": ["기계"]}
    assert student.to_skills(words, "기계는 싫고 패션이 좋아")["skills"] == ["Fashion"]


def test_read_leans():
    assert student.read_leans("①, 3번이랑 5") == [1, 3] and student.read_leans("") == []


def test_every_choice_we_offer_is_in_the_dictionary():
    offered = student.ASK_AGAIN.split("?")[1].replace("/", ",").replace("·", ",").split(",")
    offered += [w for h in student.HINTS for w in h.removeprefix("예:").split(",")]
    assert [w for w in offered if not student.from_student(w.strip())] == []


def test_computer_words_of_students():
    assert all(student.from_student(w) == ["Programming"] for w in ("컴퓨터", "정보", "정보 과목"))
    assert student.from_student("환경 정보") == [] and student.from_student("정보보안") == ["Security"]


def test_lean_that_does_not_fit_the_major_is_told(graph):
    r = recommend(graph, ["Data Analysis"], [2])
    assert r["majors"][0]["name"] == "통계학과" and any("끌린다고 한 일" in c for c in explain.cautions(r))
    assert not any("끌린다고 한 일" in c for c in explain.cautions(recommend(graph, ["Data Analysis"], [1])))


def test_job_that_asks_for_python_counts_as_programming(graph):
    assert recommend(graph, ["Programming"])["no_jobs"] == []


def test_one_phrase_is_shown_once(graph):
    phrase = "Python, JAVA, Vue.JS"
    job = {"id": "x", "company": "", "role": "", "career": "신입", "url": "", "seen": "20261222", "prefers": {},
           "requires": {"C++": phrase, "Java": phrase, "Programming": phrase}}
    major = {"name": "가상학과", "schools": 10, "develops": {"Programming": ["웹프로그래밍"], "Java": ["자바프로그래밍"]}}
    r = recommend(Graph({**graph.data, "majors": [major], "jobs": [job]}), ["Programming"])
    [group] = r["jobs"][0]["learn"]
    assert group["posting"] == phrase and len(group["skills"]) == 3 and group["skills"][-1]["from"] == "프로그래밍"
    assert "따로 익힐 것: C++" in explain.facts(r) and r["jobs"][0]["seen"] == "2026-12-22"


def test_topic_marker():
    assert [explain.topic(w)[-1] for w in ("게임", "컴퓨터")] == ["은", "는"]


def test_ask_again_only_once(graph, monkeypatch):
    use(monkeypatch)
    assert service.answer(graph, "모르겠어", "", "3")["ask_again"]
    r = service.answer(graph, "모르겠어", "", "3", again="모르겠어")
    assert not r["ask_again"] and r["majors"] == []


def test_lean_changes_only_close_majors(graph):
    first = graph.rank_majors(["Food Science"])[0]["name"]
    assert rank_majors(graph, ["Food Science"], [2])[0]["name"].startswith("식품") and first.startswith("식품")
    assert all(0 <= m["score"] <= 1 for m in rank_majors(graph, ["Food Science"], [5]))


def test_courses_that_teach_many_shared_skills_come_first():
    develops = {"Statistics": ["통계", "금융통계"], "Finance": ["금융통계"], "Law": ["민법"]}
    assert [c["name"] for c in pick_courses(develops, {"Statistics", "Finance"}, set())] == ["금융통계", "통계", "민법"]


def test_interest_is_not_left_out_of_the_courses():
    develops = {"Programming": ["웹", "앱", "파이썬"], "Machine Learning": ["머신러닝", "강화학습"]}
    assert [c["name"] for c in pick_courses(develops, {"Programming"}, {"Machine Learning"})] == ["웹", "앱", "머신러닝"]


def test_everything_shown_has_evidence(graph):
    r = recommend(graph, ["Data Analysis", "Statistics"], [1])
    assert r["majors"][0]["name"] == "통계학과" and len(r["courses"]) == 3 and 1 <= len(r["jobs"]) <= 3
    assert all(g["posting"] and x["courses"] for j in r["jobs"] for g in j["learn"] for x in g["skills"])
    assert "통계학과" in explain.facts(r)


def test_list_of_majors_is_not_something_to_prepare(graph):
    job = {"id": "x", "company": "", "role": "", "career": "신입", "url": "", "seen": "", "prefers": {},
           "requires": {"Statistics": "통계", "SQL": "SQL 사용", "Chemical Engineering": "전자공학, 화학공학 중 하나"}}
    r = recommend(Graph({**graph.data, "jobs": [job]}), ["Statistics"])
    assert [x["skill"] for x in r["jobs"][0]["prepare"]] == ["SQL"] and r["jobs"][0]["wants"] == ["전자공학, 화학공학 중 하나"]


def test_weak_result_is_told(graph):
    r = recommend(graph, ["Economics"])                       # 경제학과: 이어지는 공고가 있지만 점수가 낮다
    assert r["jobs"][0]["weak"] and any("부족" in c for c in explain.cautions(r))


def test_no_job_is_told(graph):
    r = recommend(graph, ["Optics"])                          # 안경광학과: 이어지는 공고가 없다
    assert not r["jobs"] and any("공고가 없습니다" in c for c in explain.cautions(r))


def test_web(graph, monkeypatch):
    use(monkeypatch, ["패션"])
    monkeypatch.setattr(web, "explain", lambda r: "설명")
    client = web.create_app(graph).test_client()
    assert "가상의 예시 공고" in client.get("/").get_data(as_text=True)
    r = client.post("/api/recommend", json={"interest": "패션"}).get_json()
    assert r["majors"] and client.get(f"/api/explain/{r['id']}").get_json() == {"text": "설명"}
    assert client.get("/api/explain/없음").status_code == 404
    assert client.post("/api/recommend", data="x").status_code == 200


def test_web_error_is_shown_kindly(graph, monkeypatch):
    def broken(*a):
        raise RuntimeError("비밀 정보")
    monkeypatch.setattr(student.llm, "ask", broken)
    res = web.create_app(graph).test_client().post("/api/recommend", json={"interest": "패션"})
    assert res.status_code == 502 and "비밀" not in res.get_data(as_text=True)
