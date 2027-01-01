import dataclasses
import re
import warnings

import pandas as pd
import pytest
from conftest import table, tx

from tracelite.api import Answer, account_csv, account_pdf, analyse, case_pdf, explain, load_csv
from tracelite.bonus.assistant import ModelError
from tracelite.bonus.report import OPERATIONS_TITLE, main_reasons, node_color, score_origin
from tracelite.bonus.sheet import TABLE_SIZE, Sheet, cell_lines, split_lines, text_width


def pages(pdf):
    assert pdf.startswith(b"%PDF") and pdf.rstrip().endswith(b"%%EOF")
    return len(re.findall(rb"/Type /Page\b", pdf))


@pytest.fixture(autouse=True)
def missing_letters_are_errors():
    """matplotlib только предупреждает, если в шрифте нет буквы или ₸, а нам это важно."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        yield


@pytest.mark.parametrize("account", ["ACC0162", "ACC0188", "ACC0109", "ACC0089", "ACC0008"])
def test_account_pdf(main_analysis, account):
    assert pages(account_pdf(main_analysis, account)) >= 1


def test_pdf_says_that_the_score_is_not_exact(main_analysis, monkeypatch):
    """Счёт из пропущенной строки: предупреждение есть и в PDF счёта, и в PDF дела, где он участвует."""
    gaps = {"ACC0162": "Пропущена строка 749 с переводом этого счёта. Оценка может быть неточной."}
    written = []
    text = Sheet.text
    monkeypatch.setattr(Sheet, "text", lambda self, line, *args, **more: written.append(line) or text(self, line, *args, **more))
    warning = "В строке 387 не указан отправитель. Чей это перевод, неизвестно, поэтому неточной может быть оценка любого счёта."
    unsure = dataclasses.replace(main_analysis, gaps=gaps, warning=warning)
    account_pdf(unsure, "ACC0162")
    assert gaps["ACC0162"] in written and warning in written
    written.clear()
    case_pdf(unsure, "D05")
    assert any("ACC0162" in line and "неточн" in line for line in written) and warning in written, written
    written.clear()
    account_pdf(main_analysis, "ACC0162")
    case_pdf(main_analysis, "D05")
    assert not any("неточн" in line for line in written)


def test_every_kind_of_case_has_a_pdf(main_analysis):
    first = {case["kind"]: case["id"] for case in reversed(main_analysis.cases)}
    assert len(first) == 7
    for case_id in first.values():
        assert pages(case_pdf(main_analysis, case_id)) in (1, 2)


@pytest.fixture
def printed(monkeypatch):
    """Все строки, которые попали на бумагу, по порядку. Сам файл не собираем: это самое долгое."""
    lines, put = [], Sheet.put

    def remember(self, x, y, text, *args, **kwargs):
        lines.append(str(text))
        put(self, x, y, text, *args, **kwargs)

    monkeypatch.setattr(Sheet, "put", remember)
    monkeypatch.setattr(Sheet, "to_pdf", lambda self: self.pages)
    return lines


def no_model(messages):
    raise ModelError("ИИ не запущен.")


def test_reason_in_a_case_is_about_this_case(main_analysis, printed):
    """D11 это ночная серия, а раньше там писали про круг и про счёт-сборщик."""
    case_pdf(main_analysis, "D11")
    text = " ".join(printed).replace("\u00a0", " ")
    assert ("Отправил ночью подряд 5 переводов разным людям на 502 300 ₸. Оценка из дела D10. "
            "+5 за участие в нескольких делах") in text
    assert "Получил ночью 72 200 ₸. Оценка из дела D08" in text
    assert "круга" not in text and "сборщик" not in text


def test_chain_is_the_first_reason_of_the_whole_case(main_analysis):
    """Минуты и проценты у звеньев разные, но схема у них общая, и она стоит первой."""
    for case in main_analysis.cases:
        if case["kind"] == "Цепочка":
            tx = main_analysis.tx[main_analysis.tx["transaction_id"].isin(case["tx_ids"])]
            assert main_reasons(tx)[0] == f"Звено цепочки из {len(tx)} переводов", main_reasons(tx)


def test_every_case_explains_its_accounts(main_analysis):
    """Во всех 112 строках причина про это дело, а чужая оценка подписана номером дела."""
    words = {"Цепочка": "цепочке", "Круг": "круга", "Сборщик": "собр|сборщик", "Под порог": "чуть ниже",
             "Ночная серия": "ночью", "Два города": "Перевод T|этот перевод", "Необычная сумма": "Перевод T|этот перевод"}
    accounts = main_analysis.accounts.set_index("account")
    for case in main_analysis.cases:
        assert set(case["reasons"]) == set(case["points"]) == set(case["accounts"])
        for account in case["accounts"]:
            assert re.search(words[case["kind"]], case["reasons"][account], re.IGNORECASE), case["reasons"][account]
            score, extra = accounts.loc[account, ["score", "extra"]]
            origin = score_origin(main_analysis, case, account, score, extra)
            source = re.search(r"из дела (D\d+)", origin)
            if source:
                assert main_analysis.case(source[1])["points"][account] == score - extra
            else:
                assert score - extra in (0, case["points"][account]) or "за другие переводы" in origin
            assert (f"+{extra} за участие" in origin) == (extra > 0)


def test_every_transaction_has_a_reason(main_analysis, printed):
    account_pdf(main_analysis, "ACC0162")
    text = " ".join(printed)
    assert "Главная причина" in printed and text.count("Звено цепочки из 5 переводов: за ") == 2, text


def test_partial_reason_says_how_many(main_analysis, printed):
    case_pdf(main_analysis, "D12")
    assert "4 из 5 переводов: Сумма в 5,5 раза выше обычной для этого счёта" in printed


def test_answer_about_another_account_is_refused(main_analysis, printed):
    with pytest.raises(ValueError, match="ACC0109"):
        case_pdf(main_analysis, "D05", (), explain(main_analysis, "ACC0109", no_model))
    with pytest.raises(ValueError, match="D05"):
        case_pdf(main_analysis, "D05", (), Answer("текст", "template", "Шаблон, без ИИ"))
    case_pdf(main_analysis, "D05", (), explain(main_analysis, "ACC0162", no_model))
    assert "Справка о счёте ACC0162" in printed and OPERATIONS_TITLE in printed
    text = " ".join(printed).replace("\u00a0", " ")
    assert "T000744, 24 ноября 2026, 12:14: ACC0148 отправил 464 900 ₸ на ACC0162; оценка 100" in text


def test_sums_are_never_torn():
    """В D12 сумма рвалась так: «всего 498» и на новой строке «600 ₸»."""
    text = "Отправил 5 переводов чуть ниже 100 000 ₸, всего 498 600 ₸"
    for width in range(10, 60):
        lines = split_lines(text, width / 10, 10)
        assert " ".join(lines).replace("\u00a0", " ") == text
        assert sum(line.count("498\u00a0600\u00a0₸") for line in lines) == 1


def test_long_account_number_stays_in_its_column(printed):
    long = "KZ86125KZT5004100100"
    result = analyse(table([tx("X1", "10 12:00", long, "MMMMMMMMMMWWWWWWWWWW", 10_000)]))
    assert len(account_pdf(result, long)) == 1  # одна страница
    for name in (long, "MMMMMMMMMMWWWWWWWWWW"):
        lines = cell_lines(f"→ {name}", 1.3)
        assert "".join(lines).replace(" ", "") == f"→{name}"
        assert all(text_width(line) * TABLE_SIZE / 72 <= 1.2 for line in lines)
    # Раньше вместо получателя в таблице стояло многоточие.
    assert "→MMMMMMMMMMWWWWWWWWWW" in "".join(printed).replace(" ", "") and "…" not in "".join(printed[-20:])


def test_invisible_signs_in_an_account_number(main_df):
    """Метка BOM внутри номера раньше роняла отчёт."""
    one = main_df.head(1).assign(sender_account="\ufeffACC\u200b1", receiver_account="ACC\u00ad2")
    loaded = load_csv(one.to_csv(index=False).encode("utf-8"))
    assert loaded.ok and loaded.df[["sender_account", "receiver_account"]].values.tolist() == [["ACC1", "ACC2"]]
    assert pages(account_pdf(analyse(loaded.df), "ACC1")) == 1


def test_source_is_never_red():
    node = {"role": "источник", "level": "высокий"}
    assert node_color(node) != node_color(node | {"role": "посредник"})


def test_long_table_goes_to_next_pages():
    rows = [tx(f"L{i}", f"{1 + i % 28} 1{i % 10}:{i % 60:02d}", "S", f"R{i % 7}", 10_000) for i in range(150)]
    assert pages(account_pdf(analyse(table(rows)), "S")) >= 4


def test_strange_account_name():
    """Знак $ matplotlib принимает за формулу, длинное имя не должно ломать таблицу."""
    rows = [tx("X1", "10 12:00", "$a_{$", "Очень длинное имя счёта " * 5, 10_000)]
    result = analyse(table(rows))
    for account in ("$a_{$", rows[0]["receiver_account"]):
        assert pages(account_pdf(result, account)) == 1


def test_csv(main_analysis):
    data = account_csv(main_analysis, "ACC0188")
    assert data.startswith(b"\xef\xbb\xbf")
    lines = data.decode("utf-8-sig").splitlines()
    assert lines[0].startswith("Операция;Время;Отправитель;Получатель;Сумма") and len(lines) == 1 + 21


def test_csv_does_not_run_formulas():
    rows = pd.DataFrame([tx("=1+1", "10 12:00", "@A", "B", 1234.5)])
    text = account_csv(analyse(rows), "@A").decode("utf-8-sig")
    assert "'=1+1;" in text and "'@A;" in text and ";1234,5;" in text


def test_unknown_account_and_case(main_analysis):
    with pytest.raises(ValueError, match="НЕТ"):
        account_pdf(main_analysis, "НЕТ")
    with pytest.raises(ValueError, match="НЕТ"):
        case_pdf(main_analysis, "НЕТ")
