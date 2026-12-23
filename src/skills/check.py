"""사전 점검: 역량마다 가르치는 전공이 있는가, 예시 공고에서 역량이 잡히는가

실행:  python -m src.skills.check
고용24 공고로 하는 점검(2개 이상의 회사가 요구하는가)은 공고에서 역량을 뽑은 뒤에 한다.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pandas as pd

from src.skills.dictionary import from_courses, from_posting, load

DATA = Path(__file__).resolve().parents[2] / "data"


def taught() -> dict[str, list[str]]:
    """역량 → 과목명만으로 가르친다고 볼 수 있는 전공."""
    majors = defaultdict(list)
    for major, g in pd.read_csv(DATA / "학과별_공통과목.csv").groupby("표준학과"):
        for skill in from_courses(g["과목명"].tolist()):
            majors[skill].append(major)
    return majors


def example_jobs() -> list[dict]:
    return json.loads((DATA / "예시공고.json").read_text(encoding="utf-8"))


def line_skills(job: dict) -> list[str]:
    """공고의 문장에서 사전만으로 찾은 역량. LLM으로 뽑기 전에 연결될 수 있는지 보는 용도."""
    lines = [job["직무"], *job["업무"], *job["필수"], *job["우대"]]
    return list(dict.fromkeys(s for line in lines for s in from_posting(line)))


def unreachable(majors: dict[str, list[str]]) -> list[str]:
    """가르치는 전공이 없고 상위 역량으로도 이어지지 않는 역량."""
    return [s.name for s in load().values() if s.name not in majors and s.parent not in majors]


def main() -> None:
    majors, jobs = taught(), example_jobs()
    linked = {m for ms in majors.values() for m in ms}
    print(f"역량 {len(load())}개: 과목명만으로 전공과 이어지는 것 {len(majors)}개, 상위 역량으로만 이어지는 것 {len(load()) - len(majors)}개")
    print(f"이을 수 없는 역량: {', '.join(unreachable(majors)) or '없음'}")
    print(f"과목명만으로 역량이 있는 전공 {len(linked)}개")
    counts = [len(line_skills(j)) for j in jobs]
    asked = {s for j in jobs for s in line_skills(j)}
    print(f"예시 공고 {len(jobs)}개, 공고당 역량 {min(counts)}~{max(counts)}개, 나온 역량 {len(asked)}종")


if __name__ == "__main__":
    main()
