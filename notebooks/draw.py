"""노트북의 그림(SVG). 설치할 것이 없고, 보는 컴퓨터의 한글 글꼴을 쓴다."""
from __future__ import annotations

from html import escape

from IPython.display import SVG

from src.graph.score import Graph, match
from src.skills.dictionary import korean

INK, SOFT, MAIN, HALF = "#1c2430", "#5d6876", "#1f5fa8", "#d9822b"
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Malgun Gothic', 'Noto Sans KR', sans-serif"


def _text(x, y, s, size=13, color=INK, anchor="start", weight=400) -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}">{escape(s)}</text>'


def _line(x1, y1, x2, y2, color, dash="") -> str:
    m = (x1 + x2) / 2
    return f'<path d="M{x1},{y1} C{m},{y1} {m},{y2} {x2},{y2}" fill="none" stroke="{color}" stroke-width="1.6" opacity=".6" stroke-dasharray="{dash}"/>'


def _svg(width, height, parts) -> SVG:
    return SVG(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" font-family="{FONT}">'
               f'<rect width="{width}" height="{height}" fill="#fff"/>{"".join(parts)}</svg>')


def connection(graph: Graph, major: str, top: int = 3, shown: int = 4) -> SVG:
    """전공 하나의 과목 → 역량 → 1~3위 직무."""
    jobs = graph.rank_jobs(major)[:top]
    skills = list(dict.fromkeys(by for r in jobs for by in r["matched"].values()))
    rows, courses, y = [], [], 78
    for s in skills:
        via = graph.majors[major][s]
        names = via[:shown] + ([f"외 {len(via) - shown}과목"] if len(via) > shown else [])
        ys = [y + 24 * i for i in range(len(names))]
        mid = sum(ys) / len(ys)
        rows.append((s, mid, len(via)))
        courses += [(n, cy, mid) for n, cy in zip(names, ys)]
        y = max(ys[-1] + 40, mid + 52)
    height = max(y, 78 + 80 * len(jobs))
    at = {s: mid for s, mid, _ in rows}
    gap = (height - 78) / len(jobs)
    out = [_text(230, 40, "과목", 13, SOFT, "end"), _text(400, 40, "역량", 13, SOFT, "middle"), _text(640, 40, "신입 직무", 13, SOFT)]
    out += [_line(238, cy, 340, mid, MAIN) for _, cy, mid in courses]
    for i, r in enumerate(jobs):
        jy = 78 + gap * (i + .5) - 12
        exact = {by for s, by in r["matched"].items() if s == by}
        out += [_line(460, at[by], 630, jy, MAIN if by in exact else HALF, "" if by in exact else "5 4") for by in dict.fromkeys(r["matched"].values())]
        out += [_text(640, jy + 1, f"{i + 1}. {r['job']['role']}", 14, INK, weight=600), _text(640, jy + 20, f"겹치는 정도 {r['score']:.2f}", 12, SOFT)]
    out += [_text(230, cy + 4, n, 13, SOFT if n.startswith("외 ") else INK, "end") for n, cy, _ in courses]
    for s, mid, n in rows:
        out += [f'<rect x="340" y="{mid - 17}" width="120" height="34" rx="8" fill="#eaf1f9" stroke="{MAIN}"/>', _text(400, mid + 5, korean(s), 13, MAIN, "middle", 600)]
    return _svg(840, height, out)


def neo4j(rows: list[dict]) -> SVG:
    """Neo4j에서 꺼낸 관계(시작·관계·끝)를 원과 화살표로. 전공은 왼쪽, 역량은 가운데, 직무는 오른쪽."""
    fill = {"Major": "#4c8eda", "Skill": "#f2a541", "Job": "#5bb98c"}
    kind = {(r[f"{end} 종류"], r[end]): r[f"{end} 종류"] for r in rows for end in ("시작", "끝")}
    narrow = {("Skill", r["시작"]) for r in rows if r["관계"] == "PART_OF"}          # 상위 역량으로 이어지는 역량은 직무 쪽에
    columns: dict[int, list] = {90: [], 400: [], 640: [], 890: []}
    for n, k in kind.items():
        columns[90 if k == "Major" else 890 if k == "Job" else 640 if n in narrow else 400].append(n)
    height = 100 + 105 * max(map(len, columns.values()))
    def place(x, i, n):                                  # 640 열은 위아래로 벌려, 지나가는 선을 가리지 않게 한다
        return .13 + .74 * i / (n - 1) if x == 640 and n > 1 else (i + .5) / n
    at = {n: (x, 60 + (height - 60) * place(x, i, len(found))) for x, found in columns.items() for i, n in enumerate(found)}
    out = [f'<defs><marker id="to" viewBox="0 0 8 8" refX="8" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="{SOFT}"/></marker></defs>']
    for i, (k, name) in enumerate((("Major", "Major (전공)"), ("Skill", "Skill (역량)"), ("Job", "Job (직무)"))):
        out += [f'<circle cx="{40 + 140 * i}" cy="26" r="8" fill="{fill[k]}"/>', _text(54 + 140 * i, 31, name, 13, SOFT)]
    labels = []
    for r in rows:
        (x1, y1), (x2, y2) = at[r["시작 종류"], r["시작"]], at[r["끝 종류"], r["끝"]]
        far = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** .5
        ux, uy = (x2 - x1) / far, (y2 - y1) / far
        out.append(f'<line x1="{x1 + 40 * ux:.1f}" y1="{y1 + 40 * uy:.1f}" x2="{x2 - 42 * ux:.1f}" y2="{y2 - 42 * uy:.1f}" stroke="#a5abb6" stroke-width="1.6" marker-end="url(#to)"/>')
        t = .3 if far > 200 else .5                                                    # 선이 모이는 가운데를 피해 시작 쪽에 이름을 쓴다
        x, y, w = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, 7.4 * len(r["관계"]) + 6
        labels += [f'<rect x="{x - w / 2:.1f}" y="{y - 8:.1f}" width="{w:.1f}" height="16" fill="#fff"/>', _text(round(x, 1), round(y + 4, 1), r["관계"], 11, SOFT, "middle")]
    out += labels
    for n, (x, y) in at.items():
        out.append(f'<circle cx="{x}" cy="{y:.1f}" r="40" fill="{fill[n[0]]}"/>')
        words = n[1].split() if len(n[1]) > 6 else [n[1]]
        out += [_text(x, round(y + 5 + 15 * (i - (len(words) - 1) / 2), 1), w, 12, "#fff" if n[0] != "Skill" else INK, "middle", 600) for i, w in enumerate(words)]
    return _svg(980, round(height), out)


def answers(groups: dict[str, dict[str, float]]) -> SVG:
    """채점 결과를 100% 막대로."""
    color = {"맞다": (MAIN, "#fff"), "애매하다": ("#b9cde4", INK), "아니다": ("#e3e6ea", INK)}
    out, x = [], 230
    for name, (fill, _) in color.items():
        out += [f'<rect x="{x}" y="14" width="13" height="13" rx="3" fill="{fill}"/>', _text(x + 19, 25, name, 13, SOFT)]
        x += 95
    for i, (group, part) in enumerate(groups.items()):
        x, y = 230, 44 + 46 * i
        out.append(_text(218, y + 20, group, 13, INK, "end"))
        for name, (fill, ink) in color.items():
            w = 560 * part[name]
            out.append(f'<rect x="{x:.1f}" y="{y}" width="{max(0, w - 2):.1f}" height="30" fill="{fill}"/>')
            if w > 34:
                out.append(_text(x + w / 2, y + 20, f"{part[name]:.0%}", 13, ink, "middle", 600))
            x += w
    return _svg(820, 50 + 46 * len(groups), out)
