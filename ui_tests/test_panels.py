"""Граф соседей: цвет по риску и читаемые подписи. Длительность дела словами."""
from datetime import datetime, timedelta

import pytest
from streamlit.testing.v1 import AppTest

from ui import backend, panels

RED, YELLOW = panels.GROUPS["высокий"][1], panels.GROUPS["средний"][1]


@pytest.fixture(scope="module")
def result():
    return backend.load(backend.DEMO).result


def drawn(result, account, depth):
    """Что нарисовано у каждого счёта: цвет, подпись и обводка."""
    network = backend.api.neighbours(result, account, depth)
    figure = panels.neighbour_figure(network, account)
    found = {}
    for trace in figure.data:
        if trace.mode == "markers+text":
            for i, x in enumerate(trace.x):
                node = next(n for n in network["nodes"] if (n["x"], n["y"]) == (x, trace.y[i]))
                found[node["id"]] = dict(node=node, color=trace.marker.color, text=trace.text[i],
                                         outline=trace.marker.line.width[i], hover=trace.hovertext[i])
    return network, figure, found


@pytest.mark.parametrize("account", ["ACC0188", "ACC0158", "ACC0162", "ACC0109"])
@pytest.mark.parametrize("depth", [1, 2])
def test_color_shows_risk_and_source_is_never_red(result, account, depth):
    network, _, found = drawn(result, account, depth)
    assert set(found) == {n["id"] for n in network["nodes"]}
    for item in found.values():
        node = item["node"]
        if node["role"] == "источник":
            assert item["color"] == YELLOW
        else:
            assert item["color"] == panels.GROUPS[node["level"]][1]
        assert (item["color"] == RED) == (node["level"] == "высокий" and node["role"] != "источник")


def test_graph_of_acc0188_has_all_three_colors(result):
    _, figure, found = drawn(result, "ACC0188", 2)
    assert len({item["color"] for item in found.values()}) == 3
    assert {t.name for t in figure.data} == {"Обычный перевод", "Перевод с высоким риском", "Низкий риск",
                                              "Средний риск или источник", "Высокий риск"}


def test_labels_only_for_near_and_risky_accounts(result):
    network, _, found = drawn(result, "ACC0158", 2)
    near = {"ACC0158"} | {n for e in network["edges"] if "ACC0158" in (e["source"], e["target"])
                          for n in (e["source"], e["target"])}
    risky = {n["id"] for n in network["nodes"] if n["level"] == "высокий" and n["role"] != "источник"}
    assert {name for name, item in found.items() if item["text"]} == near | risky
    assert len(near | risky) < len(found) / 2           # было 40 подписей, и они налезали друг на друга
    assert all(name in item["hover"] for name, item in found.items())   # номер любого счёта виден при наведении
    assert [name for name, item in found.items() if item["outline"] == 3] == ["ACC0158"]


def overlaps(network, places):
    unit = panels.RADIUS / max(max(abs(n["x"]), abs(n["y"])) for n in network["nodes"])
    boxes = [panels.label_box(n["x"] * unit, n["y"] * unit, places[n["id"]])
             for n in network["nodes"] if n["id"] in places]
    return sum(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
               for i, a in enumerate(boxes) for b in boxes[i + 1:])


@pytest.mark.parametrize("account", ["ACC0188", "ACC0158", "ACC0126", "ACC0001"])
def test_labels_do_not_overlap(result, account):
    network, _, found = drawn(result, account, 2)
    named = {name for name, item in found.items() if item["text"]}
    places = panels.label_places(network["nodes"], named)
    assert set(places) == named and overlaps(network, places) == 0


def test_risky_arrows_are_separate_and_thicker(result):
    network, figure, _ = drawn(result, "ACC0188", 2)
    lines = {t.name: t for t in figure.data if t.mode == "lines+markers"}
    risky = sum(e["max_score"] >= 70 for e in network["edges"])
    assert len(lines["Перевод с высоким риском"].x) == 3 * risky
    assert len(lines["Обычный перевод"].x) == 3 * (len(network["edges"]) - risky)
    assert lines["Перевод с высоким риском"].line.width > lines["Обычный перевод"].line.width


def test_unknown_account_gives_an_empty_picture(result):
    assert not panels.neighbour_figure(backend.api.neighbours(result, "НЕТ", 1), "НЕТ").data


@pytest.mark.parametrize("seconds, text", [
    (0, "Одна операция"), (45, "45 с"), (60, "1 мин"), (47 * 60 + 9, "47 мин"), (3600, "1 ч"), (4847, "1 ч 20 мин"),
    (86399, "23 ч 59 мин"), (86400, "1 д"), (109620, "1 д 6 ч"), (3 * 86400 + 59, "3 д")])
def test_duration_in_words(seconds, text):
    start = datetime(2026, 11, 22, 13, 56)
    assert backend.duration(start, start + timedelta(seconds=seconds)) == text


def test_durations_of_long_cases_on_the_screen(result):
    shown = {c["id"]: backend.duration(c["started_at"], c["finished_at"]) for c in result.cases}
    assert shown["D07"] == "1 д 6 ч" and shown["D08"] == "1 д 6 ч" and shown["D05"] == "1 ч 20 мин"


def test_question_goes_to_ask_and_the_topic_is_visible(monkeypatch):
    calls = []

    def fake_ask(result, account, question):
        calls.append((account, question))
        return backend.api.Answer("Деньги ушли на ACC0148.", "model", "Тему вопроса определил ИИ",
                                  "Тема вопроса: куда деньги.", account, [])

    monkeypatch.setattr(panels.api, "ask", fake_ask)
    app = AppTest.from_file("app.py", default_timeout=45).run()
    app.button[0].click().run()
    app.radio[0].set_value("case").run()
    assert app.radio[-1].value == 1 and app.get("plotly_chart")     # граф на 1 переход виден сразу
    next(b for b in app.button if b.label == "Спросить").click().run()
    assert not calls and any("Напишите вопрос" in i.value for i in app.info)
    app.text_input[0].set_value("Куда ушли деньги?")
    next(b for b in app.button if b.label == "Спросить").click().run()
    assert not app.exception and calls == [("ACC0158", "Куда ушли деньги?")]
    assert any(c.value == "Тема вопроса: куда деньги." for c in app.caption)
