"""Примеры из docs/backend.md должны работать: по ним напарник пишет экран."""
import re

import pytest
from conftest import ROOT, table

from tracelite.api import analyse, case_frames, neighbours


@pytest.fixture(scope="module")
def space():
    """Все переменные и функции, которые получились после запуска примеров по порядку."""
    with pytest.MonkeyPatch.context() as monkeypatch:
        yield run_examples(monkeypatch)


def run_examples(monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("TRACE_AI_URL", "http://127.0.0.1:9")  # настоящую модель тесты не трогают
    monkeypatch.setenv("TRACE_AI_TIMEOUT", "0.2")
    text = (ROOT / "docs" / "backend.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)```", text, flags=re.S)
    space = {}
    for block in blocks:
        exec(block, space)
    assert len(blocks) >= 11
    return space


def test_examples_run(space):
    assert len(space["figure"].frames) == len(space["play"]["frames"]) + 1
    assert len(space["links"]) == 5 and len(space["groups"]) == 13 and space["quality"].found == 68
    assert space["answer"].source == "template" and space["dossier"].startswith(b"%PDF")
    assert space["frame"]["text"] == "11:52: ACC0158 отправил 476 000 ₸ на ACC0148"
    assert len(space["around"].data) == len(space["neighbours"](space["result"], "ACC0162")["edges"]) + 1


def test_source_is_yellow_in_play(space, main_analysis):
    """Источник может быть жертвой. Проверяем все шаги всех дел."""
    seen = 0
    for case in main_analysis.cases:
        play = case_frames(main_analysis, case["id"])
        for frame in space["play_figure"](play).frames:
            for node, color in zip(play["nodes"], frame.data[-1].marker.color):
                if node["role"] == "источник":
                    seen += 1
                    assert color in (space["YELLOW"], space["GREY"]), (case["id"], node["id"])
    assert seen > 100


def test_slider_shows_the_date_when_a_case_lasts_for_days(space, main_analysis):
    def labels(case_id):
        figure = space["play_figure"](case_frames(main_analysis, case_id))
        return [step.label for step in figure.layout.sliders[0].steps]

    assert labels("D07")[:2] == ["старт", "22.11 13:56"] and labels("D07")[-1] == "23.11 20:23"
    assert labels("D05")[1] == "11:52"


def test_file_without_cases_can_be_drawn(space):
    result = analyse(table([]))
    assert result.cases == []
    assert len(space["play_figure"](case_frames(result, None)).data) == 0
    assert len(space["graph_figure"](neighbours(result, "НЕТ")).data) == 0
