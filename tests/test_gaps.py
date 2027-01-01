"""Пропущенная строка рвёт схему. Каждый счёт, у которого из-за этого изменилась оценка, должен быть помечен."""
import random

import pytest
from conftest import DATA, tx
from test_rules import chain

from tracelite.api import analyse, load_csv
from tracelite.gaps import Transfer, find_gaps

LINES = (DATA / "transactions.csv").read_text(encoding="utf-8-sig").splitlines()


def spoil(line, how):
    cells = line.split(",")
    if how == "запятая":
        return ",".join([cells[0] + cells[1], *cells[2:]])   # одна запятая пропала, и все ячейки сдвинуты
    place, text = {"сумма": (4, "много"), "дата": (1, "вчера"), "возраст": (7, "давно"), "отправитель": (2, ""), "получатель": (3, "")}[how]
    cells[place] = text
    return ",".join(cells)


def check(main_analysis, broken):
    """broken: {номер строки: что испортить}. Возвращает пометки."""
    lines = [spoil(line, broken[i]) if i in broken else line for i, line in enumerate(LINES)]
    loaded = load_csv("\n".join(lines).encode("utf-8"))
    assert loaded.ok and len(loaded.skipped) == len(broken)
    before, after = (result.accounts.set_index("account")["score"] for result in (main_analysis, analyse(loaded.df)))
    changed = {account for account in after.index if after[account] != before[account]}
    if any(how in ("отправитель", "получатель") for how in broken.values()):
        assert loaded.warning   # чей счёт пометить, неизвестно, поэтому предупреждение общее
    else:
        assert changed <= set(loaded.gaps), f"без пометки {changed - set(loaded.gaps)}, испорчены {broken}"
        assert not loaded.warning
    return loaded.gaps


@pytest.mark.parametrize("how", ["сумма", "дата", "возраст", "запятая", "отправитель", "получатель"])
def test_any_row_of_any_scheme(main_analysis, how):
    """По очереди портим каждую десятую операцию из дел."""
    rows = [i + 1 for i, cases in enumerate(main_analysis.tx["case_ids"]) if cases]
    for row in rows[::10]:
        assert len(check(main_analysis, {row: how})) < 25   # помечать полфайла из-за одной строки нельзя


@pytest.mark.parametrize("seed", range(8))
def test_many_bad_rows_at_once(main_analysis, seed):
    chance = random.Random(seed)
    rows = chance.sample(range(1, len(LINES)), chance.choice([5, 20, 50, 150]))
    check(main_analysis, {row: chance.choice(["сумма", "дата", "возраст", "запятая"]) for row in rows})


@pytest.mark.parametrize("how, line, account, before, after", [
    ("отправитель", 387, "ACC0069", 75, 48), ("отправитель", 725, "ACC0024", 48, 0), ("отправитель", 528, "ACC0029", 20, 0)])
def test_row_without_an_account(main_analysis, how, line, account, before, after):
    """Чья это строка, не узнать, а оценка чужого на вид счёта упала. Номера строки и стороны хватит, чтобы исправить файл."""
    loaded = load_csv("\n".join(spoil(text, how) if i == line - 1 else text for i, text in enumerate(LINES)).encode("utf-8"))
    result = analyse(loaded.df, loaded.gaps, loaded.warning)
    scores = [found.accounts.set_index("account").loc[account, "score"] for found in (main_analysis, result)]
    assert scores == [before, after] and account not in loaded.gaps
    assert result.warning == loaded.warning == (f"В строке {line} не указан {how}. Чей это перевод, неизвестно, "
                                                "поэтому неточной может быть оценка любого счёта.")
    assert main_analysis.warning == ""


def test_two_rows_without_an_account_are_not_one_person():
    """Пустой получатель одной строки и пустой отправитель другой не складываются в цепочку."""
    rows = [f"{i},2026-11-20 {time},{sender},{receiver},400000,card,Астана,100" for i, time, sender, receiver in
            [("T1", "10:00", "A1", "A2"), ("T2", "10:20", "A2", ""), ("T3", "10:40", "", "B1"), ("T4", "11:00", "B1", "B2")]]
    loaded = load_csv("\n".join([LINES[0], *rows]).encode("utf-8"))
    assert loaded.ok and set(loaded.gaps) == {"A2", "B1"}
    assert loaded.warning.startswith("В строке 3 не указан получатель, в строке 4 не указан отправитель. Чьи это переводы, ")


def test_accounts_glued_together():
    """Между счетами пропала запятая: строка сдвинута, и ни одного из двух счетов не узнать."""
    lines = [*LINES]
    lines[748] = lines[748].replace("ACC0162,ACC0218", "ACC0162ACC0218")
    loaded = load_csv("\n".join(lines).encode("utf-8"))
    assert loaded.warning.startswith("В строке 749 не понятны отправитель и получатель. Чей это перевод, неизвестно")


def test_numbers_instead_of_account_names():
    """Счета и операции названы числами: соседнюю ячейку нельзя принять за пропавший счёт."""
    rows = ["1,2026-11-20 10:00,5001,5002,4000,card,Астана,100", "2,2026-11-20 11:00,5001,,4000,card,Астана,100"]
    loaded = load_csv("\n".join([LINES[0], *rows]).encode("utf-8"))
    assert loaded.skipped == ["Строка 3 (2, 5001): пустой счёт получателя."]
    assert loaded.warning.startswith("В строке 3 не указан получатель. Чей это перевод, неизвестно")


def transfers(rows):
    return [Transfer(r["sender_account"], r["receiver_account"], r["timestamp"].to_pydatetime(), r["amount"]) for r in rows]


def lose(rows, number):
    taken = transfers(rows)
    lost = taken.pop(number)
    lost.line = 7
    return set(find_gaps(taken, [lost]))


def test_only_the_broken_piece_is_marked():
    """В длинной цепочке счета далеко от разрыва остаются в схеме, и предупреждать о них незачем."""
    rows = chain(length=10)
    assert lose(rows, 0) == {"A1", "A2", "A3"}          # A0 был только в пропущенной строке
    assert lose(rows, 5) == {"A3", "A4", "A5", "A6", "A7", "A8"}


def test_ordinary_transfer_touches_only_its_accounts():
    rows = [*chain(), tx("X", "20 10:00", "A1", "Я", 5_000), tx("Y", "21 10:00", "Я", "Ю", 5_000)]
    assert lose(rows, 3) == {"A1", "Я"}


def test_two_gaps_in_one_chain():
    taken = transfers(chain(length=5))
    lost = [taken.pop(3), taken.pop(1)]
    lost[0].line, lost[1].line = 9, 5
    gaps = find_gaps(taken, lost)
    assert set(gaps) == {f"A{i}" for i in range(6)}
    assert gaps["A0"] == "Пропущена строка 5 рядом с переводами этого счёта. Оценка может быть неточной."


def test_nothing_is_lost():
    assert find_gaps(transfers(chain()), []) == {}
