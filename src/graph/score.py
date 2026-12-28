"""그래프를 읽고 점수를 계산한다. LLM은 쓰지 않는다.

전공 ─ 기른다(근거 과목) → 역량 ← 요구한다(근거 구절) ─ 직무
"""
from __future__ import annotations

import json
import math
from collections import Counter
from functools import cached_property
from pathlib import Path

from src.skills.dictionary import load as dictionary

ENOUGH = 3            # 근거 과목이 이만큼이면 그 역량을 충분히 기른다고 본다
PARENT_SHARE = 0.5    # 상위 역량으로만 맞으면 절반만 센다
WEAK = 0.4            # 1위 직무의 점수가 이보다 낮으면 "맞는 신입 공고가 부족하다" 고 알린다
MIN_LENGTH = 1.5      # 역량이 1개뿐인 직무가 만점을 쉽게 받지 않도록 1.5개로 친다


def strength(courses: list[str]) -> float:
    """과목 1개 1/3, 2개 2/3, 3개 이상 1"""
    return min(1.0, len(courses) / ENOUGH)


def match(wanted, have) -> dict[str, str]:
    """{원하는 역량: 그것을 채운 역량}. 똑같은 것이 없으면 상위 역량이 있는지 본다.

    위로만 올라간다. 직무가 Oracle 을 요구하면 Database 를 요구한다고 볼 수 있지만,
    전공이 Database 를 가르친다고 Oracle 까지 가르친다고 볼 수는 없다.
    """
    found = {}
    for s in wanted:
        parent = dictionary()[s].parent
        if s in have:
            found[s] = s
        elif parent in have:
            found[s] = parent
    return found


def share(wanted: str, covered_by: str) -> float:
    return 1.0 if wanted == covered_by else PARENT_SHARE


class Graph:
    def __init__(self, data: dict):
        self.data = data
        self.majors = {m["name"]: m["develops"] for m in data["majors"] if m["develops"]}
        self.jobs = data["jobs"]

    @classmethod
    def read(cls, path: Path) -> Graph:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    @cached_property
    def rarity(self) -> dict[str, float]:
        """드문 역량일수록 크다. 많은 전공이 기르는 역량은 전공을 구별하는 데 도움이 되지 않는다."""
        count = Counter(s for skills in self.majors.values() for s in skills)
        return {s: math.sqrt(math.log(len(self.majors) / n)) or 0.1 for s, n in count.items()}

    def weight(self, skill: str) -> float | None:
        """이 역량이나 상위 역량을 기르는 전공이 없으면 None."""
        return self.rarity.get(skill) or self.rarity.get(dictionary()[skill].parent)

    def rank_majors(self, interests: list[str]) -> list[dict]:
        """학생의 관심 역량을 많이 채우는 전공부터. 점수 1은 모두 충분히 가르친다는 뜻이다."""
        weights = {s: w for s in dict.fromkeys(interests) if (w := self.weight(s))}
        ranked = []
        for name, develops in self.majors.items():
            if found := match(weights, develops):
                score = sum(weights[s] * share(s, by) * strength(develops[by]) for s, by in found.items()) / sum(weights.values())
                ranked.append({"name": name, "score": score, "matched": found,
                               "courses": {by: develops[by] for by in dict.fromkeys(found.values())}})
        return self.sort_majors(ranked)

    @staticmethod
    def sort_majors(ranked: list[dict]) -> list[dict]:
        return sorted(ranked, key=lambda m: (-round(m["score"], 6), -sum(map(len, m["courses"].values())), m["name"]))

    def rank_jobs(self, major: str, career: str | None = "신입") -> list[dict]:
        """전공이 기르는 역량과 많이 겹치는 직무부터. 어느 쪽이든 맞지 않는 역량이 많으면 낮아진다."""
        develops = self.majors[major]
        power = {s: strength(via) for s, via in develops.items()}
        size = max(1.0, math.sqrt(sum(p * p for p in power.values())))     # 과목 하나로 이어진 전공이 커지지 않게 1 이상으로
        ranked = []
        for job in self.jobs:
            if career and career not in job["career"]:
                continue
            wanted = [*job["requires"], *job["prefers"]]
            if found := match(wanted, develops):
                hit = sum(share(s, by) * power[by] for s, by in found.items())
                score = min(1.0, hit / (size * math.sqrt(max(len(wanted), MIN_LENGTH))))
                ranked.append({"job": job, "score": score, "matched": found,
                               "to_prepare": [s for s in job["requires"] if s not in found],
                               "depth": sum(len(develops[by]) for by in set(found.values()))})
        return self.sort_jobs(ranked)

    @staticmethod
    def sort_jobs(ranked: list[dict]) -> list[dict]:
        return sorted(ranked, key=lambda j: (-round(j["score"], 6), -j["depth"], j["job"]["id"]))
