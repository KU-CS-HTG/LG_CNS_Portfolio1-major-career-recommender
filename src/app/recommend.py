"""관심 역량 → 전공, 과목 3개, 신입 직무. LLM을 쓰지 않으므로 같은 입력이면 항상 같은 결과가 나온다."""
from __future__ import annotations

import re

from src.app.student import LEANS
from src.graph import db
from src.graph.build import OUTPUT
from src.graph.score import ENOUGH, WEAK, Graph
from src.skills.dictionary import korean, load

LEAN_SHARE = 0.15     # 관심사 점수를 1 로 볼 때 3번 질문의 몫. 비슷한 전공 사이의 순서만 바꿀 만큼 작다
SHOWN = 3
MAJOR = re.compile("전공|공학|학과|계열")   # 공고가 전공을 적은 구절. "A, B, C 중 하나" 가 많아 "따로 준비할 것" 이 아니다


def load_graph(example: bool = False) -> Graph:
    """내 컴퓨터에서 만든 고용24 그래프가 있으면 그것을, 없으면 저장소에 있는 예시 그래프를 쓴다.

    .env 에 Neo4j를 설정했으면 그래프를 Neo4j에 넣고 거기서 계산한다.
    """
    path = OUTPUT["고용24"]
    return db.read(OUTPUT["예시"] if example or not path.exists() else path)


def fits_lean(graph: Graph, major: str, leans: list[int]) -> bool:
    """끌리는 일과 관련된 과목이 3개 이상인가."""
    wanted = set().union(*(LEANS[n][1] for n in leans))
    return len({c for s, via in graph.majors[major].items() if s in wanted for c in via}) >= ENOUGH


def rank_majors(graph: Graph, skills: list[str], leans: list[int]) -> list[dict]:
    """관심사로 이은 전공들 가운데, 끌리는 일과 관련된 과목이 3개 이상인 전공을 조금 앞으로."""
    ranked = graph.rank_majors(skills)
    if not leans:
        return ranked
    for m in ranked:
        m["score"] = (m["score"] + LEAN_SHARE * fits_lean(graph, m["name"], leans)) / (1 + LEAN_SHARE)
    return sorted(ranked, key=lambda m: -round(m["score"], 6))          # 점수가 같으면 원래 순서를 지킨다


def pick_courses(develops: dict[str, list[str]], first: set[str], then: set[str]) -> list[dict]:
    """first(직무와 이어진 역량)를 여러 개 기르는 과목부터. 같으면 then(학생의 관심)을 기르는 과목부터.

    그렇게 고른 과목에 빠진 관심 역량이 있으면 마지막 하나를 그 역량의 과목으로 바꾼다.
    인공지능에 관심 있는 학생에게 프로그래밍 과목만 3개 보여 주지 않기 위해서다.
    """
    skills: dict[str, list[str]] = {}
    for skill, courses in develops.items():
        for c in courses:
            skills.setdefault(c, []).append(skill)
    order = sorted(skills, key=lambda c: (-len(first & set(skills[c])), -len(then & set(skills[c]))))
    picked = order[:SHOWN]
    for s in develops:
        if s in then and len(picked) == SHOWN and not any(s in skills[c] for c in picked):
            picked[-1] = next(c for c in order if s in skills[c])
            break
    return [{"name": c, "skills": [korean(s) for s in skills[c]]} for c in picked]


def group_by_posting(matched: dict[str, str], evidence: dict[str, str], develops: dict[str, list[str]]) -> list[dict]:
    """공고의 한 구절이 "Python, JAVA, C++ …" 처럼 여러 역량의 근거일 때 구절을 한 번만 보여 준다. 전공에서 그대로 배우는 것부터."""
    groups: dict[str, list[dict]] = {}
    for s, by in sorted(matched.items(), key=lambda x: x[0] != x[1]):
        groups.setdefault(evidence[s], []).append({"skill": korean(s), "from": korean(by) if s != by else "", "courses": develops[by][:3]})
    return [{"posting": p, "skills": skills} for p, skills in groups.items()]


def job_card(found: dict, develops: dict[str, list[str]]) -> dict:
    job = found["job"]
    evidence = {**job["prefers"], **job["requires"]}
    lacking = found["to_prepare"]
    return {"company": job["company"], "role": job["role"], "career": job["career"], "url": job["url"],
            "seen": re.sub(r"^(\d{4})(\d\d)(\d\d)$", r"\1-\2-\3", job["seen"]),
            "score": round(found["score"], 2), "weak": found["score"] < WEAK,
            "learn": group_by_posting(found["matched"], evidence, develops),
            "prepare": [{"skill": korean(s), "posting": evidence[s]} for s in lacking if not MAJOR.search(evidence[s])],
            "wants": list(dict.fromkeys(evidence[s] for s in lacking if MAJOR.search(evidence[s])))}


def recommend(graph: Graph, skills: list[str], leans: list[int] = (), missed: list[str] = ()) -> dict:
    """화면에 필요한 것을 모두 담은 결과. 이을 관심사가 없으면 majors 가 비어 있다."""
    result = {"source": graph.data["source"], "credit": graph.data["credit"],
              "skills": [korean(s) for s in skills if graph.weight(s)],
              "missed": [{"word": w, "majors": [m for m in graph.majors if len(w) >= 2 and w in m][:SHOWN]} for w in missed]
              + [{"word": korean(s), "majors": []} for s in skills if not graph.weight(s)],
              "leans": [LEANS[n][0] for n in leans], "majors": [], "courses": [], "jobs": [], "entry": True, "no_jobs": [], "fits_lean": True}
    ranked = rank_majors(graph, skills, list(leans))
    if not ranked:
        return result
    top = ranked[0]
    develops = graph.majors[top["name"]]
    jobs = graph.rank_jobs(top["name"])
    if not jobs:
        jobs, result["entry"] = graph.rank_jobs(top["name"], career=None), False
    interests = set(top["matched"].values())
    shared = set(jobs[0]["matched"].values()) if jobs and jobs[0]["score"] >= WEAK else interests     # 직무가 약하면 관심사 쪽 과목
    asked = {s for j in graph.jobs if "신입" in j["career"] for s in (*j["requires"], *j["prefers"])}
    asked |= {load()[s].parent for s in asked}         # 파이썬을 요구하는 공고는 프로그래밍을 요구하는 공고이기도 하다
    result |= {
        "majors": [{"name": m["name"], "score": round(m["score"], 2),
                    "matched": [{"skill": korean(by), "courses": via[:3], "count": len(via)} for by, via in m["courses"].items()]}
                   for m in ranked[:SHOWN]],
        "courses": pick_courses(develops, shared, interests),
        "jobs": [job_card(j, develops) for j in jobs[:SHOWN]],
        "no_jobs": [korean(s) for s in top["matched"] if s not in asked],
        "fits_lean": not leans or fits_lean(graph, top["name"], list(leans)),
    }
    return result
