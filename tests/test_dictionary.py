import pytest

from src.skills.check import example_jobs, line_skills, taught, unreachable
from src.skills.dictionary import accepted, from_courses, from_posting, from_student, load, parse


@pytest.mark.parametrize("term, skills", [
    ("해외 영업", ["Sales"]),                          # 띄어쓰기가 달라도 찾는다
    ("품질 관리", ["Quality Management"]),
    ("안전관리", ["Occupational Safety"]),
    ("Python으로 개발", ["Python"]),                   # 영어 단어 뒤에 조사가 붙어도 찾는다
    ("PLC를 다뤄 본 분", ["PLC"]),
    ("C", ["C"]),
    ("JAVA", ["Java"]),
    ("JavaScript", ["JavaScript"]),                   # Java 가 아니다
    ("데이터 품질", []),                               # 제품의 품질을 관리하는 일이 아니다
    ("산업안전기사", ["Occupational Safety"]),          # '안전기사' 안의 '전기' 를 전기공학으로 보지 않는다
    ("유전자 실험", ["Life Science"]),                               # '유전자' 안의 '전자' 를 전자공학으로 보지 않는다
    ("성실한 분", []),
    ("R, Python", ["Python", "R"]),
    ("R/F 회로 설계", ["Electrical Engineering"]),      # 무선 주파수(RF)를 R 언어로 보지 않는다
    ("Equivalent Circuit", ["Electrical Engineering"]),
    ("Maintenance 유경험자", ["Facility Maintenance"]),
    ("Software Maintenance", []),
    ("트렌드 분석", ["Marketing"]),
    ("기술 트렌드 분석", []),
])
def test_from_posting(term, skills):
    assert from_posting(term) == skills


def test_parent_is_dropped_when_child_is_found():
    assert load()["Deep Learning"].parent == "Machine Learning"
    assert from_posting("딥러닝 기반 AI 모델 개발") == ["Deep Learning"]


@pytest.mark.parametrize("word, skill", [
    ("법", "Law"), ("약", "Pharmaceutical Science"), ("안전", "Occupational Safety"), ("소방", "Occupational Safety"),
    ("주식", "Finance"), ("인공지능", "Machine Learning"), ("신소재", "Materials Engineering"), ("유튜브", "Media Content"),
    ("데이터", "Data Analysis"), ("로봇", "Robotics"), ("패션", "Fashion"), ("식품", "Food Science"),
])
def test_from_student(word, skill):
    assert from_student(word) == [skill]


@pytest.mark.parametrize("word", ["음악", "환경"])
def test_unknown_interest_is_not_forced(word):
    assert from_student(word) == []


def test_from_courses():
    found = from_courses(["소방학개론", "형법총론", "간호관리학", "컴퓨터그래픽스", "통계프로그래밍"])
    assert found["Occupational Safety"] == ["소방학개론"]
    assert found["Law"] == ["형법총론"]
    assert found["Programming"] == ["통계프로그래밍"]
    assert "Management" not in found and "Graphic Design" not in found


@pytest.mark.parametrize("skill, courses, ok", [
    ("Management", ["간호관리학", "경영학원론"], ["경영학원론"]),
    ("Design", ["전공실기", "도시계획론"], []),
    ("Human Resources", ["사회복지실천론", "인사관리"], ["인사관리"]),
    ("Law", ["형법총론"], ["형법총론"]),                 # 규칙이 없는 역량은 그대로 인정한다
])
def test_accepted(skill, courses, ok):
    assert accepted(skill, courses) == ok


def test_every_skill_can_be_reached_from_a_major():
    assert unreachable(taught()) == []


def test_mistakes_in_dictionary_are_reported():
    with pytest.raises(ValueError, match="모르는 칸"):
        parse("Law: {상위역량: Management}")
    with pytest.raises(ValueError, match="사전에 없습니다"):
        parse("Law: {상위: Managment}")


def test_example_jobs_are_usable():
    jobs = example_jobs()
    assert len({j["id"] for j in jobs}) == len(jobs)
    for job in jobs:
        assert "(가상)" in job["회사"]
        assert line_skills(job), job["직무"]


@pytest.mark.parametrize("term, skills", [
    ("사전 감사 점검", []),                             # 품질 Audit 이지 회계감사가 아니다
    ("품질 감사", ["Quality Management"]),
    ("내부 감사", ["Accounting"]),
    ("서버 구축", ["Operating Systems"]),
    ("VMWare", ["Cloud"]),
    ("공정품질 관리", ["Quality Management"]),           # Process Engineering 의 상위는 화학공학이다
    ("공정 개선", ["Process Engineering"]),
    ("의료기기 생산", []),                              # 만드는 일이지 생산을 관리하는 일이 아니다
    ("생산 업무", []),
    ("생산계획 수립", ["Production Management"]),
])
def test_mistakes_found_in_real_postings(term, skills):
    assert from_posting(term) == skills


def test_courses_the_llm_missed():
    found = from_courses(["인공지능", "인공지능윤리교육", "소비자행동론"])
    assert found == {"Machine Learning": ["인공지능"], "Marketing": ["소비자행동론"]}


def test_mistakes_found_in_the_first_full_graph():
    assert from_posting("관광학") == ["Hospitality"]                        # '관광학' 안의 '광학'
    assert from_posting("네트워크 장비 점검") == ["Network"]
    assert from_posting("설비 점검") == ["Facility Maintenance"]
    assert accepted("Law", ["보건의료법규", "민법총칙"]) == ["민법총칙"]
    assert accepted("Economics", ["한국사회경제사", "경제지리학", "국제정치경제", "미시경제학"]) == ["미시경제학"]
    assert accepted("Mechanical Engineering", ["재료역학", "구조역학", "열역학"]) == ["열역학"]


@pytest.mark.parametrize("term, skills", [
    ("토목공학", ["Construction"]), ("행정법", ["Law"]), ("상법", ["Law"]), ("방법", []),
    ("유전자 실험", ["Life Science"]), ("생명공학", ["Life Science"]), ("급여 관리", ["Human Resources"]),
    ("재료역학", ["Mechanical Engineering"]), ("장비 점검", []), ("서버 개발", ["Software Engineering"]),
])
def test_words_the_llm_actually_used(term, skills):
    assert from_posting(term) == skills


def test_wrong_courses_in_the_llm_answers():
    assert accepted("Food Science", ["동물사료영양학", "식품위생학"]) == ["식품위생학"]
    assert accepted("Numerical Analysis", ["공업수학", "수치해석"]) == ["수치해석"]
    assert accepted("Mechanical Design", ["피난및내화설계", "최적설계"]) == ["최적설계"]
    assert accepted("Real Estate", ["주거관리"]) == []
