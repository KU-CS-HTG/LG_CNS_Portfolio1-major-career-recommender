"""고용24 공채속보 받기 (공식 오픈API)

준비:  .env 에 WORK24_API_KEY=발급받은키   (키는 커밋하지 않는다)
실행:  python -m src.collect.work24           # 대기업·중견기업 공고를 받아 오늘 날짜로 저장
       python -m src.collect.work24 count     # 기업 구분별 공고 수만 확인
       python -m src.collect.work24 stats     # 지금까지 모은 공고의 집계
출력:  private/work24/raw_YYYYMMDD.json       (이용 조건 때문에 저장소에 올리지 않는다)
명세:  고용24 > OPEN-API > 채용정보 > 공채속보 (목록 210L21, 상세 210D21)

하루치 공고는 100건 남짓이라, 날짜별로 받아 load() 에서 합친다.
"""
from __future__ import annotations

import json
import os
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "private" / "work24"
API = "https://www.work24.go.kr/cm/openApi/call/wk/callOpenApiSvcInfo"
COMPANY_TYPES = {"10": "대기업", "20": "공기업", "30": "공공기관", "40": "중견기업", "50": "외국계기업"}
COLLECT = ["10", "40"]
PAGE_SIZE = 100
DELAY = 0.5            # 요청 사이 간격(초)


def call(service: str, **params) -> ET.Element:
    """API를 한 번 부른다. 인증키가 주소에 들어가므로 오류 메시지에 주소를 적지 않는다."""
    import requests
    key = os.getenv("WORK24_API_KEY", "").strip()
    if not key:
        raise SystemExit(".env 에 WORK24_API_KEY 가 없습니다.")
    for attempt in (1, 2, 3):
        try:
            res = requests.get(API + service + ".do", timeout=30, params={"authKey": key, "returnType": "XML", **params})
            break
        except requests.RequestException as e:
            if attempt == 3:
                raise SystemExit(f"고용24 연결 실패: {type(e).__name__}") from None
            time.sleep(2 * attempt)
    time.sleep(DELAY)
    if res.status_code != 200:
        raise SystemExit(f"고용24 응답 오류: HTTP {res.status_code}")
    try:
        root = ET.fromstring(res.content)
    except ET.ParseError:
        raise SystemExit("고용24 응답을 읽을 수 없습니다. 잠시 뒤 다시 시도하세요.") from None
    if error := root.findtext(".//error") or root.findtext(".//message"):
        raise SystemExit(f"고용24 오류: {error.replace(key, '***')}")
    return root


def fields(node: ET.Element) -> dict[str, str]:
    return {c.tag: (c.text or "").strip() for c in node if len(c) == 0}


def fetch_list(codes: list[str]) -> list[dict]:
    rows, page = {}, 1
    while True:
        root = call("210L21", callTp="L", startPage=page, display=PAGE_SIZE, coClcd="|".join(codes))
        batch = [fields(n) for n in root.iter("dhsOpenEmpInfo")]
        rows |= {r["empSeqno"]: r for r in batch if r.get("empSeqno")}
        if not batch or page * PAGE_SIZE >= int(root.findtext(".//total") or 0):
            return list(rows.values())
        page += 1


def fetch_detail(seq: str) -> dict:
    root = call("210D21", callTp="D", empSeqno=seq, empSelfintroOfferYn="N", empSelsOfferYn="N")
    return {**fields(root), "empSeqno": seq,
            "jobs": [fields(n) for n in root.iter("empJobsListInfo")],
            "recruits": [fields(n) for n in root.iter("empRecrListInfo")]}


def load(folder: Path = OUT) -> list[dict]:
    """모아 둔 공고를 하나로 합친다. 같은 공고는 나중에 받은 내용을 쓰고, 처음과 마지막에 받은 날짜를 적는다."""
    notices: dict[str, dict] = {}
    for path in sorted(folder.glob("raw_*.json")):
        day = path.stem.removeprefix("raw_")
        for n in json.loads(path.read_text(encoding="utf-8")):
            first = notices.get(n["empSeqno"], {}).get("first_seen", day)
            notices[n["empSeqno"]] = {**n, "first_seen": first, "last_seen": day}
    return list(notices.values())


def collect() -> None:
    listing = fetch_list(COLLECT)
    if not listing:
        raise SystemExit("받은 공고가 없습니다.")
    notices = []
    for i, row in enumerate(listing, 1):
        notices.append({**row, **fetch_detail(row["empSeqno"])})
        if i % 20 == 0:
            print(f"  {i}/{len(listing)}")
    before = {n["empSeqno"] for n in load()}
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"raw_{date.today():%Y%m%d}.json"
    path.write_text(json.dumps(notices, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"공고 {len(notices)}건 저장, 그중 처음 보는 공고 {sum(n['empSeqno'] not in before for n in notices)}건 → {path.relative_to(ROOT)}")
    stats()


def count() -> None:
    for code, name in COMPANY_TYPES.items():
        total = call("210L21", callTp="L", startPage=1, display=1, coClcd=code).findtext(".//total") or 0
        print(f"{name}: {total}건")


def stats() -> None:
    notices = load()
    if not notices:
        raise SystemExit("모아 둔 공고가 없습니다. python -m src.collect.work24 를 먼저 실행하세요.")
    recruits = [r for n in notices for r in n["recruits"]]
    career = Counter(r.get("empWantedCareerNm") or "미표기" for r in recruits)
    days = sorted({n["last_seen"] for n in notices} | {n["first_seen"] for n in notices})
    print(f"모은 공고 {len(notices)}건 ({days[0]}~{days[-1]}), 회사 {len({n.get('empBusiNm') for n in notices})}곳, 모집 직무 {len(recruits)}개")
    print("경력 구분:", ", ".join(f"{k} {v}" for k, v in career.most_common()))


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    commands = {(): collect, ("count",): count, ("stats",): stats}
    if tuple(sys.argv[1:]) not in commands:
        raise SystemExit(__doc__)
    commands[tuple(sys.argv[1:])]()
