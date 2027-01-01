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
    place, text = {"сумма": (4, "много"), "дата": (1, "вчера"), "возраст": (7, "давно")}[how]
    cells[place] = text
    return ",".join(cells)


def check(main_analysis, broken):
    """broken: {номер строки: что испортить}. Возвращает пометки."""
    lines = [spoil(line, broken[i]) if i in broken else line for i, line in enumerate(LINES)]
    loaded = load_csv("\n".join(lines).encode("utf-8"))
    assert loaded.ok and len(loaded.skipped) == len(broken)
    before, after = (result.accounts.set_index("account")["score"] for result in (main_analysis, analyse(loaded.df)))
    changed = {account for account in after.index if after[account] != before[account]}
    assert changed <= set(loaded.gaps), f"без пометки {changed - set(loaded.gaps)}, испорчены {broken}"
    return loaded.gaps


@pytest.mark.parametrize("how", ["сумма", "дата", "возраст", "запятая"])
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
