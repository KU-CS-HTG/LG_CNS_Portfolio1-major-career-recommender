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
