import json

import pytest
from openpyxl import load_workbook

from src.evaluate import human
from src.graph.build import OUTPUT
from src.graph.score import Graph

GRAPH = OUTPUT["예시"]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    jobs = [{**j, "업무": ["=1+1 업무"], "필수": ["자격"], "우대": [], "회사": "가상"} for j in human.json.loads((human.ROOT / "data/예시공고.json").read_text(encoding="utf-8"))]
    monkeypatch.setattr(human, "work24_jobs", lambda: jobs)
    monkeypatch.setattr(human, "OUTPUT", {"고용24": GRAPH})
    monkeypatch.setattr(human, "FOLDER", tmp_path / "채점")
    monkeypatch.setattr(human, "RESULT", tmp_path / "결과.json")
    monkeypatch.setattr(human, "ROOT", tmp_path)
    return tmp_path / "채점"


def fill(folder, name, judge):
    key = {r["번호"]: r for r in json.loads((folder / "정답.json").read_text(encoding="utf-8"))}
    book = load_workbook(folder / "채점표.xlsx")
    for row in book["채점"].iter_rows(min_row=2):
        row[6].value = judge(key[row[0].value])
    book.save(folder / f"채점표_{name}.xlsx")


def test_every_major_has_one_recommended_and_one_random_job():
    rows = human.pick(Graph.read(GRAPH))
    assert rows == human.pick(Graph.read(GRAPH)) and len(rows) == 60
    for major in {r["전공"] for r in rows}:
        a, b = [r for r in rows if r["전공"] == major]
        assert {a["종류"], b["종류"]} == {"추천", "무작위"} and a["직무"] != b["직무"]


def test_sheet_does_not_tell_which_is_recommended(folder):
    human.make()
    sheet = load_workbook(folder / "채점표.xlsx")["채점"]
    text = " ".join(str(c.value) for row in sheet.iter_rows() for c in row)
    assert "무작위" not in text and "추천" not in text and sheet["F2"].data_type == "s"
    with pytest.raises(SystemExit):                                   # 이미 만든 채점표를 덮어쓰지 않는다
        human.make()


def test_score(folder, capsys):
    human.make()
    for name in ("가", "나", "다"):
        fill(folder, name, lambda r: "맞다" if r["종류"] == "추천" else "아니다")
    human.score()
    result = json.loads(human.RESULT.read_text(encoding="utf-8"))
    assert result["평균 점수 차이 (추천 - 무작위)"] == 1 and result["우연을 뺀 일치도 (Fleiss kappa)"] == 1
    assert "확실히 낫습니다" in capsys.readouterr().out and "가" not in result


def test_no_difference_is_told_and_two_graders_are_not_saved(folder, capsys):
    human.make()
    for name in ("가", "나"):
        fill(folder, name, lambda r: ("맞다", "애매하다", "아니다")[r["번호"] % 3])
    human.score()
    assert "확실히 말할 수 없습니다" in capsys.readouterr().out and not human.RESULT.exists()


def test_empty_cell_stops(folder):
    human.make()
    fill(folder, "가", lambda r: None if r["번호"] == 3 else "맞다")
    with pytest.raises(SystemExit, match="1개"):
        human.score()
