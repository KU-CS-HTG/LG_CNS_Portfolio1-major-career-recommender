"""LLM을 부르는 곳은 여기뿐이다. 모델을 바꾸려면 MODEL 만 고친다.

모델은 16개 학과의 과목으로 비교해 골랐다 (2026-12-23). gpt-4o-mini 보다 정답을 많이 찾고(63% → 88%) 틀린 답이 적었다.
"""
from __future__ import annotations

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
MODEL = "gpt-6-luna"
OPTIONS = {"reasoning_effort": "none", "temperature": 0}
WORKERS, SAVE_EVERY = 8, 20


@cache
def client():
    from dotenv import load_dotenv
    from openai import OpenAI
    load_dotenv(ROOT / ".env")
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise SystemExit(".env 에 OPENAI_API_KEY 가 없습니다.")
    return OpenAI()


def ask(system: str, user: str, schema: type[BaseModel]) -> dict:
    """한 번 묻고 schema 모양의 답을 받는다."""
    res = client().chat.completions.parse(
        model=MODEL, response_format=schema, **OPTIONS,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    parsed = res.choices[0].message.parsed
    if parsed is None:
        raise ValueError("형식에 맞지 않는 답")
    return parsed.model_dump()


def write(system: str, user: str) -> str:
    """글을 받는다."""
    res = client().chat.completions.create(
        model=MODEL, **OPTIONS, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return (res.choices[0].message.content or "").strip()


def ask_all(questions: dict[str, str], system: str, schema: type[BaseModel], path: Path) -> dict[str, dict]:
    """{이름: 질문} → {이름: 답}. 답은 path 에 저장해 두고, 이미 받은 것은 다시 묻지 않는다.

    모델이나 프롬프트, 질문이 바뀌면 새로 묻는다. 실패한 것은 저장하지 않으므로 다시 실행하면 그것만 묻는다.
    """
    setting = MODEL + json.dumps(OPTIONS) + system + json.dumps(schema.model_json_schema(), ensure_ascii=False)
    keys = {name: f"{name}|{hashlib.sha1((setting + q).encode()).hexdigest()[:10]}" for name, q in questions.items()}
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    todo = [name for name in questions if keys[name] not in saved]
    if todo:
        client()                                                  # 키가 없으면 묻기 전에 멈춘다
        print(f"LLM에 {len(todo)}번 묻습니다 (이미 받은 답 {len(questions) - len(todo)}개)")
    failed = 0
    for start in range(0, len(todo), SAVE_EVERY):
        part = todo[start:start + SAVE_EVERY]
        with ThreadPoolExecutor(WORKERS) as pool:
            jobs = {name: pool.submit(ask, system, questions[name], schema) for name in part}
        for name, job in jobs.items():
            if error := job.exception():
                failed += 1
                print(f"  ! 실패 {name}: {type(error).__name__} {str(error)[:150]}")
            else:
                saved[keys[name]] = job.result()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
        if not any(key in saved for key in keys.values()):         # 하나도 못 받았으면 더 물어도 소용없다
            raise SystemExit("처음부터 모두 실패했습니다. API 키와 인터넷 연결을 확인하세요.")
        print(f"  {start + len(part)}/{len(todo)}")
    if failed:
        print(f"{failed}개가 실패했습니다. 같은 명령을 다시 실행하면 실패한 것만 묻습니다.")
    return {name: saved[key] for name, key in keys.items() if key in saved}
