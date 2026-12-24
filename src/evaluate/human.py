"""사람의 채점: 앱의 1위 직무가 무작위로 고른 직무보다 나은가

실행:  python -m src.evaluate.human make     # 채점표 만들기 → private/채점/채점표.xlsx
       python -m src.evaluate.human score    # 채점한 파일 모으기: private/채점/채점표_이름.xlsx
출력:  evaluation/사람_채점_결과.json        집계 숫자만. 공고 내용과 채점자 이름은 적지 않는다

전공 30개는 정해진 난수로 고르고, 한 번 만든 채점표는 덮어쓰지 않는다. 결과를 보고 전공을 다시 고르면 채점의 의미가 없다.
어느 것이 앱의 추천인지는 private/채점/정답.json 에만 있다. 채점자에게 주지 않는다.
"""
from __future__ import annotations

import json
import random
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

from src.extract.jobs import work24_jobs
from src.extract.majors import course_table
from src.graph.build import OUTPUT
from src.graph.score import WEAK, Graph
from src.llm import ROOT

FOLDER = ROOT / "private" / "채점"
RESULT = ROOT / "evaluation" / "사람_채점_결과.json"
MAJORS, SEED, MIN_GRADERS = 30, 20261224, 3
POINTS = {"맞다": 1.0, "애매하다": 0.5, "아니다": 0.0}
GUIDE = """전공과 직무가 어울리는지 판단해 주세요. 약 20분 걸립니다.

질문: 이 전공을 졸업한 사람에게 이 신입 직무를 추천해도 되는가?

· 맞다 — 전공에서 배운 것을 이 직무에서 쓴다. 추천해도 된다
· 애매하다 — 일부만 관련 있다. 또는 판단하기 어렵다
· 아니다 — 전공과 관련이 거의 없다

· 전공에서 배우는 과목과 직무가 하는 일을 보고 판단합니다. 회사가 좋은지는 보지 않습니다.
· 같은 전공이 두 번 나올 수 있습니다. 서로 비교하지 말고 하나씩 판단해 주세요.
· 다른 채점자와 상의하지 말아 주세요. 정답이 없으니 본인의 생각대로 고르면 됩니다.
· 노란색 칸에서 고른 뒤 저장하고, 파일 이름을 '채점표_이름.xlsx' 로 바꿔 보내 주세요."""


def pick(graph: Graph) -> list[dict]:
    """전공마다 1위 신입 직무 하나와, 나머지 신입 직무 가운데 무작위 하나. 순서를 섞는다."""
    rng = random.Random(SEED)
    entry = sorted((j for j in graph.jobs if "신입" in j["career"]), key=lambda j: j["id"])
    able = [m for m in sorted(graph.majors) if graph.rank_jobs(m)]
    rows = []
    for major in rng.sample(able, min(MAJORS, len(able))):
        top = graph.rank_jobs(major)[0]
        other = rng.choice([j for j in entry if j["id"] != top["job"]["id"]])
        rows += [{"전공": major, "직무": job["id"], "종류": kind, "부족": top["score"] < WEAK}
                 for kind, job in (("추천", top["job"]), ("무작위", other))]
    rng.shuffle(rows)
    return [{"번호": i, **r} for i, r in enumerate(rows, 1)]


def make() -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    path, key = FOLDER / "채점표.xlsx", FOLDER / "정답.json"
    if key.exists():
        raise SystemExit(f"채점표가 이미 있습니다: {path.relative_to(ROOT)}\n채점을 시작했다면 다시 만들지 마세요.")
    if not OUTPUT["고용24"].exists():
        raise SystemExit("고용24 그래프가 없습니다. python -m src.graph.build 를 먼저 실행하세요.")
    rows = pick(Graph.read(OUTPUT["고용24"]))
    jobs = {j["id"]: j for j in work24_jobs()}
    if lost := {r["직무"] for r in rows} - set(jobs):
        raise SystemExit(f"그래프에 있는 공고 {len(lost)}개가 private/work24 에 없습니다. 그래프를 다시 만드세요.")
    courses = {f"{m}과": g["과목명"].tolist()[:12] for m, g in course_table().groupby("표준학과")}

    book = Workbook()
    book.active.title = "안내"
    for i, line in enumerate(GUIDE.split("\n"), 1):
        book["안내"].cell(i, 1, line).font = Font(size=12, bold=i == 3)
    book["안내"].column_dimensions["A"].width = 100
    sheet = book.create_sheet("채점")
    sheet.append(["번호", "전공", "이 전공에서 배우는 과목", "회사", "직무", "하는 일과 자격", "판단"])
    for r in rows:
        j = jobs[r["직무"]]
        text = "\n".join(f"[{part}] " + " / ".join(j[part])[:limit] for part, limit in (("업무", 500), ("필수", 300), ("우대", 150)) if j[part])
        sheet.append([r["번호"], r["전공"], ", ".join(courses[r["전공"]]), j["회사"], j["직무"], text, None])
        for cell in (c for c in sheet[sheet.max_row] if isinstance(c.value, str)):
            cell.data_type = "s"                              # '=' 로 시작하는 공고 문장을 수식으로 읽지 않게
    for column, width in zip("ABCDEFG", (6, 18, 45, 18, 28, 80, 12)):
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    choice = DataValidation(type="list", formula1=f'"{",".join(POINTS)}"', showErrorMessage=True, error="맞다, 애매하다, 아니다 가운데 골라 주세요")
    sheet.add_data_validation(choice)
    choice.add(f"G2:G{len(rows) + 1}")
    for i in range(2, len(rows) + 2):
        sheet[f"G{i}"].fill = PatternFill("solid", fgColor="FFF6CC")
    sheet.freeze_panes = "C2"
    FOLDER.mkdir(parents=True, exist_ok=True)
    book.save(path)
    key.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"채점표 {len(rows)}줄 (전공 {len(rows) // 2}개) → {path.relative_to(ROOT)}\n이 파일만 채점자에게 보내세요. 정답.json 은 보내지 않습니다.")


def read_sheet(path: Path, key: list[dict]) -> dict[int, str]:
    from openpyxl import load_workbook
    rows = list(load_workbook(path, read_only=True)["채점"].iter_rows(min_row=2, values_only=True))
    expected = {r["번호"]: r["전공"] for r in key}
    if {r[0]: r[1] for r in rows if r[0] is not None} != expected:
        raise SystemExit(f"{path.name}: 지금의 채점표와 번호나 전공이 다릅니다.")
    answers = {r[0]: (str(r[6]).strip() if r[6] is not None else "") for r in rows if r[0] is not None}
    if bad := [n for n, a in answers.items() if a not in POINTS]:
        raise SystemExit(f"{path.name}: 비었거나 잘못 적은 줄이 {len(bad)}개 있습니다. 번호: {bad[:10]}")
    return answers


def kappa(sheets: list[dict[int, str]]) -> float | None:
    """Fleiss' kappa: 우연히 같은 답을 할 정도를 뺀 일치도. 1 이면 완전히 같고 0 이면 우연과 같다."""
    n, items = len(sheets), list(sheets[0])
    counts = [Counter(s[i] for s in sheets) for i in items]
    same = sum((sum(c * c for c in k.values()) - n) / (n * (n - 1)) for k in counts) / len(items)
    chance = sum((sum(k[a] for k in counts) / (n * len(items))) ** 2 for a in POINTS)
    return None if chance == 1 else (same - chance) / (1 - chance)


def summarize(key: list[dict], sheets: list[dict[int, str]]) -> dict:
    def group(rows: list[dict]) -> dict:
        count = Counter(s[r["번호"]] for r in rows for s in sheets)
        return {"직무 수": len(rows), **{a: round(count[a] / max(1, count.total()), 3) for a in POINTS}}

    mean = {r["번호"]: sum(POINTS[s[r["번호"]]] for s in sheets) / len(sheets) for r in key}
    score = {(r["전공"], r["종류"]): mean[r["번호"]] for r in key}
    gaps = [score[m, "추천"] - score[m, "무작위"] for m in sorted({r["전공"] for r in key})]
    rng = random.Random(SEED)                                 # 전공을 다시 뽑아 가며 차이가 얼마나 흔들리는지 본다 (부트스트랩)
    again = sorted(sum(rng.choices(gaps, k=len(gaps))) / len(gaps) for _ in range(5000))
    pairs = [sum(a[i] == b[i] for i in a) / len(a) for a, b in combinations(sheets, 2)]
    top, k = [r for r in key if r["종류"] == "추천"], kappa(sheets) if len(sheets) > 1 else None
    return {
        "채점자 수": len(sheets), "전공 수": len(gaps),
        "앱의 1위 직무": group(top), "무작위 직무": group([r for r in key if r["종류"] == "무작위"]),
        "1위 가운데 점수 0.4 이상": group([r for r in top if not r["부족"]]), "1위 가운데 공고 부족 표시": group([r for r in top if r["부족"]]),
        "평균 점수 차이 (추천 - 무작위)": round(sum(gaps) / len(gaps), 3), "차이의 95% 범위": [round(again[125], 3), round(again[4874], 3)],
        "두 채점자가 같은 답을 한 비율": round(sum(pairs) / len(pairs), 3) if pairs else None,
        "우연을 뺀 일치도 (Fleiss kappa)": round(k, 3) if k is not None else None,
    }


def score() -> None:
    key_path, files = FOLDER / "정답.json", sorted(FOLDER.glob("채점표_*.xlsx"))
    if not key_path.exists() or not files:
        raise SystemExit("private/채점 에 정답.json 과 채점표_이름.xlsx 가 있어야 합니다.")
    key = json.loads(key_path.read_text(encoding="utf-8"))
    result = summarize(key, [read_sheet(f, key) for f in files])
    for name, value in result.items():
        print(f"{name}: " + (", ".join(f"{k} {v:.0%}" if k in POINTS else f"{k} {v}" for k, v in value.items()) if isinstance(value, dict) else str(value)))
    low = result["차이의 95% 범위"][0]
    print("\n→ " + ("앱의 추천이 무작위보다 확실히 낫습니다." if low > 0 else "앱의 추천이 무작위보다 낫다고 확실히 말할 수 없습니다."))
    if len(files) < MIN_GRADERS:
        print(f"채점자가 {len(files)}명입니다. {MIN_GRADERS}명이 되기 전에는 결과를 저장하지 않습니다.")
        return
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {RESULT.relative_to(ROOT)}")


if __name__ == "__main__":
    commands = {("make",): make, ("score",): score}
    if tuple(sys.argv[1:]) not in commands:
        raise SystemExit(__doc__)
    commands[tuple(sys.argv[1:])]()
