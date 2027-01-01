"""Граф соседей: цвет по риску и читаемые подписи. Длительность дела словами."""
import os
import re
from datetime import datetime, timedelta

import pytest
from streamlit.testing.v1 import AppTest

from ui import backend, panels

os.environ["TRACE_AI_URL"] = "http://127.0.0.1:9"   # тесты не должны загружать настоящую модель в память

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
    assert shown["D07"] == "1 д 6 ч" and shown["D08"] == "1 д 6 ч" and shown["D05"] == "1 ч 21 мин"


def test_time_in_the_header_is_the_same_as_in_the_reason(result):
    """Раньше в шапке D05 было 1 ч 20 мин, а в причине 81 минута: одно считали с секундами, другое без."""
    for case in result.cases:
        if case["kind"] == "Цепочка":
            total = backend.duration(case["started_at"], case["finished_at"]).replace("ч", "час").replace("мин", "минут")
            last = result.tx.set_index("transaction_id").loc[case["steps"][-1]["tx_id"], "reasons"][0]
            assert re.findall(r"\d+", total) == re.findall(r"\d+", last.split("за ")[1]), (total, last)


def open_case():
    app = AppTest.from_file("app.py", default_timeout=45).run()
    app.button[0].click().run()
    app.radio[0].set_value("case").run()
    assert not app.exception
    return app


def press(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


def fake(calls, source="model", note="Тема вопроса: куда деньги."):
    def answer(result, account, question=""):
        calls.append((account, question))
        return backend.api.Answer("Ответ ИИ.", source, "Подпись ответа", note, account, [])
    return answer


def test_question_goes_to_ask_and_the_topic_is_visible(monkeypatch):
    calls = []
    monkeypatch.setattr(panels.api, "ask", fake(calls))
    app = open_case()
    assert app.radio[-1].value == 1 and app.get("plotly_chart")     # граф на 1 переход виден сразу
    press(app, "Спросить")
    assert not calls and any("Напишите вопрос" in i.value for i in app.info)
    app.text_input[0].set_value("Куда ушли деньги?")
    press(app, "Спросить")
    assert calls == [("ACC0148", "Куда ушли деньги?")]
    assert any(c.value == "Ответ о счёте ACC0148. Тема вопроса: куда деньги." for c in app.caption)


def test_hidden_personal_data_is_told_next_to_the_answer():
    """Спрашиваем по-настоящему, только ИИ выключен: что скрыто, видно и тогда."""
    app = open_case()
    assert any("ИИ видит только слова из словаря" in c.value for c in app.caption)
    app.text_input[0].set_value("Чем живёт Айгерим Серикова, 8 777 123 45 67?")
    press(app, "Спросить")
    assert any("До отправки в ИИ скрыто: имя, телефон." in c.value for c in app.caption)


def test_wrong_topic_is_corrected_without_ai(monkeypatch):
    calls = []
    monkeypatch.setattr(panels.api, "ask", fake(calls))
    app = open_case()
    assert not any("Выберите тему" in s.label for s in app.selectbox)   # пока ничего не спросили, выбирать нечего
    app.text_input[0].set_value("что с ним было ночью")
    press(app, "Спросить")
    next(s for s in app.selectbox if "Выберите тему" in s.label).select("Ночь").run()
    assert not app.exception and len(calls) == 1
    assert any("Ночью" in t.value for t in app.text) and any(c.value == "Ответ о счёте ACC0148. Тема вопроса: ночь." for c in app.caption)


def test_ready_questions_do_not_need_ai(monkeypatch):
    monkeypatch.setattr(panels.api, "ask", None)
    monkeypatch.setattr(panels.api, "explain", None)
    app = open_case()
    pills = app.get("button_group")[0]
    assert len(pills.options) == len(backend.api.READY_QUESTIONS)
    for question, topic in backend.api.READY_QUESTIONS.items():
        app.get("button_group")[0].set_value([question]).run()
        assert not app.exception
        assert any(c.value == f"Ответ о счёте ACC0148. Тема вопроса: {topic}." for c in app.caption), question
        assert app.session_state.answer.account == "ACC0148"


def test_model_answer_is_kept_and_template_is_not(monkeypatch):
    for source, times in (("model", 1), ("template", 2)):
        calls = []
        monkeypatch.setattr(panels.api, "explain", fake(calls, source))
        app = open_case()
        press(app, "Объясни этот счёт")
        press(app, "Объясни этот счёт")
        assert len(calls) == times, source


@pytest.mark.parametrize("case_id, account", [("D05", "ACC0148"), ("D07", "ACC0089"), ("D10", "ACC0188")])
def test_case_opens_with_its_riskiest_account(result, case_id, account):
    app = open_case()
    app.session_state["selected"] = case_id
    app.run()
    shown = next(s for s in app.selectbox if s.label == "Счёт для подробного разбора").value
    points = result.case(case_id)["points"]
    assert shown == account and points[shown] == max(points.values())


def test_group_graph_shows_every_account_of_the_group(result):
    for group in backend.api.account_groups(result):
        account = group["top_account"]
        found, network = panels.group_network(result, account)
        assert found["group_id"] == group["group_id"]
        assert sorted(n["id"] for n in network["nodes"]) == sorted(group["accounts"])
        inside = result.tx.sender_account.isin(group["accounts"]) & result.tx.receiver_account.isin(group["accounts"])
        assert sum(e["count"] for e in network["edges"]) == inside.sum()
    assert panels.group_network(result, account)[1] == network      # рисунок одинаковый при каждом запуске
    assert panels.group_network(result, "ACC0109") == (None, None)  # магазин


def test_group_is_on_the_screen():
    app = open_case()
    app.radio[-1].set_value("group").run()
    assert not app.exception and app.get("plotly_chart")
    assert any(m.value.startswith("**Группа ") and "D05" in m.value for m in app.markdown)
    assert any("не значит «сообщники»" in c.value for c in app.caption)
