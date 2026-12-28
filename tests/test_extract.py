import json

import pytest

from src import llm
from src.extract import jobs, majors

JOB = {"id": "1", "회사": "가상", "직무": "[생산팀] 설비 보전 담당 채용", "경력": "신입", "업무": ["공장 설비를 정비합니다"],
       "필수": ["전기, 기계 전공"], "우대": ["AutoCAD, CATIA, SolidWorks 사용 경험", "전기기사 자격증"]}


def item(kind, name, evidence, preferred=False):
    return {"kind": kind, "name": name, "evidence": evidence, "preferred": preferred}


def test_only_work_knowledge_and_tools_are_used():
    assert jobs.names(item("업무", "설비 정비", "설비를 정비합니다"), JOB) == ["설비 정비"]
    assert jobs.names(item("제품", "설비", "공장 설비"), JOB) == []
    assert jobs.names(item("자격", "전기기사", "전기기사 자격증"), JOB) == []


def test_guess_of_llm_is_thrown_away():
    assert jobs.names(item("지식", "통계", "통계 지식이 필요할 수 있습니다"), JOB) == []
    assert jobs.names(item("지식", "전기, 기계", "전기·기계 전공"), JOB) == ["전기", "기계"]


@pytest.mark.parametrize("name, evidence, kept", [
    ("Python", "공장 설비를 정비합니다", False),            # 구절은 진짜지만 이름과 상관이 없다
    ("인사 관리", "공장 설비를 정비합니다", False),
    ("설비 유지보수", "공장 설비를 정비합니다", True),      # 줄이거나 바꿔 쓴 이름
    ("전기공학", "전기, 기계 전공", True),
])
def test_real_evidence_must_support_the_name(name, evidence, kept):
    assert jobs.names(item("업무", name, evidence), JOB) == ([name] if kept else [])


def test_common_words_do_not_support_a_name():
    assert not jobs.supports("재고를 관리합니다", "영업 관리")
    assert not jobs.supports("신제품을 개발합니다", "소프트웨어 개발")
    assert jobs.supports("파이썬으로 자료를 분석합니다", "Python")         # 글자는 달라도 같은 역량


def test_job_title_can_support_the_name():
    casino = {**JOB, "직무": "[CASINO] 신입 G·M", "업무": [], "필수": [], "우대": []}
    assert jobs.names(item("업무", "카지노 게임 운영", "신입 G·M"), casino) == ["카지노 게임 운영"]
    assert jobs.names(item("도구", "Python", "신입 G·M"), casino) == []


def test_skills_with_evidence():
    answer = {"items": [item("지식", "전기, 기계", "전기, 기계 전공"), item("도구", "AutoCAD", "AutoCAD", True)]}
    required, preferred = jobs.skills(answer, JOB)
    assert required["Electrical Engineering"] == "전기, 기계 전공"
    assert required["Facility Maintenance"] == "설비 보전 담당"               # 직무명에서 바로 읽은 것
    assert {"AutoCAD", "CATIA", "SolidWorks"} <= set(preferred)              # LLM은 AutoCAD 만 적었다
    assert not set(required) & set(preferred)


def test_preferred_lines_are_split():
    rows = ["전기 전공", "우대사항", "PLC 경험", "자격사항", "졸업자", "영어 우대"]
    assert jobs.split_preferred(rows) == (["전기 전공", "졸업자"], ["PLC 경험", "영어 우대"])


def test_work24_jobs(monkeypatch):
    notice = {"empSeqno": "9", "empBusiNm": "가상", "empWantedTitle": "품질관리 신입 채용", "last_seen": "20261222",
              "recruits": [{"empRecrNm": "경력(종합직)", "empWantedCareerNm": "경력무관", "jobCont": "<p>1. 제품 검사</p>", "sptCertEtc": ""}]}
    monkeypatch.setattr(jobs.work24, "load", lambda: [notice])
    job, = jobs.work24_jobs()
    assert job["직무"] == "품질관리 신입 채용" and job["경력"] == "신입/경력" and job["업무"] == ["제품 검사"]


def test_major_answer_is_checked():
    courses = ["간호관리학", "소방학개론", "경영학 원론", "C프로그래밍"]
    answers = [{"skills": [{"skill": "Management", "courses": ["간호관리학", "경영학원론"]},      # 띄어쓰기는 봐주고, 간호관리학은 거른다
                           {"skill": "Law", "courses": ["헌법"]},                              # 없는 과목
                           {"skill": "마법", "courses": ["간호관리학"]}]}]                       # 사전에 없는 역량
    assert majors.clean(answers, courses) == {"Management": ["경영학 원론"]}
    found = majors.develops(answers, courses)
    assert found["Occupational Safety"] == ["소방학개론"] and found["Programming"] == ["C프로그래밍"]


def test_answers_are_saved_and_not_asked_again(tmp_path, monkeypatch):
    asked = []

    def ask(system, user, schema):
        asked.append(user)
        if user == "나쁜 질문":
            raise ValueError("실패")
        return {"skills": []}
    monkeypatch.setattr(llm, "ask", ask)
    monkeypatch.setattr(llm, "client", lambda: None)
    path = tmp_path / "답.json"
    questions = {"a": "질문 1", "b": "나쁜 질문"}
    assert set(llm.ask_all(questions, "규칙", majors.Answer, path)) == {"a"}
    asked.clear()
    llm.ask_all(questions, "규칙", majors.Answer, path)
    assert asked == ["나쁜 질문"]                                              # 실패한 것만 다시 묻는다
    asked.clear()
    llm.ask_all({"a": "질문 1"}, "바뀐 규칙", majors.Answer, path)
    assert asked == ["질문 1"]                                                 # 프롬프트가 바뀌면 다시 묻는다
    assert len(json.loads(path.read_text(encoding="utf-8"))) == 2


def test_stops_when_everything_fails(tmp_path, monkeypatch):
    def ask(*args):
        raise ValueError
    monkeypatch.setattr(llm, "ask", ask)
    monkeypatch.setattr(llm, "client", lambda: None)
    with pytest.raises(SystemExit):
        llm.ask_all({"a": "질문"}, "규칙", majors.Answer, tmp_path / "답.json")
