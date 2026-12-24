"""웹 화면

실행:  python -m src.app.web            # http://127.0.0.1:5000
       python -m src.app.web example    # 예시 공고로
"""
from __future__ import annotations

import sys
import uuid
from collections import OrderedDict

from flask import Flask, jsonify, render_template, request

from src.app.explain import explain
from src.app.recommend import load_graph
from src.app.service import answer
from src.app.student import HINTS, LEANS, QUESTIONS
from src.graph.score import Graph
from src.llm import client

MAX_LENGTH, KEEP = 500, 100        # 답 하나의 글자 수, 설명을 쓰려고 기억해 두는 결과 수


def create_app(graph: Graph) -> Flask:
    app = Flask(__name__)
    results: OrderedDict[str, dict] = OrderedDict()

    @app.get("/")
    def index():
        return render_template("index.html", questions=QUESTIONS, hints=HINTS, leans={n: t for n, (t, _) in LEANS.items()},
                               source=graph.data["source"], credit=graph.data["credit"], max_length=MAX_LENGTH)

    @app.post("/api/recommend")
    def api_recommend():
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        text = {k: str(body.get(k) or "").strip()[:MAX_LENGTH] for k in ("interest", "activity", "lean", "again")}
        try:
            result = answer(graph, text["interest"], text["activity"], text["lean"], again=text["again"] if "again" in body else None)
        except Exception:
            app.logger.exception("추천 실패")
            return jsonify(error="답을 읽지 못했습니다. 잠시 뒤 다시 시도해 주세요."), 502
        key = uuid.uuid4().hex
        results[key] = result
        while len(results) > KEEP:
            results.popitem(last=False)
        return jsonify({**result, "id": key})

    @app.get("/api/explain/<key>")
    def api_explain(key: str):
        if key not in results:
            return jsonify(error="결과를 찾을 수 없습니다."), 404
        try:
            return jsonify(text=explain(results[key]))
        except Exception:
            app.logger.exception("설명 실패")
            return jsonify(error="설명을 쓰지 못했습니다. 위의 추천 결과는 그대로 볼 수 있습니다."), 502

    return app


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["example"]):
        raise SystemExit(__doc__)
    client()
    create_app(load_graph(example=bool(sys.argv[1:]))).run()
