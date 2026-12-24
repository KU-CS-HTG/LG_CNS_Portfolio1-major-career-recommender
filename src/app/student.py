"""학생의 답 → 관심 역량. LLM은 학생의 말을 옮겨 적기만 하고, 역량으로 바꾸는 일은 사전이 한다."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field

from src import llm
from src.extract.jobs import TOOLS
from src.skills.dictionary import from_student, load

# 3번 질문의 선택지와, 그쪽 전공이 기르는 역량
LEANS = {
    1: ("숫자나 자료를 분석하기", {"Data Analysis", "Statistics", "Economics", "Accounting", "Finance"}),
    2: ("기계·프로그램·제품을 만들거나 고치기", {"Mechanical Engineering", "Electrical Engineering", "Programming", "Materials Engineering",
                                "Chemical Engineering", "Construction", "Manufacturing"}),
    3: ("사람을 만나고 일을 이끌기", {"Management", "Marketing", "Human Resources", "International Trade", "Law", "Hospitality",
                         "Business Strategy"}),
    4: ("글·그림·영상으로 표현하기", {"Design", "Graphic Design", "UI/UX Design", "Media Content"}),
    5: ("건강과 안전을 돌보기", {"Life Science", "Pharmaceutical Science", "Food Science", "Occupational Safety"}),
}
QUESTIONS = (
    "요즘 관심 있거나 더 알아보고 싶은 분야가 있나요? 여러 개도 좋아요.",
    "재미있게 들은 과목이나 직접 해 본 활동이 있나요?",
    "어떤 일이 더 끌리나요? 2개까지 골라 주세요.",
)
HINTS = ("예: 식품, 패션, 법, 기계, 생명과학, 데이터", "예: 화학 실험, 옷 만들기, 영상 편집, 코딩, 동아리 회계")
ASK_AGAIN = ("이 중에 조금이라도 궁금한 것이 있나요? "
             "식품·생명과학 / 법·경제 / 경영·마케팅 / 디자인·콘텐츠 / 기계·전기·건축 / 화학·소재 / 컴퓨터·데이터 / 관광·무역")

SYSTEM = """고등학생이 쓴 답에서 관심사를 찾아 옮겨 적는다.

[방법]
1. likes: [관심 분야] 에서 관심 있다고 한 것.
2. activities: [과목·활동] 에서 재미있었거나 직접 해 본 것.
3. dislikes: 어느 답에서든 싫다고 하거나 관심 없다고 한 것. likes 나 activities 에는 적지 않는다.
4. 학생이 쓴 말을 짧은 명사구로 그대로 옮긴다. 다른 말로 바꾸거나, 떠오르는 것을 더하지 않는다.
5. 여러 개를 말했으면 하나씩 나눈다. "잘 모르겠어", "없어" 는 적지 않는다.

[예]
[관심 분야] 기계랑 음악. 수학은 싫어
[과목·활동] 동아리에서 드론을 만들어 봤어
→ likes ["기계", "음악"], activities ["드론"], dislikes ["수학"]"""


class Words(BaseModel):
    likes: list[str] = Field(description="관심 있다고 한 것. 없으면 빈 목록")
    activities: list[str] = Field(description="재미있었거나 해 본 것. 없으면 빈 목록")
    dislikes: list[str] = Field(description="싫다고 한 것. 없으면 빈 목록")


DONT_KNOW = re.compile(r"모르|모름|딱히|없(어|음|다|습니다|는)|아무거나")


def read(interest: str, activity: str) -> dict:
    """{"skills": 관심 역량, "missed": 사전에 없는 관심 분야, "words": LLM이 옮겨 적은 그대로}"""
    if not (interest.strip() or activity.strip()):
        return {"skills": [], "missed": [], "words": {}}
    words = llm.ask(SYSTEM, f"[관심 분야] {interest.strip() or '(없음)'}\n[과목·활동] {activity.strip() or '(없음)'}", Words)
    return to_skills(words, interest + "\n" + activity)


def is_said(phrase: str, text: str) -> bool:
    """학생이 한 말인가. '회계를 맡아서 장부를 정리' 를 '회계 장부 정리' 로, '옷을 만들어' 를 '옷 만들기' 로 줄인 것은 인정한다."""
    text = re.sub(r"\s", "", text)
    parts = phrase.split()
    written = [p for p in parts if p in text]
    return bool(written) and all(p in text or (len(p) > 2 and p.endswith("기") and p[:-1] in text) for p in parts)


def to_skills(words: dict, text: str) -> dict:
    """학생이 쓰지 않은 말은 LLM이 지어낸 것이므로 버린다."""
    def said(kind: str) -> list[str]:
        return [w.strip() for w in dict.fromkeys(words[kind]) if is_said(w, text) and not DONT_KNOW.search(w)]

    hated = {s for w in said("dislikes") for s in from_student(w)}
    likes, activities = said("likes"), said("activities")
    tools = [t for t in TOOLS if load()[t].posting.search(text)]            # "파이썬으로 게임을 만들었어" 에서 LLM이 파이썬을 빠뜨리기도 한다
    skills = [s for w in likes + activities for s in from_student(w)] + tools
    skills = [s for s in skills if s not in hated]
    return {"skills": list(dict.fromkeys(skills)), "missed": [w for w in likes if not from_student(w)], "words": words}


def read_leans(answer: str) -> list[int]:
    """'1번이랑 3번' → [1, 3]. 앞의 2개만."""
    found = re.findall("[1-5]", answer.translate(str.maketrans("①②③④⑤", "12345")))
    return [int(n) for n in dict.fromkeys(found)][:2]
