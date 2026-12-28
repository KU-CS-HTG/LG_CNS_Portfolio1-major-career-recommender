"""그래프를 Neo4j에 넣고, 추천 점수를 Cypher로 계산한다.

실행:  python -m src.graph.db       # 만들어 둔 그래프를 Neo4j에 넣고 개수를 확인

    (:Major)-[:TEACHES {courses}]->(:Skill)<-[:REQUIRES|PREFERS {evidence}]-(:Job)
    (:Skill)-[:PART_OF]->(:Skill)       파이썬 → 프로그래밍 처럼 더 넓은 역량

.env 에 NEO4J_URI, NEO4J_PASSWORD 가 있으면 앱이 Neo4j를 쓰고, 없으면 그래프 파일을 score.py 로 계산한다. 두 결과는 같다 (tests/test_db.py).
예시와 고용24 그래프는 graph 속성으로 나눈다. 넣고 지울 때 이 속성이 같은 것만 건드리므로 Neo4j에 있는 다른 자료는 그대로다.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
from functools import cache
from pathlib import Path

from src.graph.score import ENOUGH, MIN_LENGTH, PARENT_SHARE, Graph
from src.llm import ROOT
from src.skills.dictionary import korean
from src.skills.dictionary import load as dictionary

JOB = ("id", "company", "role", "career", "source", "url", "seen")
KEYS = {"Major": "name", "Skill": "name", "Job": "id"}

CLEAR = "MATCH (n:Major|Skill|Job|Source {graph: $graph}) DETACH DELETE n"
SAVE = [
    "UNWIND $skills AS s CREATE (:Skill {graph: $graph, name: s.name, korean: s.korean})",
    """UNWIND $skills AS s WITH s WHERE s.parent IS NOT NULL
       MATCH (child:Skill {graph: $graph, name: s.name}), (parent:Skill {graph: $graph, name: s.parent})
       CREATE (child)-[:PART_OF]->(parent)""",
    "UNWIND $majors AS m CREATE (n:Major {graph: $graph, order: m.order}) SET n += m.values",
    """UNWIND $teaches AS t MATCH (m:Major {graph: $graph, name: t.major}), (s:Skill {graph: $graph, name: t.skill})
       CREATE (m)-[:TEACHES {courses: t.courses, order: t.order}]->(s)""",
    "UNWIND $jobs AS j CREATE (n:Job {graph: $graph, order: j.order}) SET n += j.values",
    """UNWIND $requires AS r MATCH (j:Job {graph: $graph, id: r.job}), (s:Skill {graph: $graph, name: r.skill})
       CREATE (j)-[:REQUIRES {evidence: r.evidence, order: r.order}]->(s)""",
    """UNWIND $prefers AS r MATCH (j:Job {graph: $graph, id: r.job}), (s:Skill {graph: $graph, name: r.skill})
       CREATE (j)-[:PREFERS {evidence: r.evidence, order: r.order}]->(s)""",
    "CREATE (:Source {graph: $graph, credit: $credit, version: $version})",
]

# 역량에서 위로 0칸(똑같은 역량)이나 1칸(상위 역량) 올라가서 전공이 기르는 역량을 만나는지 본다. 둘 다 되면 똑같은 쪽을 쓴다
RANK_MAJORS = """
MATCH (m:Major {graph: $graph}) WHERE (m)-[:TEACHES]->()
WITH count(m) AS total
UNWIND range(0, size($interests) - 1) AS i
MATCH (want:Skill {graph: $graph, name: $interests[i]})
MATCH (want)-[up:PART_OF*0..1]->(s:Skill)<-[:TEACHES]-(teacher:Major)
WITH total, i, want, size(up) AS steps, count(teacher) AS teachers ORDER BY steps
WITH total, i, want, head(collect(teachers)) AS teachers
WITH i, want, sqrt(log(toFloat(total) / teachers)) AS rare
WITH collect({i: i, want: want, weight: CASE WHEN rare = 0 THEN 0.1 ELSE rare END}) AS wants
WITH wants, reduce(sum = 0.0, x IN wants | sum + x.weight) AS all
UNWIND wants AS x
WITH all, x.i AS i, x.want AS want, x.weight AS weight
MATCH (want)-[up:PART_OF*0..1]->(s:Skill)<-[t:TEACHES]-(m:Major)
WITH all, i, want, weight, m, s, t, size(up) AS steps ORDER BY steps
WITH all, i, want, weight, m, head(collect({by: s.name, courses: t.courses, share: CASE steps WHEN 0 THEN 1.0 ELSE $parent_share END})) AS hit
WITH all, i, want, weight, m, hit, CASE WHEN size(hit.courses) >= $enough THEN 1.0 ELSE toFloat(size(hit.courses)) / $enough END AS strength
ORDER BY i
WITH all, m, sum(weight * hit.share * strength) AS filled, collect({want: want.name, by: hit.by, courses: hit.courses}) AS hits
RETURN m.name AS name, filled / all AS score, hits
"""

RANK_JOBS = """
MATCH (m:Major {graph: $graph, name: $major})-[t:TEACHES]->(:Skill)
WITH m, CASE WHEN size(t.courses) >= $enough THEN 1.0 ELSE toFloat(size(t.courses)) / $enough END AS strength
WITH m, sqrt(sum(strength * strength)) AS size
WITH m, CASE WHEN size < 1 THEN 1.0 ELSE size END AS size
MATCH (j:Job {graph: $graph})-[r:REQUIRES|PREFERS]->(want:Skill)
WHERE $career IS NULL OR j.career CONTAINS $career
OPTIONAL MATCH (want)-[up:PART_OF*0..1]->(s:Skill)<-[t:TEACHES]-(m)
WITH size, j, r, want, s, t, size(up) AS steps ORDER BY steps
WITH size, j, r, want, head(collect(CASE WHEN s IS NOT NULL THEN {by: s.name, courses: size(t.courses),
     value: CASE steps WHEN 0 THEN 1.0 ELSE $parent_share END * CASE WHEN size(t.courses) >= $enough THEN 1.0 ELSE toFloat(size(t.courses)) / $enough END} END)) AS hit
ORDER BY type(r) DESC, r.order
WITH size, j, count(want) AS wanted, sum(coalesce(hit.value, 0.0)) AS overlap,
     collect({want: want.name, by: hit.by, courses: hit.courses, required: type(r) = 'REQUIRES'}) AS hits
WHERE overlap > 0
WITH j, hits, overlap / (size * sqrt(CASE WHEN wanted < $min_length THEN $min_length ELSE wanted END)) AS score
RETURN j.id AS id, CASE WHEN score > 1 THEN 1.0 ELSE score END AS score, hits
"""


def configured() -> bool:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    return bool(os.getenv("NEO4J_URI", "").strip())


@cache
def driver():
    from neo4j import GraphDatabase
    from neo4j.exceptions import AuthError, DriverError, Neo4jError
    uri = os.environ["NEO4J_URI"].strip()
    try:
        d = GraphDatabase.driver(uri, auth=(os.getenv("NEO4J_USER", "").strip() or "neo4j", os.getenv("NEO4J_PASSWORD", "")),
                                 notifications_disabled_classifications=["UNRECOGNIZED"])      # 빈 Neo4j에 처음 넣을 때 "아직 없는 이름" 이라는 경고
        d.verify_connectivity()
    except AuthError:
        raise SystemExit("Neo4j의 사용자 이름이나 비밀번호가 맞지 않습니다. .env 의 NEO4J_USER, NEO4J_PASSWORD 를 확인하세요.") from None
    except (DriverError, Neo4jError, ValueError) as e:
        raise SystemExit(f"Neo4j에 연결하지 못했습니다 ({uri}). Neo4j가 켜져 있는지 확인하세요. 파일로 실행하려면 .env 에서 NEO4J_URI 를 지우세요.\n{e}") from None
    atexit.register(d.close)
    return d


def run(query: str, **values) -> list[dict]:
    return [r.data() for r in driver().execute_query(query, values, database_=os.getenv("NEO4J_DATABASE") or None).records]


def rows(data: dict) -> dict:
    """그래프 파일 → Neo4j에 넣을 줄. order 는 과목과 역량의 순서를 파일과 똑같이 되돌리기 위한 것이다."""
    return {
        "graph": data["source"], "credit": data.get("credit", []),
        "skills": [{"name": s.name, "korean": korean(s.name), "parent": s.parent or None} for s in dictionary().values()],
        "majors": [{"order": i, "values": {k: v for k, v in m.items() if k != "develops"}} for i, m in enumerate(data["majors"])],
        "teaches": [{"major": m["name"], "skill": s, "courses": via, "order": i} for m in data["majors"] for i, (s, via) in enumerate(m["develops"].items())],
        "jobs": [{"order": i, "values": {k: j[k] for k in JOB}} for i, j in enumerate(data["jobs"])],
        **{part: [{"job": j["id"], "skill": s, "evidence": e, "order": i} for j in data["jobs"] for i, (s, e) in enumerate(j[part].items())]
           for part in ("requires", "prefers")},
    }


def save(data: dict) -> bool:
    """그래프를 Neo4j에 넣는다. 이미 같은 것이 들어 있으면 그대로 두고 False."""
    values = rows(data)
    version = hashlib.sha256(json.dumps([SAVE, values], ensure_ascii=False).encode()).hexdigest()
    if run("MATCH (s:Source {graph: $graph}) RETURN s.version AS version", graph=data["source"]) == [{"version": version}]:
        return False
    from neo4j.exceptions import ConstraintError
    for label, key in KEYS.items():
        run(f"CREATE CONSTRAINT recommender_{label.lower()} IF NOT EXISTS FOR (n:{label}) REQUIRE (n.graph, n.{key}) IS UNIQUE")

    def replace(tx):                                  # 한 번에 바꾼다. 중간에 실패하면 전의 그래프가 그대로 남는다
        for query in (CLEAR, *SAVE):
            tx.run(query, **values, version=version).consume()
    with driver().session(database=os.getenv("NEO4J_DATABASE") or None) as session:
        try:
            session.execute_write(replace)
        except ConstraintError as e:
            raise SystemExit(f"이 Neo4j에 이미 있는 다른 프로젝트의 제약 조건과 부딪혀 넣지 못했습니다. 바뀐 것은 없습니다. 빈 Neo4j를 따로 쓰세요.\n{e}") from None
    return True


class Neo4jGraph(Graph):
    """Neo4j에 있는 그래프. 쓰는 방법은 Graph와 같고, 전공과 직무의 순위를 Cypher로 계산한다."""

    def __init__(self, source: str):
        self.source = source
        super().__init__(self._read())

    def query(self, cypher: str, **values) -> list[dict]:
        """Cypher에서 $graph 로 이 그래프만 고를 수 있다."""
        return run(cypher, graph=self.source, **values)

    def _read(self) -> dict:
        found = self.query("MATCH (s:Source {graph: $graph}) RETURN s.credit AS credit")
        if not found:
            raise SystemExit(f"Neo4j에 {self.source} 그래프가 없습니다. python -m src.graph.db 를 먼저 실행하세요.")
        majors = self.query("""MATCH (m:Major {graph: $graph}) OPTIONAL MATCH (m)-[t:TEACHES]->(s:Skill)
            WITH m, t, s ORDER BY m.order, t.order
            WITH m, collect([s.name, t.courses]) AS develops
            RETURN properties(m) AS major, develops ORDER BY m.order""")
        jobs = self.query("""MATCH (j:Job {graph: $graph}) OPTIONAL MATCH (j)-[r:REQUIRES|PREFERS]->(s:Skill)
            WITH j, r, s ORDER BY j.order, r.order
            WITH j, collect([type(r), s.name, r.evidence]) AS wants
            RETURN properties(j) AS job, wants ORDER BY j.order""")
        plain = lambda node: {k: v for k, v in node.items() if k not in ("graph", "order")}
        return {
            "source": self.source, "credit": found[0]["credit"],
            "majors": [{**plain(r["major"]), "develops": {s: via for s, via in r["develops"] if s}} for r in majors],
            "jobs": [{**plain(r["job"]), "requires": {s: e for kind, s, e in r["wants"] if kind == "REQUIRES"},
                      "prefers": {s: e for kind, s, e in r["wants"] if kind == "PREFERS"}} for r in jobs],
        }

    def rank_majors(self, interests: list[str]) -> list[dict]:
        found = self.query(RANK_MAJORS, interests=list(dict.fromkeys(interests)), enough=ENOUGH, parent_share=PARENT_SHARE)
        ranked = [{"name": r["name"], "score": r["score"], "matched": {h["want"]: h["by"] for h in r["hits"]},
                   "courses": {h["by"]: h["courses"] for h in r["hits"]}} for r in found]
        return self.sort_majors(ranked)

    def rank_jobs(self, major: str, career: str | None = "신입") -> list[dict]:
        found = self.query(RANK_JOBS, major=major, career=career, enough=ENOUGH, parent_share=PARENT_SHARE, min_length=MIN_LENGTH)
        jobs = {j["id"]: j for j in self.jobs}
        ranked = [{"job": jobs[r["id"]], "score": r["score"], "matched": {h["want"]: h["by"] for h in r["hits"] if h["by"]},
                   "to_prepare": [h["want"] for h in r["hits"] if h["required"] and not h["by"]],
                   "depth": sum({h["by"]: h["courses"] for h in r["hits"] if h["by"]}.values())} for r in found]
        return self.sort_jobs(ranked)


def open_graph(data: dict) -> Graph:
    """Neo4j를 쓰도록 설정했으면 넣고 그것을 쓴다. 이미 같은 그래프가 들어 있으면 다시 넣지 않는다."""
    if not configured():
        return Graph(data)
    save(data)
    return Neo4jGraph(data["source"])


def read(path: Path) -> Graph:
    return open_graph(json.loads(path.read_text(encoding="utf-8")))


def main() -> None:
    from src.graph.build import OUTPUT
    if not configured():
        raise SystemExit(".env 에 NEO4J_URI 가 없습니다. README의 'Neo4j로 실행하기'를 보세요.")
    for source, path in OUTPUT.items():
        if path.exists():
            new = save(json.loads(path.read_text(encoding="utf-8")))
            nodes = run("MATCH (n:Major|Skill|Job {graph: $graph}) RETURN labels(n)[0] AS name, count(*) AS n ORDER BY name", graph=source)
            links = run("MATCH ({graph: $graph})-[r]->({graph: $graph}) RETURN type(r) AS name, count(*) AS n ORDER BY name", graph=source)
            print(f"{source} 그래프: " + ("새로 넣음" if new else "이미 같은 것이 들어 있음"))
            for title, found in (("노드", nodes), ("관계", links)):
                print(f"  {title}: " + ", ".join(f"{r['name']} {r['n']}개" for r in found))


if __name__ == "__main__":
    main()
