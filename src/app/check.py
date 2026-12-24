"""점검용 학생 13명으로 앱이 답을 제대로 읽고 이어 주는지 확인한다.

실행:  python -m src.app.check            # 고용24 그래프 (없으면 예시)
       python -m src.app.check example

통과 조건: 기대한 전공이 3위 안에 하나라도 있고, 관심 역량을 빠뜨리지 않고, 싫다고 한 분야를 넣지 않는다.
기대한 전공은 AI가 정했다. 추천이 정말 맞는지는 사람의 채점으로 따로 확인한다.
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor

from src.app.recommend import load_graph
from src.app.service import answer
from src.llm import ROOT, client
from src.skills.dictionary import korean

STUDENTS = ROOT / "evaluation" / "점검용_학생.json"


def problems(case: dict, r: dict) -> list[str]:
    if case.get("되묻기"):
        return [] if r["ask_again"] and not r["missed"] else ["되묻지 않았거나, 모르겠다는 말을 관심사로 보았다"]
    out, majors, missed = [], [m["name"] for m in r["majors"]], [m["word"] for m in r["missed"]]
    if "전공" in case and not set(case["전공"]) & set(majors):
        out.append(f"전공 3위 안에 {', '.join(case['전공'])} 이(가) 없다")
    out += [f"{korean(s)} 역량을 빠뜨렸다" for s in case.get("역량", []) if korean(s) not in r["skills"]]
    out += [f"싫다고 한 {korean(s)} 이(가) 들어갔다" for s in case.get("없어야_할_역량", []) if korean(s) in r["skills"]]
    out += [f"'{w}' 을(를) 못 이었다고 알리지 않았다" for w in case.get("못_잇는_관심사", []) if not any(w in x for x in missed)]
    return out


def main(example: bool) -> None:
    graph, cases = load_graph(example), json.loads(STUDENTS.read_text(encoding="utf-8"))
    client()
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda c: answer(graph, *c["답"]), cases))
    passed = 0
    for case, r in zip(cases, results):
        wrong = problems(case, r)
        passed += not wrong
        print(f"\n{'✗' if wrong else '✓'} {case['id']}. {case['설명']}\n  답: {' / '.join(case['답'])}")
        print(f"  역량: {', '.join(r['skills']) or '없음'}" + (f" | 못 이은 말: {', '.join(m['word'] for m in r['missed'])}" if r["missed"] else ""))
        if wrong:
            print(f"  LLM이 옮겨 적은 말: {r['words']}")
        if r["ask_again"]:
            print("  한 번 더 물음")
        if r["majors"]:
            print("  전공: " + ", ".join(f"{m['name']} {m['score']:.2f}" for m in r["majors"]))
            print("  과목: " + ", ".join(c["name"] for c in r["courses"]))
            print("  직무: " + (", ".join(f"{j['company']} {j['role'][:20]} {j['score']:.2f}" for j in r["jobs"]) or "없음"))
        print("".join(f"  ← {w}\n" for w in wrong), end="")
    print(f"\n{len(cases)}명 중 {passed}명 통과 ({graph.data['source']} 공고)")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["example"]):
        raise SystemExit(__doc__)
    main(example=bool(sys.argv[1:]))
