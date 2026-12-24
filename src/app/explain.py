"""추천 결과를 문장으로 풀어 쓴다. LLM은 이미 정해진 결과를 설명할 뿐, 순위를 바꾸지 않는다."""
from __future__ import annotations

from src import llm

SYSTEM = """고등학생에게 전공·직무 추천 결과를 설명한다.

[규칙]
1. [추천 결과] 에 있는 사실만 쓴다. 학과, 과목, 회사, 직무 이름은 적힌 그대로 쓰고 새로 만들지 않는다.
2. 왜 이 전공인지, 어떤 과목이 이 직무로 이어지는지, 따로 준비할 것은 무엇인지 순서로 쓴다.
3. [주의] 가 있으면 그 내용을 꼭 알려 준다. 부족한 결과를 좋게 꾸미지 않는다.
4. 합격 가능성, 연봉, 대학 순위, 점수는 말하지 않는다.
5. 쉬운 말과 존댓말로 4~6문장. 제목, 목록, 이모지는 쓰지 않는다."""


def topic(word: str) -> str:
    """받침에 맞는 조사: '게임'은, '컴퓨터'는"""
    code = ord(word[-1]) - ord("가")
    return f"'{word}'" + ("은(는)" if not 0 <= code < 11172 else "은" if code % 28 else "는")


def cautions(r: dict) -> list[str]:
    """화면과 설명에 함께 쓰는 알림."""
    out = [f"{topic(m['word'])} 지금 가진 자료로 역량을 이을 수 없어 추천에 넣지 못했습니다."
           + (f" 이름이 비슷한 전공: {', '.join(m['majors'])}" if m["majors"] else "") for m in r["missed"]]
    if r["majors"]:
        if not r["fits_lean"]:
            out.append(f"{r['majors'][0]['name']}에는 끌린다고 한 일({', '.join(r['leans'])})과 관련된 과목이 적습니다.")
        if not r["jobs"]:
            out.append("이 전공과 이어지는 공고가 없습니다.")
        elif not r["entry"]:
            out.append("이어지는 신입 공고가 없어 경력 공고를 보여 줍니다.")
        elif r["jobs"][0]["weak"]:
            out.append("이 전공에 잘 맞는 신입 공고가 부족합니다. 직무는 참고만 하세요.")
        if r["no_jobs"]:
            out.append(f"관심사 중 {', '.join(r['no_jobs'])} 역량을 요구하는 신입 공고는 지금 자료에 없습니다.")
    return out


def facts(r: dict) -> str:
    top, lines = r["majors"][0], []
    lines.append(f"학생의 관심사: {', '.join(r['skills'])}")
    if r["leans"] and r["fits_lean"]:
        lines.append(f"학생이 끌린다고 한 일: {', '.join(r['leans'])} (추천 전공에 관련 과목이 있다)")
    lines.append(f"추천 전공: {top['name']}")
    lines += [f"- 이 전공은 {m['skill']}을(를) {', '.join(m['courses'])} 과목에서 배운다" for m in top["matched"]]
    lines.append("들을 과목: " + ", ".join(c["name"] for c in r["courses"]))
    if r["jobs"]:
        job = r["jobs"][0]
        lines.append(f"추천 직무: {job['company']} {job['role']}")
        learned = [x for g in job["learn"] for x in g["skills"]]
        lines += [f"- 전공에서 배우는 것: {x['skill']} ← {', '.join(x['courses'])}" for x in learned if not x["from"]]
        for wide in dict.fromkeys(x["from"] for x in learned if x["from"]):
            lines.append(f"- 전공에서는 {wide}까지 배우고, 따로 익힐 것: {', '.join(x['skill'] for x in learned if x['from'] == wide)}")
        lines += [f"- 따로 준비할 것: {x['skill']} (공고: {x['posting']})" for x in job["prepare"]]
        lines += [f"- 공고가 찾는 전공: {x}" for x in job["wants"]]
    return "[추천 결과]\n" + "\n".join(lines) + "".join(f"\n[주의] {c}" for c in cautions(r))


def explain(r: dict) -> str:
    return llm.write(SYSTEM, facts(r)) if r["majors"] else ""
