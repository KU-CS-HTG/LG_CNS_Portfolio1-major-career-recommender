"""명령줄과 웹 화면이 함께 쓰는 순서: 답 읽기 → 추천 → 이을 것이 없으면 한 번 더 묻기"""
from __future__ import annotations

from src.app import student
from src.app.explain import cautions
from src.app.recommend import recommend
from src.graph.score import Graph


def answer(graph: Graph, interest: str, activity: str, lean: str, again: str | None = None) -> dict:
    """again: 되물은 질문의 답. 이미 한 번 물었으면 더 묻지 않는다."""
    read = student.read("\n".join(x for x in (interest, again) if x), activity)
    result = recommend(graph, read["skills"], student.read_leans(lean), read["missed"])
    result["words"] = read["words"]
    result["cautions"] = cautions(result)
    result["ask_again"] = student.ASK_AGAIN if not result["majors"] and again is None else ""
    return result
