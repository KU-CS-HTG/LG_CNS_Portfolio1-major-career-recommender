"""학과별 공통 과목 → 전공이 기르는 역량

실행:  python -m src.extract.majors sample   # 5개 학과만 해 보고 눈으로 확인
       python -m src.extract.majors          # 전체
       python -m src.extract.majors score    # 정답표(16개 학과)와 비교
출력:  data/답_과목.json   LLM의 답 그대로. 규칙을 고칠 때는 이 답을 다시 쓰므로 LLM을 부르지 않는다

LLM은 과목을 보고 역량을 고르기만 한다. 없는 과목과 인정할 수 없는 근거를 버리고, 빠뜨린 역량을 더하는 일은 코드가 한다.
"""
from __future__ import annotations

import json
import re
import sys

import pandas as pd
from pydantic import BaseModel, Field

from src.llm import ROOT, ask_all
from src.skills.dictionary import accepted, find_same, from_courses, load

COURSES = ROOT / "data" / "학과별_공통과목.csv"
ANSWERS = ROOT / "data" / "답_과목.json"
KEY = ROOT / "evaluation" / "과목역량_정답표.json"
CHUNK = 12            # 한 번에 보여 줄 과목 수. 수십 과목을 한꺼번에 주면 역량을 빠뜨린다
SAMPLE = ["컴퓨터공학", "통계학", "경영학", "간호학", "국어국문학"]


class Found(BaseModel):
    skill: str = Field(description="역량 목록에 있는 이름 그대로")
    courses: list[str] = Field(description="근거가 된 과목명. 입력에 있는 그대로")


class Answer(BaseModel):
    skills: list[Found] = Field(description="이 과목들이 기르는 역량. 없으면 빈 목록")


def system_prompt() -> str:
    return f"""대학 학과의 과목명을 보고, 그 과목들이 기르는 역량을 고른다.

[규칙]
1. 역량은 아래 목록에 있는 이름만 쓴다.
2. 과목명이 그 역량을 직접 가리킬 때만 고른다. 분위기나 글자가 비슷한 것은 근거가 아니다.
3. 역량마다 근거가 된 과목을 빠짐없이 적는다. 과목명은 입력에 있는 그대로 쓴다.
4. 과목 하나가 여러 역량의 근거가 될 수 있다.
5. 맞는 역량이 없으면 빈 목록을 낸다. 어문·예술·교육 계열에서는 흔한 일이다. 개수를 채우려고 억지로 고르지 않는다.

[맞는 예]
"데이터베이스" → Database / "회귀분석", "수리통계학" → Statistics / "기계학습" → Machine Learning

[틀린 예]
"간호관리학" → Management : 간호 업무를 배우는 과목이지 경영 과목이 아니다
"감염관리" → Security : Security 는 정보보안이다
"한국문화의이해" → Marketing : 직접 가리키지 않는다

[역량 목록]
{", ".join(load())}"""


def chunks(courses: list[str]) -> list[list[str]]:
    return [courses[i:i + CHUNK] for i in range(0, len(courses), CHUNK)]


def real_course(name: str, courses: list[str]) -> str | None:
    """LLM이 적은 과목명 → 실제 과목명. 조금 줄여 쓴 것은 봐주되, 어느 과목인지 분명할 때만."""
    key = re.sub(r"\s", "", name)
    same = [c for c in courses if re.sub(r"\s", "", c) == key]
    near = [c for c in courses if len(key) >= 2 and key in re.sub(r"\s", "", c)]
    return same[0] if same else near[0] if len(near) == 1 else None


def clean(answers: list[dict], courses: list[str]) -> dict[str, list[str]]:
    """LLM의 답 → {역량: 근거 과목}. 사전에 없는 역량, 목록에 없는 과목, 인정할 수 없는 근거를 버린다."""
    out: dict[str, list[str]] = {}
    for item in (x for a in answers for x in a["skills"]):
        if skill := find_same(item["skill"]):
            via = [c for name in item["courses"] if (c := real_course(name, courses))]
            out.setdefault(skill, []).extend(accepted(skill, via))
    return {s: list(dict.fromkeys(via)) for s, via in out.items() if via}


def develops(answers: list[dict], courses: list[str]) -> dict[str, list[str]]:
    """전공이 기르는 역량. LLM이 고른 것에 과목명에 분명히 적힌 것을 더한다."""
    found = clean(answers, courses)
    for skill, via in from_courses(courses).items():
        found[skill] = list(dict.fromkeys(found.get(skill, []) + via))
    return found


def answers_for(majors: dict[str, list[str]]) -> dict[str, list[dict]]:
    questions = {f"{m}|{i}": f"학과: {m}과\n\n과목 {len(part)}개:\n" + "\n".join(f"- {c}" for c in part)
                 for m, courses in majors.items() for i, part in enumerate(chunks(courses))}
    got = ask_all(questions, system_prompt(), Answer, ANSWERS)
    return {m: [got[k] for i in range(len(chunks(c))) if (k := f"{m}|{i}") in got] for m, c in majors.items()}


def course_table() -> pd.DataFrame:
    return pd.read_csv(COURSES)


def extract(only: list[str] | None = None) -> dict[str, dict[str, list[str]]]:
    """{학과: {역량: 근거 과목}}. 역량이 하나도 없는 학과는 빈 dict."""
    majors = {m: g["과목명"].tolist() for m, g in course_table().groupby("표준학과") if not only or m in only}
    return {m: develops(a, majors[m]) for m, a in answers_for(majors).items()}


def score() -> None:
    """정답표는 AI가 만들었다. 필수는 꼭 찾아야 하는 역량, 허용은 답해도 틀리지 않은 역량이다."""
    key = json.loads(KEY.read_text(encoding="utf-8"))
    answers = answers_for({m: k["과목"] for m, k in key.items()})
    graded = {s for k in key.values() for part in ("필수", "허용") for s in k[part]}
    for title, method in (("LLM의 답만", clean), ("코드로 거르고 더한 뒤", develops)):
        must, missed, given, wrong, outside = 0, [], 0, [], []
        for m, k in key.items():
            found = method(answers[m], k["과목"])
            ok = {(s, c) for part in ("필수", "허용") for s, via in k[part].items() for c in via}
            right = {s for s, via in found.items() if any((s, c) in ok for c in via)}
            must += len(k["필수"])
            missed += [f"{m} {s}" for s in k["필수"] if s not in right]
            given += len(found)
            for s, via in found.items():
                if s not in right:
                    (wrong if s in graded else outside).append(f"{m} {s}({', '.join(via[:3])})")
        print(f"\n■ {title}: 필수 역량 {must}개 중 {must - len(missed)}개 찾음 ({1 - len(missed) / must:.0%}), 답한 {given}개 중 틀림 {len(wrong)}개")
        print("  놓침:", " / ".join(missed) or "없음")
        print("  틀림:", " / ".join(wrong) or "없음")
        print("  정답표가 다루지 않는 역량 (눈으로 확인):", " / ".join(outside) or "없음")


def main(only: list[str] | None = None) -> None:
    found = extract(only)
    for m, skills in found.items():
        print(f"{m}과: " + (", ".join(f"{s}({len(via)})" for s, via in sorted(skills.items(), key=lambda x: -len(x[1]))) or "역량 없음"))
    print(f"\n학과 {len(found)}개 중 역량이 있는 학과 {sum(bool(s) for s in found.values())}개")


if __name__ == "__main__":
    commands = {(): main, ("sample",): lambda: main(SAMPLE), ("score",): score}
    if tuple(sys.argv[1:]) not in commands:
        raise SystemExit(__doc__)
    commands[tuple(sys.argv[1:])]()
