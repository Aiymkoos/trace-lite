import re
import pytest
from streamlit.testing.v1 import AppTest
from ui import backend


@pytest.fixture(scope="module")
def sample():
    return backend.load(backend.DEMO)


def test_backend_contract(sample):
    d = sample.snapshot()
    assert (len(d["operations"]), len(d["accounts"]), len(d["cases"])) == (1000, 205, 27)
    assert d["total"] == "52 570 190 ₸"
    by_id = {row["id"]: row for row in d["operations"]}
    assert (by_id["T000277"]["score"], by_id["T000743"]["score"]) == (45, 100)
    assert by_id["T000277"]["level"] == "средний"
    assert [c["score"] for c in d["cases"]] == sorted([c["score"] for c in d["cases"]], reverse=True)
    assert [c for c in d["cases"] if "T000743" in [t["id"] for t in c["rows"]]][0]["values"] == [
        476000, 464900, 444100, 426000, 405600]
    assert [c["roles"]["ACC0188"] for c in sorted(d["cases"], key=lambda c: c["start"])
            if c["id"] in d["linkers"]["ACC0188"]] == ["получатель", "отправитель", "участник круга"]


@pytest.mark.parametrize("raw", [b"", b"junk", b"1,2\n1,3", b"\x00\x00\x00"])
def test_bad_csv(raw):
    with pytest.raises(ValueError, match="[а-яА-Я]"):
        backend.load(raw)


def test_app():
    app = AppTest.from_file("app.py", default_timeout=45).run()
    assert not app.exception
    app.button[0].click().run()
    assert not app.exception
    assert app.session_state.dataset.summary["transactions"] == 1000
    for key in ["risks", "case", "quality", "data"]:
        app.radio[0].set_value(key).run()
        assert not app.exception


def account_box(app):
    return next(s for s in app.selectbox if s.label == "Счёт для подробного разбора")


def test_callbacks_and_downloads():
    app = AppTest.from_file("app.py", default_timeout=45).run()
    app.button[0].click().run()
    assert app.session_state.selected == "D05"
    app.session_state["pending"] = "case"
    app.run()
    assert not app.exception
    assert app.radio[0].value == "case"
    assert account_box(app).value == "ACC0148"
    app.radio[-1].set_value(2).run()
    assert not app.exception
    assert app.get("plotly_chart")
    next(b for b in app.button if b.label == "Подготовить досье").click().run()
    assert not app.exception
    assert app.session_state.pdf[-1].startswith(b"%PDF")
    next(b for b in app.button if b.label == "Пример с кошельками").click().run()
    assert not app.exception
    assert len(app.session_state.links) == 5
    app.session_state["focus_account"], app.session_state["focus_new"] = "ACC0188", True   # нажали на графе
    app.run()
    assert not app.exception and app.get("plotly_chart")
    assert account_box(app).value == "ACC0188"


def test_separate_results(sample):
    from ui import render
    s = render.sample()
    assert s["quality"]["found"] == 68 and s["quality"]["total"] == 80
    assert s["quality"]["false_alarms"] == 2
    assert len(s["cases"]) == 32
    assert all(sorted(r["order"] for r in c["rows"]) == [r["order"] for r in c["rows"]] for c in s["cases"])
    assert "</script" not in backend.safe_json({"file": "</script><script>alert(1)</script>"})
    single = backend.load(sample.original.head(1).to_csv(index=False).encode())
    assert not single.snapshot()["cases"]
    assert len(single.snapshot()["operations"]) == 1


@pytest.fixture
def choose(monkeypatch):
    """Человек выбрал файл. Второй кнопки нет: файл открывается сразу."""
    import io
    import streamlit as st
    box = {"file": None, "count": 0}

    def put(data, name="upload.csv"):
        box["count"] += 1
        box["file"] = io.BytesIO(data)
        box["file"].name, box["file"].file_id = name, str(box["count"])
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: box["file"])
    return put


def test_upload_recovery_and_new_session(choose, sample):
    app = AppTest.from_file("app.py", default_timeout=45).run()
    app.button[0].click().run()
    app.session_state.annotations = {"reviews": {"D05": {"status": "Проверено"}}}
    choose(b"")
    app.run()
    assert not app.exception and app.error
    assert app.session_state.annotations["reviews"] and app.session_state.revision == 1
    app.run()
    assert app.error and app.session_state.revision == 1        # ошибка не пропадает, пока не выбран другой файл
    choose(sample.original.head(1).to_csv(index=False).encode())
    app.run()
    assert not app.exception and not app.error
    assert app.session_state.annotations == {} and app.session_state.revision == 2
    page = "".join(h.proto.body for h in app.get("html"))
    assert "Переводов: 1," in page and "27 дел" not in page      # наверху числа новой выписки, а не прошлой
    assert any(b.label == "Смотреть переводы" for b in app.button)      # дел нет, но понятно, что делать дальше
    assert app.session_state.selected is None and app.session_state.pdf is None


def test_file_opens_at_once_from_the_first_screen(choose, sample):
    """Выбрали файл, и он открыт. Тот же файл сам второй раз не открывается и не стирает решения."""
    app = AppTest.from_file("app.py", default_timeout=45).run()
    assert "dataset" not in app.session_state
    choose(b"junk")
    app.run()
    assert not app.exception and app.error and "dataset" not in app.session_state
    choose(sample.original.to_csv(index=False).encode(), "my.csv")
    app.run()
    assert not app.exception and not app.error
    assert app.session_state.dataset.name == "my.csv" and app.session_state.revision == 1
    next(b for b in app.button if b.label == "Демо-данные").click().run()
    assert app.session_state.dataset.name == "transactions.csv" and app.session_state.revision == 2
    app.run()
    assert app.session_state.revision == 2


def test_skipped_rows_are_shown(choose, sample):
    """Файл с плохой строкой открывается, а номер строки и причина видны сразу."""
    lines = sample.original.head(30).to_csv(index=False).splitlines()
    lines[7] = lines[7].replace("2026-", "в прошлом году ", 1)
    app = AppTest.from_file("app.py", default_timeout=45).run()
    app.button[0].click().run()
    assert not app.warning
    choose("\n".join(lines).encode("utf-8"))
    app.run()
    assert not app.exception and not app.error
    assert app.session_state.dataset.summary["transactions"] == 29
    assert app.warning[0].value == "Пропущено строк с ошибками: 1. Остальные посчитаны: 29."
    [line] = [t.value for t in app.text if t.value.startswith("Строка 8 (")]
    assert "): не понятна дата «в прошлом году" in line
    sides = re.search(r", (ACC\d+) → (ACC\d+)\)", line).groups()
    gaps = app.session_state.dataset.result.gaps
    assert gaps and set(gaps) & set(sides)
    assert any("Оценка этих счетов может быть неточной" in m.value and all(a in m.value for a in gaps) for m in app.markdown)
    accounts = app.session_state.dataset.snapshot()["accounts"]
    assert {a for a in accounts if accounts[a]["gap"]} == set(gaps)   # пометка есть и на карточке счёта


def test_row_without_an_account_is_a_warning_about_everyone(choose, sample):
    """В строке нет отправителя: чью оценку считать неточной, неизвестно, и об этом сказано под выпиской."""
    lines = sample.original.head(30).to_csv(index=False).splitlines()
    cells = lines[7].split(",")
    lines[7] = ",".join([*cells[:2], "", *cells[3:]])
    app = AppTest.from_file("app.py", default_timeout=45).run()
    choose("\n".join(lines).encode("utf-8"))
    app.run()
    assert not app.exception and not app.error
    text = "В строке 8 не указан отправитель. Чей это перевод, неизвестно, поэтому неточной может быть оценка любого счёта."
    assert f"**{text}**" in [m.value for m in app.markdown] and app.session_state.dataset.result.warning == text


def test_template_is_labelled(monkeypatch):
    monkeypatch.setenv("TRACE_AI_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("TRACE_AI_TIMEOUT", "0.2")
    app = AppTest.from_file("app.py", default_timeout=45).run()
    app.button[0].click().run()
    app.radio[0].set_value("case").run()
    next(b for b in app.button if b.label == "Объясни этот счёт").click().run()
    assert not app.exception
    assert any(h.value == "Шаблон, без ИИ" for h in app.subheader)


def test_first_screen_and_navigation():
    app = AppTest.from_file("app.py", default_timeout=45).run()
    markup = "".join(h.proto.body for h in app.get("html"))
    # Одно слово в заголовке выделено цветом, поэтому сравниваем текст без тегов.
    assert "Куда ушли деньги?" in re.sub("<[^>]+>", "", markup)
    assert "Перетащите CSV сюда" in markup and "Выбрать файл" in markup
    assert "stAppDeployButton" in markup and "traceNav" in markup
    assert app.button[0].label == "Демо-данные"
    app.button[0].click().run()
    assert not app.exception
    assert "Куда ушли деньги?" not in re.sub("<[^>]+>", "", "".join(h.proto.body for h in app.get("html")))
    assert app.session_state["revision"] == 1


def test_tabs_explain_themselves_before_the_first_file():
    app = AppTest.from_file("app.py", default_timeout=45).run()
    assert not app.info
    app.radio[0].set_value("risks").run()
    assert "Раздел «Риски» откроется" in app.info[0].value
    next(b for b in app.button if b.label == "Демо-данные").click().run()
    app.run()      # проверка хранит и прошлый кадр, в браузере он исчезает сразу
    assert not app.exception and not app.info and app.session_state.view == "risks"


def test_site_window_is_light():
    """Окно сайта без Plotly и вшитых шрифтов: с ними каждая вкладка грузилась по 10 секунд."""
    from ui import render
    window = render.bundle()
    assert len(window) < 400_000 and "data:font" not in window
    assert "../../app/static/fonts/" in window


def test_component_only_restores_a_transfer_of_the_same_case(sample, monkeypatch):
    from types import SimpleNamespace
    from ui import component
    event = {"caseId": "D05", "view": "case", "txId": "T000748"}
    state = SimpleNamespace(dataset=sample, links=[], get=lambda key: event)
    monkeypatch.setattr(component.st, "session_state", state)
    component.receive("desk")
    assert (state.selected, state.selected_tx, state.wallet_mode) == ("D05", "T000748", False)
    event.update(txId="T000277", walletMode=True)
    component.receive("desk")
    assert state.selected_tx is None and not state.wallet_mode
    state.links, _ = backend.wallets(sample, backend.CRYPTO)
    wallet = state.links[0]
    event.update(caseId=wallet["case_id"], txId=wallet["crypto_tx_id"])
    component.receive("desk")
    assert state.selected_tx == wallet["crypto_tx_id"] and state.wallet_mode


def test_first_screen_network(sample, monkeypatch):
    from types import SimpleNamespace
    from ui import component
    page = sample.snapshot()
    data = backend.field(page)
    assert (data["count"], data["all"], len(data["cases"])) == (1000, 27, 27)
    rows = {c["id"]: [r["id"] for r in c["rows"]] for c in page["cases"]}
    points = {e[2] for c in data["cases"] for e in c["edges"]}
    assert len(points) == len({t for ids in rows.values() for t in ids})       # одна точка на перевод
    assert all(len(c["edges"]) == len(rows[c["id"]]) for c in data["cases"])
    assert all(0 <= i < len(c["nodes"]) for c in data["cases"] for e in c["edges"] for i in e[:2])
    state = {"field": {"caseId": "D09", "view": "case", "click": 7}, "dataset": sample}

    class State(dict):
        __getattr__, __setattr__ = dict.get, dict.__setitem__
    state = State(state)
    monkeypatch.setattr(component.st, "session_state", state)
    component.open_from_network()
    assert (state.selected, state.pending, state.jump["caseId"]) == ("D09", "case", "D09")
    state.field = {"caseId": "нет такого"}
    component.open_from_network()
    assert state.selected == "D09"
