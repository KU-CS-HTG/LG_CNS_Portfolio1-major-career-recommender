"""명령줄에서 추천 받기

실행:  python -m src.app.cli            # 내가 만든 고용24 그래프가 있으면 그것으로, 없으면 예시 공고로
       python -m src.app.cli example    # 예시 공고로
"""
from __future__ import annotations

import sys

from src.app.explain import explain
from src.app.recommend import load_graph
from src.app.service import answer
from src.app.student import HINTS, LEANS, QUESTIONS


def show(r: dict) -> str:
    out = [f"! {c}" for c in r["cautions"]]
    if not r["majors"]:
        return "\n".join([*out, "추천할 수 있는 전공을 찾지 못했습니다."])
    out.append("\n관심 역량: " + ", ".join(r["skills"]))
    out.append("\n■ 전공")
    for i, m in enumerate(r["majors"], 1):
        out.append(f"  {i}. {m['name']} ({m['score']:.2f})")
        out += [f"       {x['skill']} ← {', '.join(x['courses'])}" + (f" 외 {x['count'] - 3}과목" if x["count"] > 3 else "") for x in m["matched"]]
    out.append(f"\n■ {r['majors'][0]['name']}에서 들을 과목")
    out += [f"  - {c['name']} ({', '.join(c['skills'])})" for c in r["courses"]]
    for i, j in enumerate(r["jobs"]):
        out.append(("\n■ 직무\n" if i == 0 else "\n  다음 후보\n" if i == 1 else "") + f"  {j['company']} | {j['role']} | {j['career']} ({j['score']:.2f})")
        if i == 0:
            for g in j["learn"]:
                out.append(f"    공고: {g['posting']}")
                out += [f"      ✓ {x['skill']}" + (f" (전공에서는 {x['from']}까지)" if x["from"] else "") + f" ← {', '.join(x['courses'])}" for x in g["skills"]]
            out += [f"    ○ 따로 준비: {x['skill']} | 공고: {x['posting']}" for x in j["prepare"]]
            out += [f"    · 공고가 찾는 전공: {x}" for x in j["wants"]]
        if j["url"]:
            out.append(f"    {j['url']} ({j['seen']}에 받은 공고)")
    return "\n".join([*out, "\n자료: " + " / ".join(r["credit"])])


def main(example: bool) -> None:
    graph = load_graph(example)
    print("공고: " + ("직접 쓴 가상의 예시입니다. 실제 회사나 공고가 아닙니다." if graph.data["source"] == "예시" else "고용24") + "\n")
    interest = input(f"1. {QUESTIONS[0]}\n   ({HINTS[0]})\n> ")
    activity = input(f"\n2. {QUESTIONS[1]}\n   ({HINTS[1]})\n> ")
    lean = input(f"\n3. {QUESTIONS[2]}\n" + "\n".join(f"   {n}. {text}" for n, (text, _) in LEANS.items()) + "\n> ")
    result = answer(graph, interest, activity, lean)
    if result["ask_again"]:
        print("\n" + "\n".join(result["cautions"]))
        result = answer(graph, interest, activity, lean, again=input(f"{result['ask_again']}\n> "))
    print("\n" + show(result))
    if result["majors"]:
        print("\n■ 설명\n" + explain(result))


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["example"]):
        raise SystemExit(__doc__)
    main(example=bool(sys.argv[1:]))
