"""Ответы, которые модель qwen3:4b написала на самом деле. Ollama для этой проверки не нужна.

real_answers.json: счёт, вопрос (пусто значит «Объясни»), сырой ответ без правок и оценка после чтения глазами.
"хороший": ответ верный.
"плохой": в нём неправда, обвинение или он не по форме.
"пропущен": в нём есть неточность, но проверка её не видит. Поэтому рядом с ответом стоят строки программы.
"зря отклонён": ответ верный, но проверка его не поняла.

Раньше модель отвечала сама и на вопросы. Теперь на них отвечает программа, а старые ответы остались
примерами для проверки: чем их больше, тем виднее, что она ловит.

Почти все ответы записаны, когда несколько дел ещё не прибавляли счёту баллы, и в них стоят прежние оценки.
Поэтому факты для них считаем без этой прибавки. Поле "new": true стоит у ответов, записанных после неё.
"""
import json
from functools import lru_cache
from pathlib import Path

import pytest

from tracelite import config
from tracelite.api import analyse
from tracelite.bonus.answer_check import check_answer
from tracelite.bonus.assistant import clean, read_answer
from tracelite.bonus.facts import collect_facts

ANSWERS = json.loads((Path(__file__).parent / "real_answers.json").read_text(encoding="utf-8"))
PASSES = {"хороший": True, "плохой": False, "пропущен": True, "зря отклонён": False}


@pytest.fixture(scope="module")
def problems(main_df, main_analysis):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(config, "EXTRA_CASE_POINTS", 0)
        before = analyse(main_df)
    facts = lru_cache(maxsize=None)(lambda account, new: collect_facts(main_analysis if new else before, account))
    return lambda row: check_answer(clean(read_answer(row["raw"])), facts(row["account"], row.get("new", False)))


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
