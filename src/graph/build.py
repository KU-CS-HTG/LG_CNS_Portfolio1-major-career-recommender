"""전공과 직무를 한 그래프로 합친다.

실행:  python -m src.graph.build
       python -m src.graph.build why 통계학과 법학과     # 1위 직무가 나온 이유를 과목과 공고 구절로 보기
출력:  data/그래프_예시.json      예시 공고로 만든 공개용 그래프
       private/그래프.json        고용24 공고로 만든 그래프 (받아 둔 공고가 있을 때만)
       .env 에 Neo4j를 설정했으면 같은 그래프를 Neo4j에도 넣는다 (src/graph/db.py)
과목과 공고의 역량을 아직 뽑지 않았으면 여기서 뽑는다.
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from src.extract import jobs as job_extract
from src.extract import majors as major_extract
from src.graph import db
from src.graph.score import WEAK, Graph
from src.llm import ROOT
from src.skills.dictionary import load

OUTPUT = {"예시": ROOT / "data" / "그래프_예시.json", "고용24": ROOT / "private" / "그래프.json"}
CREDIT = {"과목": "교육부 교육과정 자료(2026-09-28), 10개 이상 대학에 있는 학과의 공통 과목",
          "예시": "직접 쓴 가상의 공고", "고용24": "고용24 공채속보 https://www.work24.go.kr"}


def major_nodes() -> list[dict]:
    schools = major_extract.course_table().groupby("표준학과")["전체대학"].first()
    return [{"name": f"{m}과", "schools": int(schools[m]), "develops": skills} for m, skills in major_extract.extract().items()]


def build(majors: list[dict], jobs: list[dict], source: str) -> dict:
    return {"source": source, "credit": [CREDIT["과목"], CREDIT[source]], "majors": majors, "jobs": jobs}


def report(graph: Graph) -> None:
    entry = [j for j in graph.jobs if "신입" in j["career"]]
    days = sorted({j["seen"] for j in graph.jobs if j["seen"]})
    print(f"전공 {len(graph.majors)}개 (역량이 없는 학과 {len(graph.data['majors']) - len(graph.majors)}개), "
          f"직무 {len(graph.jobs)}개 (신입 {len(entry)}개, 회사 {len({j['company'] for j in graph.jobs})}곳)" + (f", 공고 {days[0]}~{days[-1]}" if days else ""))

    top = {m: graph.rank_jobs(m)[:1] for m in graph.majors}
    none = [m for m, j in top.items() if not j]
    weak = [m for m, j in top.items() if j and j[0]["score"] < WEAK]
    print(f"이어지는 신입 직무가 없는 전공 {len(none)}개: {', '.join(none) or '없음'}")
    print(f"맞는 신입 공고가 부족한 전공 (1위 {WEAK} 미만) {len(weak)}개: {', '.join(weak) or '없음'}")
    often = Counter(j[0]["job"]["id"] for j in top.values() if j).most_common(5)
    print("여러 전공의 1위에 나오는 직무: " + ", ".join(f"{title(next(j for j in graph.jobs if j['id'] == i))} {n}번" for i, n in often))

    print("\n전공 → 1위 신입 직무")
    for m, best in top.items():
        if best:
            b = best[0]
            print(f"  {b['score']:.2f} {m} → {title(b['job'])} | " + ", ".join(s if s == by else f"{s}←{by}" for s, by in b["matched"].items()))

    if graph.data["source"] == "고용24":
        firms = defaultdict(set)
        for j in graph.jobs:
            for s in (*j["requires"], *j["prefers"]):
                firms[s].add(j["company"])
        print("\n사전의 기준(2개 이상의 회사)에 못 미치는 역량")
        print("  1곳만 요구: " + (", ".join(s for s in load() if len(firms[s]) == 1) or "없음"))
        print("  요구하는 회사가 없음: " + (", ".join(s for s in load() if not firms[s]) or "없음"))


def why(names: list[str]) -> None:
    """만들어 둔 그래프에서 전공의 1위 신입 직무와 그 근거를 보여 준다."""
    path = next((p for p in (OUTPUT["고용24"], OUTPUT["예시"]) if p.exists()), None)
    if path is None:
        raise SystemExit("그래프가 없습니다. python -m src.graph.build 를 먼저 실행하세요.")
    graph = db.read(path)
    for name in names:
        best = graph.rank_jobs(name)[:1] if name in graph.majors else []
        if not best:
            print(f"\n■ {name}: 이어지는 신입 직무가 없습니다")
        for b in best:
            print(f"\n■ {name} → {b['job']['company']} {b['job']['role']} ({b['score']:.2f})")
            for skill, by in b["matched"].items():
                phrase = b["job"]["requires"].get(skill) or b["job"]["prefers"].get(skill)
                print(f"  {skill} | 공고: {phrase} | 과목: {', '.join(graph.majors[name][by][:5])}")


def title(job: dict) -> str:
    return f"{job['company']} {job['role'][:25]}"


def save(graph: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    majors = major_nodes()
    for source, postings in job_extract.sources().items():
        graph = build(majors, job_extract.extract(source, postings), source)
        save(graph, OUTPUT[source])
        print(f"\n━━ {source} 공고로 만든 그래프 → {OUTPUT[source].relative_to(ROOT)}")
        report(db.open_graph(graph))


if __name__ == "__main__":
    if sys.argv[1:2] == ["why"] and sys.argv[2:]:
        why(sys.argv[2:])
    elif not sys.argv[1:]:
        main()
    else:
        raise SystemExit(__doc__)
