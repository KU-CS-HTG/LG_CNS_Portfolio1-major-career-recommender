import pandas as pd
import pytest

from src.collect.courses import DATA, OUTPUT, build, common, course_key, major_names


def test_major_names_are_unified():
    names = pd.Series(["경영학과", "경영학부(야)", "경영과", "AI스쿨 컴퓨터공학과", "사회복지학 전공"])
    assert list(major_names(names)) == ["경영학", "경영학", "경영학", "컴퓨터공학", "사회복지학"]


@pytest.mark.parametrize("name", ["회계원리", "회계원리 2", "회계원리II", "회계원리(1)", "회계원리 및 연습"])
def test_same_course_has_same_key(name):
    assert course_key(name) == "회계원리"


def table(total, courses):
    """courses = {과목: 개설한 대학 수}"""
    rows = [(f"대학{s}", c) for c, n in courses.items() for s in range(n)] + [(f"대학{s}", "모두 개설") for s in range(total)]
    return pd.DataFrame(rows, columns=["학교명", "과목"]).assign(key=lambda d: d["과목"])


def test_every_course_over_a_fifth_is_kept():
    got = common(table(20, {f"과목{c:02d}": 4 for c in range(80)} | {"드문 과목": 3}))["과목명"]
    assert len(got) == 81 and "드문 과목" not in set(got)               # 과목이 많아도 자르지 않는다


def test_two_schools_are_never_enough():
    got = common(table(10, {"두 곳": 2, "세 곳": 3}))["과목명"]            # 두 곳은 20%이지만, 20개를 채울 때도 넣지 않는다
    assert list(got) == ["모두 개설", "세 곳"]


def test_filling_stops_at_twenty_in_name_order():
    got = common(table(30, {f"과목{c:02d}": 5 for c in range(15)} | {f"같은{c}": 3 for c in range(9)}))["과목명"].tolist()
    assert len(got) == 20 and got[-4:] == ["같은0", "같은1", "같은2", "같은3"]


def test_build_keeps_only_majors_in_ten_schools():
    def rows(major, schools):
        return [(f"대학{s}", major, f"{major} 과목 {c}번째") for s in range(schools) for c in range(12)]
    raw = pd.DataFrame(rows("수산학과", 10) + rows("천문학과", 9), columns=["학교명", "학부·과(전공)명", "교육과정"])
    pairs = pd.DataFrame(columns=["이름", "상대", "결정"])
    assert set(build(raw, pairs)["표준학과"]) == {"수산학"}


def test_saved_table():
    t = pd.read_csv(OUTPUT)
    assert t["표준학과"].nunique() == 128
    assert (t["전체대학"] >= 10).all() and (t["대학수"] <= t["전체대학"]).all()
    assert (t["대학수"] >= 3).all()
    filled = t[t["대학수"] < 0.2 * t["전체대학"]]["표준학과"].unique()
    assert (t[t["표준학과"].isin(filled)].groupby("표준학과").size() <= 20).all()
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
