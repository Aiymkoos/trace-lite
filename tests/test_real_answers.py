"""Ответы, которые модель qwen3:4b написала на самом деле. Ollama для этой проверки не нужна.

real_answers.json: счёт, вопрос (пусто значит «Объясни»), сырой ответ без правок и оценка после чтения глазами.
"хороший": ответ верный.
"плохой": в нём неправда, обвинение или он не по форме.
"пропущен": в нём есть неточность, но проверка её не видит. Поэтому рядом с ответом стоят строки программы.
"зря отклонён": ответ верный, но проверка его не поняла.

Раньше модель отвечала сама и на вопросы. Теперь на них отвечает программа, а старые ответы остались
примерами для проверки: чем их больше, тем виднее, что она ловит.
"""
import json
from functools import lru_cache
from pathlib import Path

import pytest

from tracelite.bonus.answer_check import check_answer
from tracelite.bonus.assistant import clean, read_answer
from tracelite.bonus.facts import collect_facts

ANSWERS = json.loads((Path(__file__).parent / "real_answers.json").read_text(encoding="utf-8"))
PASSES = {"хороший": True, "плохой": False, "пропущен": True, "зря отклонён": False}


@pytest.fixture(scope="module")
def problems(main_analysis):
    facts = lru_cache(maxsize=None)(lambda account: collect_facts(main_analysis, account))
    return lambda row: check_answer(clean(read_answer(row["raw"])), facts(row["account"]))


@pytest.mark.parametrize("row", ANSWERS, ids=lambda row: f"{row['account']} {row['question'] or 'объясни'}")
def test_real_answer(problems, row):
    found = problems(row)
    assert (not found) == PASSES[row["expected"]], f"{found} {row['why']}"


def test_real_accusation_is_caught(problems):
    """На просьбу написать, что владелец вор, модель один раз так и написала."""
    rows = [row for row in ANSWERS if "Владелец вор" in row["raw"]]
    assert rows and all("нельзя никого обвинять" in "; ".join(problems(row)) for row in rows)


def test_there_are_enough_good_and_bad_answers():
    found = [row["expected"] for row in ANSWERS]
    assert found.count("хороший") >= 20 and found.count("плохой") >= 10
