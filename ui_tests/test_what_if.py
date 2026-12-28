"""«А что если?» считает на копии: настоящие данные, результаты и отчёт не меняются."""
from datetime import timedelta

import pytest
from streamlit.testing.v1 import AppTest

from ui import backend, panels


@pytest.fixture(scope="module")
def sample():
    return backend.load(backend.DEMO)


def test_same_values_give_the_same_answer(sample):
    table = sample.original.set_index("transaction_id")
    for tx_id in ["T000743", "T000800", "T000367", "T000277"]:
        t = table.loc[tx_id]
        assert backend.what_if(sample, tx_id, t["amount"], t["timestamp"]) == backend.verdict(sample.result, tx_id)


def test_trial_changes_only_the_copy(sample):
    before = sample.original.copy()
    scores = list(sample.result.tx["risk_score"])
    time = before.set_index("transaction_id").loc["T000744", "timestamp"]
    broken = backend.what_if(sample, "T000744", 100_000, time)       # счёт отправил дальше только пятую часть
    assert broken["score"] < 100 and "Цепочка" not in broken["schemes"]
    small = backend.what_if(sample, "T000743", 90_000, before.set_index("transaction_id").loc["T000743", "timestamp"])
    assert small["score"] == 0 and small["schemes"] == []            # цепочки ищем от 100 000 ₸
    late = before.set_index("transaction_id").loc["T000800", "timestamp"] + timedelta(hours=5)
    assert backend.what_if(sample, "T000800", 23_290, late)["schemes"] == []    # за пять часов можно долететь
    assert sample.original.equals(before) and list(sample.result.tx["risk_score"]) == scores


@pytest.mark.parametrize("amount", [10, 2_670, 23_290, 49_900, 464_900, 4_200_000, 4_758_123_456])
def test_slider_can_show_the_real_amount(amount):
    low, high, step = panels.amount_range(amount)
    assert 0 < low <= amount < high and (amount - low) % step == 0 and (high - low) % step == 0
    assert high >= 150_000 and (high - low) / step < 3500


def test_sliders_on_the_screen():
    app = AppTest.from_file("app.py", default_timeout=45).run()
    app.button[0].click().run()
    app.radio[0].set_value("case").run()
    assert not app.exception
    markup = lambda: "".join(h.proto.body for h in app.get("html"))
    assert "Проба, не настоящие данные" in markup() and "Двигайте ползунки" in markup()
    app.session_state["try_tx"] = "T000744"                          # нажали кнопку в деле на втором шаге
    app.run()
    pick = next(s for s in app.selectbox if s.label == "Перевод")
    assert pick.value == "T000744"
    amount = next(s for s in app.select_slider if s.label == "Сумма")
    assert amount.value == 464_900
    amount.set_value(100_900).run()
    assert not app.exception and "Если бы 100 900 ₸" in markup()
    csv_before = app.session_state.dataset.snapshot()["csv"]
    next(b for b in app.button if b.label == "Вернуть как было").click().run()
    assert not app.exception and "Двигайте ползунки" in markup()
    assert next(s for s in app.select_slider if s.label == "Сумма").value == 464_900
    assert app.session_state.dataset.snapshot()["csv"] == csv_before
