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
