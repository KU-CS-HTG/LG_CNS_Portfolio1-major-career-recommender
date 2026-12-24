"""교육부 교육과정 자료(엑셀) → 학과별 공통 과목

실행:  python -m src.collect.courses "교육과정_대학(20260928).xlsx"
자료:  공공데이터포털 https://www.data.go.kr/data/15152060/fileData.do  (약 64MB, 저장소에 올리지 않는다)
출력:  data/학과별_공통과목.csv

한두 대학의 특징이 아니라 그 전공이면 대체로 배우는 것을 뽑는다.
  1. 학과 이름의 표기를 맞추고, 10곳 이상의 대학에 있는 학과만 남긴다. 이것을 표준학과라고 부른다.
  2. 과목이 거의 같은 학과는 합친다. 합칠지는 과목이 겹치는 정도를 재서 정했다 (data/비슷한_학과.csv).
  3. 그 학과가 있는 대학의 20% 이상이 여는 과목을 고른다.
통계학과는 대학마다 과목 이름이 크게 달라, 키워드와 대응표로 따로 묶은 data/통계학_과목.csv 를 쓴다.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[2] / "data"
OUTPUT = DATA / "학과별_공통과목.csv"
MIN_SCHOOLS = 10                          # 이 수 이상의 대학에 있는 학과만 쓴다
MIN_COURSES = 10                          # 과목이 이보다 적은 학과는 자료가 덜 입력된 것으로 본다
MIN_RATIO, MIN_KEEP, MAX_KEEP = 0.2, 20, 60

NOT_MAJOR = r"^(기타모집단위|자유전공|자율전공|교양|교직)"
NOT_COURSE = (r"인턴|현장실습|연구학점|세미나|캡스톤|capstone|졸업|채플|멘토링|진로(?:설계|탐색|상담과?취업)|"
              r"전공(?:진로|탐색)|취업|학업설계|미래설계|지도교수")
FACULTY = r"^.*(?:(?:학부|스쿨|대학)\s+(?=\S.*(?:전공|과)$)|학부(?=\S+전공$))"      # "○○학부 △△전공" 의 앞부분


def read(path: str) -> pd.DataFrame:
    import openpyxl
    rows = openpyxl.load_workbook(path, read_only=True).active.iter_rows(values_only=True)
    header = next(r for r in rows if "학교명" in r)          # 위쪽 안내문을 건너뛴다
    return pd.DataFrame(rows, columns=[str(c).strip() for c in header])


def major_names(names: pd.Series) -> pd.Series:
    """'AI스쿨 컴퓨터공학과(야)' → '컴퓨터공학'. '경영' 과 '경영학' 이 모두 있으면 '경영학' 으로 맞춘다."""
    s = names.str.replace(r"\(.*?\)|\[.*?\]", "", regex=True).str.strip().str.replace(FACULTY, "", regex=True)
    s = s.str.replace(r"[\s·ㆍ・‧.,]", "", regex=True)
    s = s.map(lambda x: re.sub(r"(전공|과|부)$", "", x) or x)
    known = set(s)
    return s.map(lambda x: x + "학" if x + "학" in known else x)


def course_name(name: str) -> str:
    """'데이터마이닝(STA4103)' → '데이터마이닝'"""
    name = re.sub(r"\s*\([A-Z]{2,5}\d{3,5}\)\s*$", "", str(name).strip()).removeprefix("비대면-")
    return name.replace("Ⅱ", "II").replace("Ⅰ", "I")


def course_key(name: str) -> str:
    """같은 과목인지 비교할 이름. '회계원리 2', '회계원리(실습)', '회계원리 및 연습' 은 모두 '회계원리'."""
    k = re.sub(r"\([^()]*(\([^()]*\))?[^()]*\)", "", name)
    k = re.sub(r"\s+", "", k).replace("Ⅲ", "III").replace("Ⅱ", "II").replace("Ⅰ", "I")
    k = re.sub(r"및(실습|실험|연습)\d?$", "", k)
    k = re.sub(r"(실습)?(III|II|I|[1-9])$", "", k)
    k = re.sub(r"및(실습|실험|연습)$", "", k) or name
    return re.sub(r"(?<=..)(개론|입문|원론|총론)$", "", k)


def merged_names(pairs: pd.DataFrame, schools: pd.Series) -> dict[str, str]:
    """합치기로 한 학과 → 묶음에서 가장 많은 대학에 있는 이름."""
    groups: dict[str, list[str]] = {}
    for a, b in pairs.loc[pairs["결정"] == "합침", ["이름", "상대"]].values:
        groups.setdefault(b, [b]).append(a)
    return {x: max(g, key=lambda y: schools.get(y, 0)) for g in groups.values() for x in g}


def common(g: pd.DataFrame) -> pd.DataFrame:
    """한 학과의 공통 과목. 20% 이상이 여는 과목이 모자라면 많이 여는 순으로 20개까지 채운다."""
    total = g["학교명"].nunique()
    t = g.groupby("key").agg(대학수=("학교명", "nunique"), 과목명=("과목", lambda s: s.mode().iloc[0])).reset_index()
    t = t[t["대학수"] >= 2].sort_values(["대학수", "key"], ascending=[False, True])
    n = int((t["대학수"] >= MIN_RATIO * total).sum())
    if n < MIN_KEEP:
        n = min(MIN_KEEP, len(t))
        if len(t) > n:                                        # 대학 수가 같은 과목이 경계에서 갈리면 모두 뺀다.
            n = int((t["대학수"] > t["대학수"].iloc[n]).sum())      # 일부만 넣으면 가나다순으로 뽑힌다
    return t.head(min(n, MAX_KEEP)).assign(전체대학=total)


def build(raw: pd.DataFrame, pairs: pd.DataFrame, statistics: pd.DataFrame) -> pd.DataFrame:
    raw = raw.rename(columns={"학부·과(전공)명": "학과", "교육과정": "과목"})[["학교명", "학과", "과목"]].dropna(subset=["과목"])
    raw = raw[raw.groupby(["학교명", "학과"])["과목"].transform("nunique") >= MIN_COURSES]
    raw = raw.assign(name=major_names(raw["학과"]), 과목=raw["과목"].map(course_name))
    raw = raw[~raw["name"].str.match(NOT_MAJOR) & ~raw["과목"].str.lower().str.contains(NOT_COURSE)]
    raw = raw.assign(key=raw["과목"].map({c: course_key(c) for c in raw["과목"].unique()}))

    schools = raw.groupby("name")["학교명"].nunique()
    schools = schools[schools >= MIN_SCHOOLS]
    raw = raw[raw["name"].isin(schools.index)]
    raw = raw.assign(표준학과=raw["name"].replace(merged_names(pairs, schools)))
    out = [common(g).assign(표준학과=major) for major, g in raw.groupby("표준학과") if major != "통계학"]
    return pd.concat([*out, statistics.assign(표준학과="통계학")])[["표준학과", "과목명", "대학수", "전체대학"]]


def main(path: str) -> None:
    out = build(read(path), pd.read_csv(DATA / "비슷한_학과.csv"), pd.read_csv(DATA / "통계학_과목.csv"))
    out.to_csv(OUTPUT, index=False, encoding="utf-8-sig")
    per = out.groupby("표준학과").size()
    print(f"표준학과 {len(per)}개, 학과당 과목 {per.min()}~{per.max()}개 (중앙값 {int(per.median())}개) → {OUTPUT.name}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
