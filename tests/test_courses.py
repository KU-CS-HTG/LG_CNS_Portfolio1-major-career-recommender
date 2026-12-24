import pandas as pd
import pytest

from src.collect.courses import DATA, OUTPUT, build, common, course_key, major_names


def test_major_names_are_unified():
    names = pd.Series(["경영학과", "경영학부(야)", "경영과", "AI스쿨 컴퓨터공학과", "사회복지학 전공"])
    assert list(major_names(names)) == ["경영학", "경영학", "경영학", "컴퓨터공학", "사회복지학"]


@pytest.mark.parametrize("name", ["회계원리", "회계원리 2", "회계원리II", "회계원리(1)", "회계원리 및 연습"])
def test_same_course_has_same_key(name):
    assert course_key(name) == "회계원리"


@pytest.mark.parametrize("total, opened, kept", [
    (10, 2, False),      # 20%이지만 2곳뿐이다
    (10, 3, True),
    (20, 3, False),      # 3곳이지만 15%이다
    (20, 4, True),
])
def test_common_course_needs_a_fifth_and_three_schools(total, opened, kept):
    rows = [(f"대학{s}", "모두 개설") for s in range(total)] + [(f"대학{s}", "일부 개설") for s in range(opened)]
    g = pd.DataFrame(rows, columns=["학교명", "과목"]).assign(key=lambda d: d["과목"])
    assert ("일부 개설" in set(common(g)["과목명"])) == kept


def test_build_keeps_only_majors_in_ten_schools():
    def rows(major, schools):
        return [(f"대학{s}", major, f"{major} 과목 {c}번째") for s in range(schools) for c in range(12)]
    raw = pd.DataFrame(rows("수산학과", 10) + rows("천문학과", 9), columns=["학교명", "학부·과(전공)명", "교육과정"])
    pairs = pd.DataFrame(columns=["이름", "상대", "결정"])
    assert set(build(raw, pairs)["표준학과"]) == {"수산학"}


def test_saved_table():
    t = pd.read_csv(OUTPUT)
    assert t["표준학과"].nunique() == 127
    assert (t["전체대학"] >= 10).all() and (t["대학수"] <= t["전체대학"]).all()
    assert (t["대학수"] >= 3).all() and (t["대학수"] >= 0.2 * t["전체대학"]).all()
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
    without_common = {"국제학"}                               # 20% 이상의 대학이 개설한 과목이 하나도 없다
    assert {merged.get(x, x) for x in schools.index} - without_common == set(pd.read_csv(c.OUTPUT)["표준학과"])
