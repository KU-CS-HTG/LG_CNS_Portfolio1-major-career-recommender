import pandas as pd
import pytest

from src.collect.courses import DATA, OUTPUT, build, common, course_key, major_names


def test_major_names_are_unified():
    names = pd.Series(["경영학과", "경영학부(야)", "경영과", "AI스쿨 컴퓨터공학과", "사회복지학 전공"])
    assert list(major_names(names)) == ["경영학", "경영학", "경영학", "컴퓨터공학", "사회복지학"]


@pytest.mark.parametrize("name", ["회계원리", "회계원리 2", "회계원리II", "회계원리(1)", "회계원리 및 연습"])
def test_same_course_has_same_key(name):
    assert course_key(name) == "회계원리"


def test_common_courses_at_the_cutoff_are_all_or_nothing():
    # 5곳이 여는 과목 19개와 2곳만 여는 과목 3개. 20번째 자리를 3개가 다투므로 모두 뺀다
    rows = [(f"대학{s}", f"과목{c:02d}") for c in range(19) for s in range(5)]
    rows += [(f"대학{s}", f"드문과목{c}") for c in range(3) for s in range(2)]
    rows += [(f"대학{s}", "교양") for s in range(5, 20)]
    g = pd.DataFrame(rows, columns=["학교명", "과목"]).assign(key=lambda d: d["과목"])
    assert not common(g)["과목명"].str.startswith("드문").any()


def test_build_keeps_only_majors_in_ten_schools():
    def rows(major, schools):
        return [(f"대학{s}", major, f"{major} 과목 {c}번째") for s in range(schools) for c in range(12)]
    raw = pd.DataFrame(rows("수산학과", 10) + rows("천문학과", 9), columns=["학교명", "학부·과(전공)명", "교육과정"])
    pairs = pd.DataFrame(columns=["이름", "상대", "결정"])
    statistics = pd.DataFrame({"과목명": ["수리통계학"], "대학수": [38], "전체대학": [39]})
    assert set(build(raw, pairs, statistics)["표준학과"]) == {"수산학", "통계학"}


def test_saved_table():
    t = pd.read_csv(OUTPUT)
    size = t.groupby("표준학과").size()
    assert len(size) == 128 and size.max() <= 60
    assert (t["전체대학"] >= 10).all() and (t["대학수"] <= t["전체대학"]).all()
    assert (DATA / "비슷한_학과.csv").exists()


def test_standard_majors_are_reproduced_from_the_department_list():
    import pandas as pd

    from src.collect import courses as c
    d = pd.read_csv(c.DATA / "대학별_학과.csv")
    d["name"] = c.major_names(d["학과명"])
    d = d[(d["과목수"] >= c.MIN_COURSES) & ~d["name"].str.match(c.NOT_MAJOR)]
    schools = d.groupby("name")["학교명"].nunique()
    schools = schools[schools >= c.MIN_SCHOOLS]
    merged = c.merged_names(pd.read_csv(c.DATA / "비슷한_학과.csv"), schools)
    assert {merged.get(x, x) for x in schools.index} == set(pd.read_csv(c.OUTPUT)["표준학과"])
