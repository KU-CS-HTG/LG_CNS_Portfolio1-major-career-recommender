"""역량 사전(역량사전.yaml)을 읽어 말을 역량 이름으로 바꾼다. LLM은 쓰지 않는다."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

PATH = Path(__file__).with_name("역량사전.yaml")
WHOLE_ONLY = {"정보"}      # 학생이 이 말만 했을 때 과목 이름으로 본다. "환경 정보" 는 컴퓨터가 아니다
FIELDS = {"상위", "같은표현", "공고", "과목", "인정과목", "학생"}


@dataclass(frozen=True)
class Skill:
    name: str
    parent: str | None
    same: tuple[str, ...]
    student: tuple[str, ...]
    posting: re.Pattern | None
    course: re.Pattern | None
    accept: re.Pattern | None


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def parse(text: str) -> dict[str, Skill]:
    """사전을 읽고 잘못 적은 곳을 바로 알린다. 조용히 넘어가면 전공과 직무의 연결이 이유 없이 사라진다."""
    # re.ASCII: 한글을 단어 글자로 보지 않아야 'Python으로' 의 Python 뒤에서도 \b 가 맞는다
    skills = {}
    for name, row in yaml.safe_load(text).items():
        if unknown := set(row) - FIELDS:
            raise ValueError(f"{name}: 모르는 칸 {sorted(unknown)}")
        pattern = {f: re.compile(row[f], re.I | re.ASCII) if row.get(f) else None for f in ("공고", "과목", "인정과목")}
        skills[name] = Skill(name, row.get("상위"), tuple(row.get("같은표현", ())), tuple(row.get("학생", ())),
                             pattern["공고"], pattern["과목"], pattern["인정과목"])
    for s in skills.values():
        if s.parent and s.parent not in skills:
            raise ValueError(f"{s.name}: 상위 역량 {s.parent} 이(가) 사전에 없습니다")
    return skills


@cache
def load() -> dict[str, Skill]:
    return parse(PATH.read_text(encoding="utf-8"))


def _index(field: str) -> dict[str, str]:
    """표현 → 역량. 같은 표현이 두 역량에 있으면 어느 쪽인지 알 수 없으므로 멈춘다."""
    index: dict[str, str] = {}
    for s in load().values():
        for word in (s.name, *getattr(s, field)):
            if index.setdefault(_key(word), s.name) != s.name:
                raise ValueError(f"'{word}' 이(가) {index[_key(word)]} 와 {s.name} 에 모두 있습니다")
    return index


@cache
def _same() -> dict[str, str]:
    return _index("same")


@cache
def _student() -> dict[str, str]:
    return _index("student")


def find_same(term: str) -> str | None:
    """역량 이름이나 같은 표현과 글자가 똑같을 때만."""
    return _same().get(_key(term))


def _without_parents(names: Iterable[str]) -> list[str]:
    """더 구체적인 역량이 잡혔으면 그 상위 역량은 뺀다. 상위로 맞는 것은 점수 계산에서 따로 본다."""
    names = list(dict.fromkeys(names))
    parents = {load()[n].parent for n in names}
    return [n for n in names if n not in parents]


def from_posting(term: str) -> list[str]:
    """공고의 표현 하나 → 역량. 똑같은 표현을 먼저 찾고, 없으면 키워드로 찾는다."""
    if exact := find_same(term):
        return [exact]
    return _without_parents(s.name for s in load().values() if s.posting and s.posting.search(term))


def from_student(word: str) -> list[str]:
    """학생이 말한 관심사 하나 → 역량. 학생의 말에 없으면 공고와 같은 방법으로 찾는다."""
    if exact := _student().get(_key(word)):
        return [exact]
    if found := from_posting(word):
        return found
    # '축제 포스터 만들기' 안의 '포스터'. 한 글자는 '방법' 안의 '법' 처럼 엉뚱하게 맞으므로 뺀다
    return _without_parents(s for w, s in _student().items() if len(w) >= 2 and w not in WHOLE_ONLY and w in _key(word))


def korean(skill: str) -> str:
    """화면에 보여 줄 이름. 한글로 된 같은 표현이 있으면 그것을 쓴다."""
    if skill in ("C", "SQL", "Git", "PLC"):         # 한글 표현이 뜻이 다르거나 더 어렵다 (SQL 의 '오라클')
        return skill
    if skill == "React":                             # Vue 도 같은 역량으로 본다. 공고에 없는 이름만 보이면 헷갈린다
        return "React·Vue"
    return next((w for w in load()[skill].same if re.search("[가-힣]", w)), skill)


def from_courses(courses: list[str]) -> dict[str, list[str]]:
    """과목명에 분명히 드러난 역량 → 근거 과목."""
    found = {s.name: [c for c in courses if s.course.search(c)] for s in load().values() if s.course}
    return {name: via for name, via in found.items() if via}


def accepted(skill: str, courses: list[str]) -> list[str]:
    """LLM이 근거로 든 과목 가운데 인정할 수 있는 것."""
    rule = load()[skill].accept
    return [c for c in courses if rule.search(c)] if rule else courses
