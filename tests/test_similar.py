import pandas as pd
import pytest

from src.collect.similar import OUTPUT, PAIRS, build, compare, decide


def courses(**departments):
    return pd.DataFrame([(dep, key) for dep, keys in departments.items() for key in keys], columns=["dep", "key"])


def test_a_department_is_not_compared_with_itself():
    a = courses(가="ㄱㄴ", 나="ㄱㄷ")
    own, other = compare(a, courses(다="ㄱㄴ"))
    assert own == pytest.approx(0.5)          # 나머지 한 곳의 두 과목 중 'ㄱ'만 같다
    assert other == pytest.approx(0.75)       # 가: 두 과목 모두(1), 나: 한 과목(0.5)


def test_courses_in_more_departments_weigh_more():
    b = courses(다="ㄱㄴ", 라="ㄱㄷ")            # ㄱ은 2곳, ㄴ과 ㄷ은 1곳 → 비중 0.5, 0.25, 0.25
    assert compare(courses(가="ㄱ", 나="ㄴ"), b)[1] == pytest.approx((0.5 + 0.25) / 2)


@pytest.mark.parametrize("name, own, other, decision", [
    ("경찰학", 0.51, 0.55, "합침"), ("국제통상학", 0.27, 0.24, "따로"), ("영어학", 0.09, 0.09, "따로"), ("의예", 0.17, 0.01, "합침")])
def test_decision(name, own, other, decision):
    assert decide(name, own, other)[0] == decision


def test_build():
    raw = pd.DataFrame([(f"대학{s}", major, f"{c}번째 과목") for major in ("수산학과", "어업학과") for s in range(10) for c in "가나다라마바사아자차"],
                       columns=["학교명", "학부·과(전공)명", "교육과정"])
    row = build(raw, {"수산학": "어업학"}).iloc[0]
    assert (row["결정"], row["자기들끼리 겹침"], row["상대와 겹침"]) == ("합침", 1, 1)


def test_saved_file_matches_the_pairs_and_the_rule():
    saved = pd.read_csv(OUTPUT)
    assert dict(saved[["이름", "상대"]].values) == PAIRS
    for r in saved.itertuples(index=False):
        assert decide(r[0], r[4], r[5]) == (r[2], r[3])
