"""채용공고 → 직무가 요구하는 역량과 근거 구절

실행:  python -m src.extract.jobs            # 예시 공고와 고용24 공고(받아 둔 것이 있으면)
       python -m src.extract.jobs sample     # 고용24 공고 8개만 뽑아 답을 자세히 출력
       python -m src.extract.jobs dropped    # 근거 구절과 이름이 이어지지 않아 버린 답 보기
출력:  data/답_예시공고.json, private/답_고용24.json      LLM의 답 그대로
       private/사전에_없는_표현.csv                    사전에 넣을지 사람이 볼 목록

LLM에게는 공고에 적힌 것을 종류별로 나누는 일만 시킨다. "제품 이름은 빼라" 고 시키면 잘 지키지 않지만,
"제품" 이라고 표시하게 한 뒤 코드가 버리면 항상 똑같이 동작한다.
"""
from __future__ import annotations

import csv
import html
import json
import re
import sys
from collections import Counter, defaultdict
from typing import Literal

from pydantic import BaseModel, Field

from src.collect import work24
from src.llm import ROOT, ask_all
from src.skills.dictionary import from_posting, load

EXAMPLES = ROOT / "data" / "예시공고.json"
ANSWERS = {"예시": ROOT / "data" / "답_예시공고.json", "고용24": ROOT / "private" / "답_고용24.json"}
UNKNOWN = ROOT / "private" / "사전에_없는_표현.csv"
KEEP = ("업무", "지식", "도구")

# 이름이 적혀 있으면 쓴다는 뜻이 분명한 도구. LLM은 여러 개가 나열되면 앞의 몇 개만 적기도 해서 공고에서 직접 찾는다
TOOLS = ("Python", "Java", "JavaScript", "C++", "C#", "SQL", "Git", "AWS", "Docker", "Kubernetes", "AutoCAD", "CATIA", "Creo",
         "SolidWorks", "Inventor", "MATLAB", "Simulink", "PLC", "ROS")


class Item(BaseModel):
    evidence: str = Field(description="근거가 되는 공고 구절을 그대로 복사 (30자 이내)")
    kind: Literal["업무", "지식", "도구", "제품", "태도", "자격"]
    name: str = Field(description="짧은 이름 (2~12자, 도구는 공고에 적힌 대로)")
    preferred: bool = Field(description="[우대] 에만 있으면 true")


class Answer(BaseModel):
    items: list[Item] = Field(description="최대 25개")


SYSTEM = """채용공고 한 건을 읽고, 적혀 있는 것을 종류별로 나눈다.

[종류]
- 업무: 이 직무가 하는 일. 어느 회사에서나 통하는 이름으로 쓴다. 예: 설비 보전, 품질관리, 해외 영업, 채용, 재고 관리
- 지식: 배워서 아는 분야, 이론, 법규, 규격. 전공 이름도 여기에 적는다. 예: 유기화학, 세법, 열역학, GMP
- 도구: 소프트웨어, 프로그래밍 언어, 장비. 예: Python, SAP, AutoCAD, PLC, HPLC
- 제품: 회사가 만들거나 파는 것, 브랜드, 서비스 이름, 취급 품목. 예: 냉장고, 화장품 원료, 쇼핑몰 앱
- 태도: 성격이나 자세. 예: 협업, 성실성, 책임감
- 자격: 어학, 자격증, 면허, 학력, 경력 연수. 예: 영어, 운전면허, 전기기사

[방법]
1. 직무명과 [업무] 에서 하는 일을 1~6개 찾는다. 한 공고에 여러 직무가 있으면 직무마다 1개씩 찾는다.
   물건 이름만 적혀 있어도 직무명을 보고 하는 일을 쓴다.
2. [필수] 와 [우대] 에서 지식과 도구를 빠짐없이 찾는다. 묶지 말고 하나씩 쓴다.
   "기계/전기/산업공학 등 공학 지식" → "기계공학", "전기공학", "산업공학"
3. 제품, 태도, 자격은 합쳐서 5개까지만 쓴다.
4. 공고에 없는 내용은 쓰지 않는다. 같은 뜻은 한 번만 쓴다.

[예]
직무명: 매장운영 / 업무: 냉장고, 세탁기 / 필수: 성실하신 분
→ 업무 "매장 운영", 제품 "냉장고", 제품 "세탁기", 태도 "성실성"
직무명: 원료팀 / 업무: 화장품 원료 수입 및 입고 검사 / 필수: 화학 전공 / 우대: 영어 가능자
→ 업무 "수입 업무", 업무 "입고 검사", 지식 "화학", 제품 "화장품 원료", 자격 "영어"(우대)"""


# ── 공고를 같은 모양으로 ──────────────────────────────────────

BULLET = re.compile(r"^(?:[\s\-–—·•∙ㆍ*※▶■□○●◦▪◆◇>✓✔]+|\(?\d{1,2}[.)]\s+|[①-⑳]\s*)+")
NO_ROLE = re.compile(r"신입|경력|인턴|사원|직원|채용|모집|정규직|계약직|종합직|일반직|무관|부문|분야|[\W\d_]")


def lines(text: str | None) -> list[str]:
    text = re.sub(r"<[^>]+>", "\n", html.unescape(text or ""))
    return [x for line in re.split(r"[\r\n]+", text) if len(x := BULLET.sub("", line).strip()) > 1]


def split_preferred(rows: list[str]) -> tuple[list[str], list[str]]:
    """고용24의 지원자격에는 필수와 우대가 섞여 있다. '우대사항' 제목 아래와 '우대' 가 든 줄을 우대로 본다."""
    required, preferred, under = [], [], False
    for line in rows:
        title = re.sub(r"[\W_]", "", line)
        if re.fullmatch(r"우대(사항|조건|요건)?", title):
            under = True
        elif re.fullmatch(r"(필수|자격|지원자격|공통)(사항|조건|요건)?", title):
            under = False
        else:
            (preferred if under or "우대" in line else required).append(line)
    return required, preferred


def work24_jobs() -> list[dict]:
    jobs = []
    for n in work24.load():
        for i, r in enumerate(n["recruits"], 1):
            role = r.get("empRecrNm", "")
            if not NO_ROLE.sub("", role):                     # '경력(종합직)' 처럼 무슨 일인지 알 수 없는 이름
                role = n.get("empWantedTitle", "") or role
            required, preferred = split_preferred(lines(r.get("sptCertEtc")))
            career = r.get("empWantedCareerNm", "")
            jobs.append({
                "id": f"고용24-{n['empSeqno']}-{i}", "회사": n.get("empBusiNm", ""), "직무": role,
                "경력": "신입/경력" if career == "경력무관" else career.replace("|", "/") or "미표기",
                "업무": lines(r.get("jobCont")), "필수": required, "우대": preferred,
                "주소": n.get("empWantedHomepgDetail", ""), "받은날": n["last_seen"]})
    return jobs


def example_jobs() -> list[dict]:
    return json.loads(EXAMPLES.read_text(encoding="utf-8"))


# ── LLM의 답을 역량으로 ───────────────────────────────────────

def question(job: dict) -> str:
    part = [f"[{k}]\n" + ("\n".join(f"- {x}" for x in job[k]) or "(없음)") for k in ("업무", "필수", "우대")]
    return "\n\n".join([f"직무명: {job['직무']}\n회사: {job['회사']}\n경력: {job['경력']}", *part])


def is_written(phrase: str, job: dict) -> bool:
    """구절의 단어가 모두 공고에 있는가. 띄어쓰기와 기호 차이는 봐준다."""
    text = re.sub(r"[\W_]", "", " ".join([job["직무"], *job["업무"], *job["필수"], *job["우대"]])).lower()
    words = re.findall(r"\w+", phrase.lower())
    return bool(words) and all(w in text for w in words)


# 어느 일에나 붙는 말. 이것만 같아서는 '영업 관리' 와 '재고를 관리합니다' 처럼 다른 일일 수 있다
COMMON = re.compile("관리|업무|운영|담당|지원|개발|분석|작성|제작|전공|관련|경험|지식|능력|활용|사용|기술")


def pieces(text: str) -> set[str]:
    """비교할 글자 조각. 한글은 두 글자씩('위생 기준' → 위생, 기준), 영어는 단어 그대로."""
    words = re.findall(r"[a-z0-9+#]+|[가-힣]+", COMMON.sub(" ", text.lower()))
    return {x for w in words for x in ([w] if w[0].isascii() else [w[i:i + 2] for i in range(len(w) - 1)])}


def supports(evidence: str, name: str) -> bool:
    """근거 구절이 이 이름을 뒷받침하는가: 같은 역량을 가리키거나, 겹치는 글자가 있다."""
    return bool(set(from_posting(evidence)) & set(from_posting(name)) or pieces(evidence) & pieces(name))


def role(job: dict) -> str:
    """직무명. 끝의 '직원 채용' 은 하는 일이 아니라 모집한다는 말이므로 뗀다. 두면 인사 역량으로 읽힌다."""
    return re.sub(r"(직원)? *(채용|모집) *$", " ", job["직무"]).strip()


def names(item: dict, job: dict) -> list[str]:
    """쓸 수 있는 이름. '전기, 전자' 는 나눈다.

    이름이 공고에 있으면 남긴다. 없으면 LLM이 줄여 쓴 것일 수 있으므로, 공고에 있는 근거 구절이나 직무명이 뒷받침할 때만 남긴다.
    """
    if item["kind"] not in KEEP:
        return []
    parts = [x.strip() for x in item["name"].split(",") if x.strip()]
    real = is_written(item["evidence"], job)
    return [x for x in parts if is_written(x, job) or real and (supports(item["evidence"], x) or supports(role(job), x))]


def read_directly(job: dict) -> list[tuple[str, str, bool]]:
    """LLM 없이 공고에서 바로 읽는 (역량, 근거, 우대인가): 직무명에 적힌 것과 도구 이름."""
    title = re.sub(r"\[.*?\]", " ", role(job)).strip()      # [부서 이름] 은 하는 일이 아니다
    found = [(s, title, False) for s in from_posting(title)]
    for part in ("업무", "필수", "우대"):
        found += [(t, line, part == "우대") for line in job[part] for t in TOOLS if load()[t].posting.search(line)]
    return found


def skills(answer: dict, job: dict) -> tuple[dict[str, str], dict[str, str]]:
    """(필수 역량, 우대 역량). 각각 {역량: 근거 구절}. 양쪽에 있으면 필수로 본다."""
    found = [(s, item["evidence"] if is_written(item["evidence"], job) else name, item["preferred"])
             for item in answer["items"] for name in names(item, job) for s in from_posting(name)]
    required, preferred = {}, {}
    for skill, evidence, only_preferred in found + read_directly(job):
        (preferred if only_preferred else required).setdefault(skill, evidence)
    return required, {s: e for s, e in preferred.items() if s not in required}


def extract(source: str, jobs: list[dict]) -> list[dict]:
    """공고 → 그래프에 넣을 직무. 역량이 하나도 없는 직무는 뺀다."""
    answers = ask_all({j["id"]: question(j) for j in jobs}, SYSTEM, Answer, ANSWERS[source])
    out = []
    for job in jobs:
        if job["id"] in answers:
            required, preferred = skills(answers[job["id"]], job)
            if required or preferred:
                out.append({"id": job["id"], "company": job["회사"], "role": job["직무"], "career": job["경력"], "source": source,
                            "url": job.get("주소", ""), "seen": job.get("받은날", ""), "requires": required, "prefers": preferred})
    if source == "고용24":
        save_unknown(jobs, answers)
    return out


def save_unknown(jobs: list[dict], answers: dict[str, dict]) -> None:
    """사전에 없는 표현을 여러 회사가 쓰는 순으로 적는다. 한 회사만 쓰는 말은 새 역량으로 넣을 근거가 약하다."""
    companies, count, kinds = defaultdict(set), Counter(), {}
    for job in jobs:
        for item in answers.get(job["id"], {"items": []})["items"]:
            for name in names(item, job):
                if not from_posting(name):
                    companies[name].add(job["회사"])
                    count[name] += 1
                    kinds.setdefault(name, item["kind"])
    UNKNOWN.parent.mkdir(parents=True, exist_ok=True)
    with UNKNOWN.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["표현", "종류", "회사 수", "직무 수"])
        w.writerows([n, kinds[n], len(companies[n]), count[n]] for n in sorted(count, key=lambda n: (-len(companies[n]), -count[n], n)))


def sources() -> dict[str, list[dict]]:
    return {k: v for k, v in (("예시", example_jobs()), ("고용24", work24_jobs())) if v}


def sample() -> None:
    jobs = work24_jobs()
    if not jobs:
        raise SystemExit("받아 둔 고용24 공고가 없습니다. python -m src.collect.work24 를 먼저 실행하세요.")
    jobs = jobs[::max(1, len(jobs) // 8)][:8]
    answers = ask_all({j["id"]: question(j) for j in jobs}, SYSTEM, Answer, ANSWERS["고용24"])
    for job in jobs:
        if job["id"] not in answers:
            continue
        items = answers[job["id"]]["items"]
        print(f"\n■ {job['회사']} | {job['직무']} | {job['경력']}\n  공고: {' / '.join(job['업무'])[:140]}")
        for kind in (*KEEP, "제품", "태도", "자격"):
            print(f"  {kind}: " + ", ".join(i["name"] + ("(우대)" if i["preferred"] else "") for i in items if i["kind"] == kind))
        required, preferred = skills(answers[job["id"]], job)
        print(f"  → 필수 {list(required)} / 우대 {list(preferred)}")


def dropped() -> None:
    """근거 구절은 공고에 있지만 이름과 이어지지 않아 버린 답. 맞는 답까지 버리지 않는지 눈으로 확인한다."""
    for source, jobs in sources().items():
        answers = ask_all({j["id"]: question(j) for j in jobs}, SYSTEM, Answer, ANSWERS[source])
        rows = [(job["직무"], name, item["evidence"], from_posting(name)) for job in jobs
                for item in answers.get(job["id"], {"items": []})["items"] if item["kind"] in KEEP and is_written(item["evidence"], job)
                for name in map(str.strip, item["name"].split(",")) if name and name not in names(item, job)]
        used = [r for r in rows if r[3]]
        print(f"\n■ {source}: 버린 이름 {len(rows)}개, 그중 역량으로 이어지던 것 {len(used)}개")
        for role, name, evidence, skills_ in used:
            print(f"  {role} | {name} ({', '.join(skills_)}) ← {evidence}")


def main() -> None:
    for source, jobs in sources().items():
        done = extract(source, jobs)
        two = sum(len(j["requires"]) + len(j["prefers"]) >= 2 for j in done)
        print(f"{source}: 직무 {len(jobs)}개 중 역량이 잡힌 직무 {len(done)}개 (2개 이상 {two}개), "
              f"신입이 지원할 수 있는 직무 {sum('신입' in j['career'] for j in done)}개")


if __name__ == "__main__":
    commands = {(): main, ("sample",): sample, ("dropped",): dropped}
    if tuple(sys.argv[1:]) not in commands:
        raise SystemExit(__doc__)
    commands[tuple(sys.argv[1:])]()
