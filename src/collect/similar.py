"""교육부 교육과정 자료(엑셀) → 이름은 다르지만 과목이 비슷한 학과

실행:  python -m src.collect.similar "교육과정_대학(20260928).xlsx"      (courses.py 보다 먼저)
출력:  data/비슷한_학과.csv
설명:  docs/비슷한_학과_계산.md (숫자 예로 한 단계씩)

비교할 쌍(PAIRS)은 이름의 뜻이 비슷해 보이는 것을 골라 적었다. 계산으로 찾은 목록이 아니다. 합칠지는 과목이 겹치는 정도로 정한다.
  자기들끼리 겹침 = 경찰학과 한 곳이 나머지 경찰학과들의 대표 과목을 얼마나 개설했는가 (모든 경찰학과의 평균)
  상대와 겹침     = 경찰학과 한 곳이 경찰행정학과들의 대표 과목을 얼마나 개설했는가 (모든 경찰학과의 평균)
"""
from __future__ import annotations

import sys

import pandas as pd

from src.collect.courses import DATA, clean, read

OUTPUT = DATA / "비슷한_학과.csv"
CORE = 30              # 대표 과목 = 많은 학과가 개설한 순서로 30과목
MIN_OVERLAP = 0.2      # 상대와 이보다 덜 겹치면 판단할 근거가 없는 것으로 보고 따로 둔다
SAME = 0.9             # 상대와 겹침이 자기들끼리 겹침의 0.9배 이상이면 합친다
PAIRS = {              # LLM이 비슷하다고 생각한 학과들 딕셔너리로 모아놓은 것
    "AI융합학": "인공지능학", "건설시스템공학": "토목공학", "건설환경공학": "토목공학", "경찰학": "경찰행정학",
    "국제경영학": "경영학", "글로벌경영학": "경영학", "국제통상학": "무역학", "사회복지상담학": "사회복지학",
    "산업경영공학": "산업공학", "생활체육학": "체육학", "스포츠과학": "체육학", "스포츠지도학": "체육학",
    "시각영상디자인학": "시각디자인학", "식품생명공학": "식품공학", "영어학": "영어영문학",
    "의예": "의학", "한의예": "한의학", "호텔관광경영학": "관광경영학", "회계세무학": "회계학",
}
PRE_MED = {"의예", "한의예"}      # 과목은 다르지만 예과를 마치면 본과로 올라가는 한 과정이라 예외로 합친다


def core(courses: pd.DataFrame) -> pd.Series:
    """대표 과목과 비중. 많은 학과가 개설한 과목일수록 비중이 크고, 모두 더하면 1이다."""
    count = courses.groupby("key")["dep"].nunique().sort_values(ascending=False, kind="stable").head(CORE)
    return count / count.sum()


def overlap(department: pd.DataFrame, target: pd.Series) -> float:
    """학과 한 곳이 개설한 대표 과목의 비중을 더한 값. 모두 개설했으면 1."""
    return target[target.index.isin(department["key"])].sum()


def compare(a: pd.DataFrame, b: pd.DataFrame) -> tuple[float, float]:
    """(자기들끼리 겹침, 상대와 겹침)"""
    departments = [d for _, d in a.groupby("dep")]
    own = [overlap(d, core(a[a["dep"] != d["dep"].iloc[0]])) for d in departments]      # 자신을 뺀 나머지와 비교한다
    target = core(b)
    other = [overlap(d, target) for d in departments]
    return sum(own) / len(own), sum(other) / len(other)


def decide(name: str, own: float, other: float) -> tuple[str, str]:
    """(결정, 이유)"""
    if name in PRE_MED:
        return "합침", "예과와 본과로 이어지는 한 과정"
    if other < MIN_OVERLAP:
        return "따로", "겹침이 너무 낮아 판단할 근거가 없음"
    if other >= SAME * own:
        return "합침", "자기들끼리만큼 상대와도 겹침"
    return "따로", "자기들끼리보다 덜 겹침"


def build(raw: pd.DataFrame, pairs: dict[str, str] = PAIRS) -> pd.DataFrame:
    courses = clean(raw)
    courses = courses.assign(dep=courses["학교명"] + "|" + courses["학과"])[["name", "dep", "key"]].drop_duplicates()
    rows = []
    for a, b in pairs.items():
        own, other = compare(courses[courses["name"] == a], courses[courses["name"] == b])
        rows.append((a, b, *decide(a, own, other), round(own, 2), round(other, 2)))
    return pd.DataFrame(rows, columns=["이름", "상대", "결정", "이유", "자기들끼리 겹침", "상대와 겹침"])


def main(path: str) -> None:
    out = build(read(path))
    out.to_csv(OUTPUT, index=False, encoding="utf-8-sig")
    print(f"비교한 {len(out)}쌍 중 합친 것 {(out['결정'] == '합침').sum()}쌍 → {OUTPUT.name}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
