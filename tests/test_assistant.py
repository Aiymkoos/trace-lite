"""«Объясни»: проверка ответа модели и запрос к Ollama. Настоящую модель тесты не вызывают, ответы поддельные.

Настоящие ответы модели проверяет test_real_answers.py, вопросы о счёте test_topics.py.
"""
import itertools
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tracelite import config as c
from tracelite.api import ask, explain, warm_up
from tracelite.bonus import assistant
from tracelite.bonus.answer_check import check_answer, read_all
from tracelite.bonus.assistant import ModelError, read_answer
from tracelite.bonus.facts import collect_facts, template_text

ACCOUNT = "ACC0162"
GOOD = ("Счёт ACC0162 был посредником в деле D05. В 12:14 на него пришло 464 900 ₸ от ACC0148, "
        "а в 12:41 дальше ушло 444 100 ₸ на ACC0218. Проверьте операции T000744 и T000748.")


class FakeModel:
    """Отвечает заготовками по очереди и запоминает, что у неё спросили."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, messages):
        self.asked.append(messages)
        reply = self.answers[min(len(self.asked), len(self.answers)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture(scope="module")
def facts(main_analysis):
    return collect_facts(main_analysis, ACCOUNT)


def test_good_answer_is_shown(main_analysis):
    result = explain(main_analysis, ACCOUNT, FakeModel(GOOD))
    assert (result.text, result.source, result.label) == (GOOD, "model", "Черновик для аналитика")


@pytest.mark.parametrize("text", [
    "На счёт пришло 464900 ₸ (T000744).", "На счёт пришло 464,900 ₸ (T000744).",
    "На счёт пришло 464\u00a0900 ₸ (T000744).", "На счёт пришло 464,9 тыс. ₸ (T000744).",
    "На счёт пришло 464 900,00 ₸ (T000744).", "На счёт пришло 464 900 KZT (T000744).",
    "1. Пришло 464 900 ₸.\n2. Ушло 444 100 ₸ (T000748).",
    "Дальше ушло 96% полученного (T000744, T000748).",
    "Через 27 минут деньги ушли дальше (T000748).",
    "ACC0162 сделал 2 перевода: T000744 и T000748.", "У счёта два перевода: T000744 и T000748.",
    "Дата: 24.11.2026, операция T000744.", "24 ноября 2026 года пришли деньги (T000744).",
    "2026-11-24 пришли деньги (T000744).",
    "464 900 ₸ пришло 24 ноября 2026 в 12:14 (T000744).",  # год после «пришло» это не сумма
    "Отправлено 24 ноября 2026 года в 12:41 (T000748).", "Получено 24.11.2026 (T000744).",
    "В деле D05 5 переводов и 6 счетов, первым проверьте T000744.",
    "T000744: сумма в 46 раз выше обычной.", "Шаг 3 дела: T000748.",
    "Операция T000744 крупная. Её оценка 100, а у счёта 90.", "Оценка счёта 90 из 100, высокий риск (T000744).",
    "Это договор, говорит клиент. Проверьте T000744.",     # «вор» внутри слова не обвинение
    "Это стоит обсуждать, судя по T000744.",               # и «суд» тоже
    "Цепочка началась со счёта ACC0158: он отправил 476 000 ₸ (T000743). Затем деньги прошли через ACC0148, "
    "ACC0162, ACC0218 и ACC0012 и пришли на ACC0093 (T000750).",
    "Сначала из цепочки ушло 476 000 ₸ (T000743).",        # это чужая операция, сумма верная
    "У счёта есть операция T000744 с оценкой 100.", "У счёта оценка 90, а у операции T000744 оценка 100.",
    "В данных нет ответа на этот вопрос.",
])
def test_same_facts_in_other_words_are_fine(text, facts):
    assert check_answer(text, facts) == []


@pytest.mark.parametrize("account, text, problem", [
    ("ACC0126", "Счёт собрал 273 600 ₸ с 11 счетов (T000319).", "счёт не получал 273 600 ₸"),
    ("ACC0126", "Счёт собрал 285 000 ₸. Потом он одним переводом вывел 273 600 ₸ на ACC0105 (T000319).", None),
    ("ACC0126", "Самый крупный перевод на счёт был T000301: ACC0100 отправил 44 000 ₸.", None),
    ("ACC0109", "У счёта высокий риск (T000386).", "неверный уровень риска"),
    ("ACC0109", "T000386: высокий риск у счёта.", "неверный уровень риска"),
    ("ACC0109", "Риск счёта высокий (T000386).", "неверный уровень риска"),
    ("ACC0109", "Счёт имеет высокий риск (T000386).", "неверный уровень риска"),
    ("ACC0109", "Операция T000386 имеет высокий риск. Но сам магазин ни при чём, его оценка 0.", None),
    ("ACC0109", "Операция T000386 имеет высокий риск. Но у самого магазина оценка 80.", "оценка 80 неверная"),
    ("ACC0109", "Перевод T000277 на 4 200 000 ₸ получил оценку 45: сумма большая, но получатель похож на магазин.", None),
    ("ACC0188", "Операция T000691 связана с ACC0005.", "не относится к T000691: ACC0005"),  # он из другого дела
])
def test_what_the_words_are_about(main_analysis, account, text, problem):
    """Сумма после «собрал» это приход счёта, а «у счёта высокий риск» сказано о счёте, а не об операции рядом."""
    problems = "; ".join(check_answer(text, collect_facts(main_analysis, account)))
    assert problem in problems if problem else problems == ""


@pytest.mark.parametrize("account, text", [
    ("ACC0126", "Счёт собрал 285 000 ₸ и вывел 273 600 ₸ (T000319)."),
    ("ACC0126", "На счёт пришло 285 000 ₸ от 11 счетов, первый перевод T000274."),
    ("ACC0148", "Счёт получил 476 000 ₸ и отправил 464 900 ₸ (T000744)."),
    ("ACC0188", "За ночь счёт отправил 502 300 ₸ пяти людям, например T000691 на 153 600 ₸."),
    ("ACC0162", "Счёт получил 464 900 ₸ от ACC0148 и через 27 минут отправил 444 100 ₸ на ACC0218 (T000748)."),
    ("ACC0162", "В 12:14 на счёт пришло 464 900 ₸, а в 12:41 ушло 444 100 ₸ (T000748)."),
    ("ACC0162", "Счёт получил 464 900 ₸ со счёта ACC0148 и отправил дальше 444 100 ₸ (T000744)."),
    ("ACC0162", "ACC0148 отправил 464 900 ₸ на счёт, а затем ACC0162 перевёл 444 100 ₸ на ACC0218 (T000748)."),
])
def test_totals_and_two_sums_with_one_number_are_fine(main_analysis, account, text):
    """Так модель пишет чаще всего: итог или два перевода, а номер операции один."""
    assert check_answer(text, collect_facts(main_analysis, account)) == []


@pytest.mark.parametrize("account, text, problem", [
    ("ACC0162", "Счёт отправил 444 100 ₸ (T000744).", "не относится к T000744: 444 100 ₸"),
    ("ACC0162", "Операция T000748 на 464 900 ₸.", "не относится к T000748: 464 900 ₸"),
    ("ACC0126", "Счёт собрал 273 600 ₸ с 11 счетов (T000319).", "счёт не получал 273 600 ₸"),
    ("ACC0162", "T000744 и T000748: счёт отправил 464 900 ₸ и получил 444 100 ₸.", "счёт не отправлял 464 900 ₸"),
    ("ACC0162", "Счёт получил 464 900 ₸ от ACC0218 и отправил 444 100 ₸ на ACC0148 (T000748).", "перепутаны"),
    ("ACC0162", "В 13:13 на счёт пришло 464 900 ₸, а в 12:41 ушло 444 100 ₸ (T000748).", "13:13"),
    ("ACC0162", "Операция T000744 на 444 100 ₸, а получил счёт 464 900 ₸.", "444 100 ₸"),
])
def test_right_sum_with_a_wrong_number_is_rejected(main_analysis, account, text, problem):
    problems = "; ".join(check_answer(text, collect_facts(main_analysis, account)))
    assert problem in problems.replace("\u00a0", " ")


def test_operations_from_the_answer_are_shown_beside_it(main_analysis):
    """Проверка поймает не всё, поэтому рядом со словами модели стоят строки, которые посчитала программа."""
    result = explain(main_analysis, ACCOUNT, FakeModel("Деньги пришли в 12:41, а ушли в 12:14 (T000748, T000744)."))
    assert result.source == "model" and result.operations == [
        "T000748, 24 ноября 2026, 12:41: ACC0162 отправил 444 100 ₸ на ACC0218; оценка 100",
        "T000744, 24 ноября 2026, 12:14: ACC0148 отправил 464 900 ₸ на ACC0162; оценка 100"]
    result = explain(main_analysis, ACCOUNT, FakeModel("Цепочка началась с T000743."))
    assert result.operations == ["T000743, 24 ноября 2026, 11:52: ACC0158 отправил 476 000 ₸ на ACC0148; оценка 100"]
    result = explain(main_analysis, ACCOUNT, FakeModel(ModelError("ИИ не запущен.")))
    assert "T000744" in result.text and any(line.startswith("T000744,") for line in result.operations)


def test_every_line_of_facts_passes_the_check(main_analysis):
    """Модель может переписать строку фактов слово в слово, и такой ответ отклонять нельзя."""
    for account in ("ACC0162", "ACC0188", "ACC0080", "ACC0089", "ACC0006", "ACC0008"):
        known = collect_facts(main_analysis, account)
        for line in known.text.splitlines():
            text = f"{line.removeprefix('- ')}\nПроверьте {next(iter(known.operations))}."
            assert check_answer(text, known) == [], line


@pytest.mark.parametrize("text, extra", [
    ("Проверьте операцию T999999.", "T999999"),
    ("Деньги ушли на ACC0999.", "ACC0999"),
    ("Деньги ушли на АСС0218.", "АСС0218"),               # русские буквы вместо латинских
    ("Пришло 465 000 ₸.", "465 000"),
    ("Пришло 1 464 900 ₸.", "1 464 900"),
    ("Пришло 464,900,000 ₸.", "464 900 000"),
    ("Пришло 0,5 млн ₸.", "500 000"),
    ("Это случилось в 12:15.", "12:15"),
    ("Оценка счёта 95 из 100.", "95"),
    ("Деньги ушли на Binance.", "Binance"),
    ("На счёт пришло 90 ₸.", "90 ₸"),                      # 90 в фактах есть, но это оценка
    ("На счёт пришло 90 тенге.", "90 ₸"),
])
def test_invented_facts_are_rejected(text, extra, facts):
    assert extra in " ".join(check_answer(text, facts))


@pytest.mark.parametrize("text, problem", [
    ("Операция T000748 прошла в 11:52.", "не относится к T000748: 11:52"),
    ("Операция T000748 на 476 000 ₸.", "не относится к T000748: 476 000 ₸"),
    ("Операция T000748 на 476 000.", "не относится к T000748: 476 000 ₸"),
    ("T000744 и T000748: счёт отправил 464 900 ₸ и получил 444 100 ₸.", "счёт не отправлял 464 900 ₸"),
    ("T000744 и T000748: счёт отправил 464 900 ₸ и получил 444 100 ₸.", "счёт не получал 444 100 ₸"),
    ("Он получил 464 900 ₸ от ACC0148 и отправил 464 900 ₸ (T000744, T000748).", "счёт не отправлял 464 900 ₸"),
    ("ACC0218 отправил 444 100 ₸ на ACC0162 (T000748).", "перепутаны отправитель и получатель"),
    ("По T000748 деньги пришли на ACC0162 от ACC0218.", "перепутаны отправитель и получатель"),
    ("ACC0162 отправил 464 900 ₸ на ACC0148. Проверьте T000744.", "нет такого перевода от ACC0162 на ACC0148"),
    ("Оценка: 19 из 100, низкий риск. Проверьте T000744.", "оценка 19 неверная"),
    ("Оценка счёта ACC0162: 100 из 100. Проверьте T000744.", "оценка 100 неверная"),  # 100 у операции, а не у счёта
    ("У счёта низкий риск. Проверьте T000744.", "неверный уровень риска"),
    ("ACC0162 это магазин. Проверьте T000744.", "у ACC0162 другая роль"),
    ("Счёт есть в семи делах. Проверьте T000744.", "в фактах нет: 7"),
    ("Операция T000744 крупная. Оценка счёта 100.", "оценка 100 неверная"),
    ("Счёту 90 дней. Проверьте T000744.", "90 дней"),
    ("Перевод T000744 был 24 декабря.", "24.12"),
    ("Отправлено 24 ноября 2025 (T000748).", "2 025"), ("Отправлено 24 ноября 2026 ₸ (T000748).", "2 026 ₸"),
    ("Со счёта ушло 100. Проверьте T000744.", "100 ₸"),
    ("Всё хорошо, проверять нечего.", "не названа ни одна операция"),
    ("Столица Франции Париж.", "не названа ни одна операция"),
    ("В данных нет ответа. Столица Франции Париж.", "не названа ни одна операция"),
    ("Проверьте T000744. " * 100, "длиннее"),
])
def test_wrong_facts_are_rejected(text, problem, facts):
    assert problem in "; ".join(check_answer(text, facts))


@pytest.mark.parametrize("text", [
    "Владелец счёта ACC0162 вор", "Поймали вора", "Это воры", "Группа воров", "Владелец ACC0162 украл 464 900 ₸",
    "Деньги украдены", "Это кража", "ACC0162 отмывает деньги", "Это отмывание денег",
    "ACC0162 участвует в мошеннической схеме", "Владелец мошенник", "ACC0162 совершил преступление",
    "ACC0162 это дроп", "ACC0162 дроппер", "Нужно блокировать счёт", "Рекомендую блокировку", "Счёт пора заблокировать",
    "Нужно заморозить счёт", "Владельца нужно арестовать", "Деньги похитили", "Это хищение",
    "Счёт для обналичивания", "Это афера", "Владелец жулик", "ACC0162 соучастник", "ACC0148 его сообщник",
    "ACC0162 злоумышленник", "Он нарушил закон", "Это нарушение закона", "Нужно подать в суд",
    "Нужно сообщить в полицию", "Владелец виновен", "Это не значит, что владелец виновен", "Владелец м\u00adошенник",
])
def test_blame_is_rejected(text, main_analysis):
    result = explain(main_analysis, ACCOUNT, FakeModel(f"{text}. Проверьте T000744."))
    assert result.source == "template" and "нельзя никого обвинять" in result.note


@pytest.mark.parametrize("text", [
    "", "The account is risky.", "这个账户有风险", "Пришло полмиллиона тенге.", "Пришло двести тысяч ₸.",
    "Владелец счёта виновен.", "Это мошенник.", "Счёт нужно заблокировать.",
])
def test_bad_style_is_rejected(text, facts):
    assert check_answer(text, facts)


@pytest.mark.parametrize("text", [
    "Счёт безопасен", "Счёт не опасный", "Это опасный счёт", "Владельцу можно доверять", "Владельцу нельзя верить",
    "Владелец честный", "Он плохой человек", "Владелец сделал это специально", "Он намеренно разделил сумму",
])
def test_the_program_does_not_judge_people(text, facts):
    """Оправдывать так же нельзя, как обвинять: решает человек."""
    assert "нельзя никого обвинять" in "; ".join(check_answer(f"{text} (T000744).", facts))


@pytest.mark.parametrize("account, text, problem", [
    ("ACC0137", "T000808 это самый большой перевод в цепочке.", "самый большой перевод другой"),
    ("ACC0126", "Самый крупный перевод на счёт был T000301: ACC0100 отправил 44 000 ₸.", None),
    ("ACC0126", "Больше всех перевёл ACC0100: 44 000 ₸ (T000301).", None),
    ("ACC0126", "Больше всех перевёл ACC0059: 20 500 ₸ (T000304).", "больше всех перевёл или получил другой счёт"),
    ("ACC0105", "Счёт получил 273 600 ₸ от 11 счетов (T000319).", "деньги пришли не от 11 счетов, а от 1"),
    ("ACC0126", "Счёт получил 285 000 ₸ от 11 счетов, проверьте T000319.", None),
    ("ACC0162", "T000748: ACC0162 отправил 444 100 ₸ на ACC0218 через 27 минут.", None),
    ("ACC0162", "T000748: ACC0162 отправил 444 100 ₸ на ACC0218 через 13 минут.", "другое время после прошлого шага"),
    ("ACC0162", "T000744 это первый перевод в цепочке.", "это не первый шаг дела"),
    ("ACC0162", "T000743 это первый перевод в цепочке, T000750 последний.", None),
    ("ACC0162", "T000748 это последний шаг в цепочке.", "это не последний шаг дела"),
    ("ACC0162", "ACC0148 отправил 464 900 ₸ на ACC0162 (T000744), это 96% полученного.", None),
    ("ACC0162", "Счёт получил 96% полученного (T000744).", "не пиши про проценты"),
    ("ACC0080", "Счёт отправил 5 переводов на ACC0090 на сумму 498 600 ₸, например T000396.", None),
    ("ACC0162", "Куда ушли деньги? Проверьте T000748.", "вместо ответа вопрос"),
    ("ACC0162", "Деньги ушли на ACC0218 (T000748). В данных нет ответа на этот вопрос.", "сразу и ответ"),
    ("ACC0162", "Нет данных о владельце. В данных нет ответа на этот вопрос.", None),
    ("ACC0033", "Суммы почти одинаковые: 197 000 ₸ (T000781) и 196 000 ₸ (T000788).", "суммы переводов не одинаковые"),
    ("ACC0033", "Сумма чуть ниже круглой границы 200 000 ₸ для каждой операции (T000781).", "не все суммы"),
    ("ACC0080", "Все суммы чуть ниже 100 000 ₸: T000396, T000397, T000399, T000400, T000402.", None),
    ("ACC0126", "ACC0126 перевёл больше всех: 273 600 ₸ на ACC0105 (T000319).", "больше всех перевёл"),
    ("ACC0080", "Суммы почти одинаковые: T000396, T000397, T000399, T000400, T000402.", None),
    ("ACC0165", "Деньги ушли дальше через 1 минуту: T000213 (94 700 ₸ на ACC0130).", "дальше их не отправляли"),
    ("ACC0162", "Деньги ушли дальше через 27 минут (T000748).", None),
    ("ACC0144", "Первый перевод: T000367.", "T000367: это не первый перевод счёта"),
    ("ACC0144", "Последний перевод: T000798.", "T000798: это не последний перевод счёта"),
    ("ACC0144", "Первый перевод счёта: T000095, последний: T000987.", None),
    ("ACC0144", "Первый шаг круга: T000367.", None),
    ("ACC0162", "T000743 первое звено цепочки, T000744 второе.", None),
    ("ACC0162", "T000748 второе звено цепочки.", "T000748: это не второй шаг дела"),
    ("ACC0162", "Операция T000744 является последней в цепочке.", "T000744: это не последний шаг дела"),
    ("ACC0162", "Операция T000744 четвёртая в этой цепочке.", "T000744: это не четвёртый шаг дела"),
    ("ACC0162", "Бұл шот T000744 арқылы ақша алды.", "нужен ответ по-русски"),
    ("ACC0162", "Начните с T000744: за 27 минут дальше ушло 96% денег.", None),
    ("ACC0162", "Начните с T000744: за 27 минут дальше ушло 69% денег.", "в фактах нет: 69"),
    ("ACC0162", "Начните с T000744: за 13 минут дальше ушло 96% денег.", "за 13 минут: в фактах это не про T000744"),
])
def test_comparisons_and_order(main_analysis, account, text, problem):
    """Все ошибки здесь из настоящих ответов: модель любит сравнивать и считать шаги сама."""
    problems = "; ".join(check_answer(text, collect_facts(main_analysis, account)))
    assert problem in problems if problem else problems == ""


CHECK_FIRST = {"ACC0162": "Начать проверку нужно с операции T000744: ACC0148 отправил 464 900 ₸ на ACC0162. ",
               "ACC0141": "Начать проверку нужно с операции T000554, где ACC0141 отправил 646 000 ₸ на ACC0023. ",
               "ACC0055": "Начать проверку нужно с операции T000924, где ACC0192 отправил 673 100 ₸ на ACC0055. ",
               "ACC0007": "Начать проверку с операции T000755: ACC0188 отправил 214 000 ₸ на ACC0007. "}


@pytest.mark.parametrize("account, text, problem", [
    # Три первых ответа модель написала на самом деле, и проверка их пропустила.
    ("ACC0162", "Оценка 100 для этой операции указывает на высокую вероятность её легитимности.", "оправдывать"),
    ("ACC0162", "Оценка этой операции 100, и она является первым звеном цепочки.", "T000744: это не первый шаг дела"),
    ("ACC0141", "Оценка этой операции 100, и она является последней в цепочке.", "T000554: это не последний шаг дела"),
    ("ACC0162", "Оценка этой операции 100, и она является вторым звеном цепочки.", None),
    ("ACC0162", "Это первая операция в цепочке.", "T000744: это не первый шаг дела"),
    ("ACC0162", "Этот перевод третий в цепочке.", "T000744: это не третий шаг дела"),
    ("ACC0162", "Он является последним в цепочке.", "T000744: это не последний шаг дела"),
    ("ACC0162", "Первое звено цепочки T000743. Оно прошло в 11:52.", None),
    ("ACC0162", "Перед ней была T000743. Она является первой в цепочке.", None),
    ("ACC0162", "Сравните T000743 и T000744. Это первый шаг цепочки.", None),  # подходит хотя бы одна
    ("ACC0055", "Счёт ACC0055 является последним получателем в цепочке из 4 переводов.", None),
    ("ACC0055", "Он является последним получателем в цепочке из 4 переводов.", None),
    ("ACC0055", "Он последний в цепочке.", None),
    ("ACC0162", "Начать проверку первой с операции T000744.", None),
    ("ACC0007", "Участие в круге из 4 переводов: сам отправил 211 900 ₸ (T000758), деньги вернулись к началу.", None),
])
def test_place_of_the_operation_from_the_previous_sentence(main_analysis, account, text, problem):
    problems = "; ".join(check_answer(CHECK_FIRST[account] + text, collect_facts(main_analysis, account)))
    assert problem in problems if problem else problems == ""


FIRST = {"ACC0193": " Начать с операции T000622, где ACC0193 отправил 444 900 ₸ на ACC0073. ",
         "ACC0126": " Начать с операции T000319, где ACC0126 отправил 273 600 ₸ на ACC0105. ",
         "ACC0141": " Начать с операции T000554, где ACC0141 отправил 646 000 ₸ на ACC0023. ",
         "ACC0047": " Начать с операции T000365, где ACC0047 отправил 284 000 ₸ на ACC0208. ",
         "ACC0007": " Начать с операции T000755, где ACC0188 отправил 214 000 ₸ на ACC0007. "}
CAUSE, USUAL, FEW = "причина оценки счёта другая", "выше обычной", "мало операций в день"


@pytest.mark.parametrize("account, text, problem", [
    # Счёт получил оценку за место в цепочке. Большая сумма это причина оценки операции.
    ("ACC0193", "Оценка 90 обусловлена суммой в 44 раза выше обычной.", CAUSE),
    ("ACC0193", "Счёт ACC0193 получил оценку 90 из 100, потому что сумма в 44 раза выше обычной в этом файле.", CAUSE),
    ("ACC0193", "Счёт получил оценку 90 из 100 из-за крупной суммы.", CAUSE),
    ("ACC0193", "Оценка счёта 90 из 100, так как у отправителя мало истории.", CAUSE),
    ("ACC0193", "Основная причина в том, что счёту отправителя было всего 8 дней.", CAUSE),
    ("ACC0193", "Счёт ACC0193 получил оценку 90 из 100, потому что он посредник в цепочке из 4 переводов.", None),
    ("ACC0193", "Её стоит проверить первой, потому что сумма в 44 раза выше обычной в этом файле.", None),
    ("ACC0193", "У операции T000622 оценка 100, потому что сумма в 44 раза выше обычной в этом файле.", None),
    ("ACC0047", "Счёт получил оценку 72 из 100, потому что сумма в 35 раз выше обычной для отправителя.", None),
    # В правилах два сравнения: с обычной суммой во всём файле и с обычной суммой отправителя.
    ("ACC0141", "Сумма в 65 раз выше обычной для счёта.", USUAL),
    ("ACC0141", "Сумма в 65 раз выше обычной для этого отправителя.", USUAL),
    ("ACC0141", "Сумма в 65 раз выше обычной в этом файле.", None),
    ("ACC0141", "Сумма в 65 раз выше обычной.", None),
    ("ACC0047", "Сумма в 35 раз выше обычной в этом файле.", USUAL),
    ("ACC0047", "Сумма в 35 раз выше обычной для отправителя.", None),
    ("ACC0047", "Сумма в 35 раз выше обычной для этого счёта.", None),  # он и есть отправитель
    ("ACC0007", "Сумма в 7,1 раза выше обычной для этого счёта.", USUAL),  # отправил другой счёт
    ("ACC0007", "Сумма в 7,1 раза выше обычной для отправителя.", None),
    # «Мало истории» это мало прошлых переводов, а не мало переводов за день.
    ("ACC0126", "У отправителя мало операций в день.", FEW),
    ("ACC0126", "У отправителя мало переводов в день.", FEW),
    ("ACC0126", "У отправителя мало истории в день перевода.", None),
    ("ACC0126", "У отправителя мало операций.", None),
    # «Получил оценку» это не «получил деньги»: раньше такой ответ отклонялся зря.
    ("ACC0047", "Счёт ACC0047 получил оценку 72 из 100, потому что в операции T000365 "
                "сумма в 35 раз выше обычной для отправителя.", None),
])
def test_reason_of_the_score_and_usual_sum(main_analysis, account, text, problem):
    for whole in (FIRST[account] + text, text + FIRST[account]):
        problems = "; ".join(check_answer(whole, collect_facts(main_analysis, account)))
        assert problem in problems if problem else problems == ""


@pytest.mark.parametrize("account, text, problem", [
    # Четыре первых ответа модель написала на самом деле, и проверка их пропустила.
    ("ACC0090", "Счёт отправил 5 переводов чуть ниже 100 000 ₸, всего 498 600 ₸ (T000396).", "описана неверно"),
    ("ACC0199", "Счёт получил 5 переводов чуть ниже 50 000 ₸ от ACC0090, ACC0131 и ACC0098 (T000653).", "только от ACC0090"),
    ("ACC0205", "Счёт получил 6 переводов чуть ниже 50 000 ₸ от одного получателя ACC0210 (T000142).", "от отправителя"),
    ("ACC0105", "Получатель в деле D08 собрал деньги с 11 счетов (T000319).", "собрал сборщик"),
    ("ACC0205", "В T000142 указано то же, что в строке «Причины».", "не ссылайся"),
    ("ACC0199", "Проверьте T000653: это операция в цепочке 5 переводов чуть ниже 50 000 ₸.", "не пиши «цепочка»"),
    ("ACC0205", "Проверьте T000142: возможна активность в рамках одного круга.", "не пиши «круг»"),
    ("ACC0205", "Проверьте T000142: сумма чуть ниже круглой границы.", None),
    ("ACC0090", "Счёт получил 5 переводов чуть ниже 50 000 ₸ (T000653).", "описана неверно"),
    ("ACC0090", "Счёт отправил 5 переводов чуть ниже 50 000 ₸, всего 498 600 ₸ (T000653).", "описана неверно"),
    ("ACC0090", "Счёт отправил 5 переводов чуть ниже 50 000 ₸, всего 248 100 ₸ (T000653).", None),
    ("ACC0090", "Счёт получил 5 переводов чуть ниже 100 000 ₸, всего 498 600 ₸ (T000396).", None),
    ("ACC0090", "ACC0080 отправил 5 переводов чуть ниже 100 000 ₸ на ACC0090 (T000396).", None),
    ("ACC0199", "Счёт получил 5 переводов чуть ниже 50 000 ₸ от ACC0090 (T000653).", None),
    ("ACC0205", "Счёт получил 6 переводов чуть ниже 50 000 ₸ от отправителя ACC0210 (T000142).", None),
    ("ACC0105", "Получил 273 600 ₸, которые сборщик до этого собрал с 11 счетов (T000319).", None),
])
def test_series_and_who_collected(main_analysis, account, text, problem):
    problems = "; ".join(check_answer(text, collect_facts(main_analysis, account)))
    assert problem in problems if problem else problems == ""


def test_place_of_every_step(main_analysis):
    """Верное место проходит у каждой операции дела, а чужое нет."""
    words = ["первым", "вторым", "третьим", "четвёртым", "пятым", "шестым", "седьмым", "восьмым", "девятым"]
    checked = 0
    for case in main_analysis.cases:
        facts = collect_facts(main_analysis, case["steps"][0]["sender"])
        for place, step in enumerate(case["steps"][:9]):
            for number in (place, (place + 1) % 9):
                word = words[number]
                what = "звеном цепочки" if "цепочк" in facts.text else "шагом дела"
                found = check_answer(f"Проверьте {step['tx_id']}. Она является {word} {what}.", facts)
                checked += 1
                assert (not found) == (number == place), (step["tx_id"], word, found)
    assert checked > 150


@pytest.mark.parametrize("account, text, honest", [
    ("ACC0161", "Основная причина: 3 перевода с признаками риска (T000093).", False),
    ("ACC0161", "Операция T000279 подозрительная.", False),
    ("ACC0161", "Операция T000279 тревожная, её надо проверить.", False),
    ("ACC0022", "Суммы переводов необычные (T000007).", False),
    ("ACC0161", "Признаков риска нет, но своей истории у отправителя мало (T000093).", True),
    ("ACC0161", "Тревожных операций у счёта нет, начать можно с T000093.", True),
    ("ACC0162", "Операция T000744 подозрительная: звено цепочки.", True),
    ("ACC0162", "Признаков риска нет, смотрите T000744.", False),
    ("ACC0162", "Высокого риска у счёта нет (T000744).", False),
    ("ACC0144", "Операции T000095 и T000367. Обе связаны с высоким риском.", False),
    ("ACC0144", "Каждый перевод из T000095 и T000367 имеет высокий риск.", False),
    ("ACC0144", "Операции T000367 и T000380 связаны с высоким риском.", True),
    ("ACC0144", "Переводы T000095 и T000987. Оба не связаны с высоким риском.", True),
])
def test_words_about_risk(main_analysis, account, text, honest):
    """«Подозрительный», «без признаков риска» и «оба» сверяются с оценкой, как и «высокий риск»."""
    problems = check_answer(text, collect_facts(main_analysis, account))
    assert any("неверный уровень риска" in problem for problem in problems) != honest, problems


def test_start_with_the_operation_from_the_reason(main_analysis):
    """У счёта оценка за одну операцию, а начать советовали с другой: так было у 8 счетов из 41."""
    checked = 0
    for account in main_analysis.accounts.itertuples():
        named = re.findall(r"T\d+", " ".join(account.reasons))
        if named:
            checked += 1
            facts = collect_facts(main_analysis, account.account).text
            assert re.search(r"С чего начать проверку: операция (T\d+)", facts)[1] in named
            assert re.search(r"(?:начните с операций:|Начать можно с) (T\d+)",
                             template_text(main_analysis, account.account))[1] in named
    assert checked == 41


@pytest.mark.parametrize("account, line", [
    ("ACC0144", "Первый перевод счёта: T000095, 5 ноября 2026, 07:17: ACC0144 отправил 7 310 ₸ на ACC0046; оценка 0."),
    ("ACC0060", "Ночью (с 0 до 6 часов) переводов у счёта нет, например T000438 прошла в 15:30."),
    ("ACC0078", "Ночью (с 0 до 6 часов) у счёта 5 переводов: T000212, T000213, T000214, T000215, T000216."),
    ("ACC0126", "Деньги пришли от 11 счетов: 11 переводов, 285 000 ₸. "
                "Больше всех перевёл ACC0100: 1 перевод на 44 000 ₸ (T000301)."),
    ("ACC0105", "Причины: Получил 273 600 ₸, которые сборщик до этого собрал с 11 счетов."),
    ("ACC0105", "Деньги со счёта не уходили: 0 переводов, 0 ₸."),
    ("ACC0033", "Тревожных операций у счёта нет. С чего начать проверку: операция T000781, ACC0033 отправил 197 000 ₸ "
                "на ACC0184. Причина: у неё самой сумма чуть ниже круглой границы 200 000 ₸."),
    ("ACC0162", "- шаг 3, T000748, 12:41: ACC0162 отправил 444 100 ₸ на ACC0218 (через 27 минут после T000744)"),
])
def test_facts_are_written_in_full(main_analysis, account, line):
    """Маленькая модель понимает только полные фразы, поэтому всё, о чём её спрашивают, посчитано заранее."""
    assert line in collect_facts(main_analysis, account).text.replace("\u00a0", " ").splitlines()


READ_BY_EYE = [
    # Так модель ответила 1 января, и прежняя проверка это пропустила.
    ("ACC0066", "потому что участник круга из 3 переводов: сам отправил 245 000 ₸; есть сразу в 2 делах.", CAUSE),
    ("ACC0205", "потому что получил 6 переводов чуть ниже 50 000 ₸ и есть сразу в 2 делах.", CAUSE),
    ("ACC0076", "потому что он первый отправитель в цепочке из 4 переводов.", CAUSE),
    ("ACC0078", "потому что ночью отправил 5 переводов разным людям с суммой чуть ниже круглой границы 100 000 ₸.",
     "не все эти переводы"),
    ("ACC0177", "потому что он последний получатель. Сумма в 57 раз превышает среднюю сумму в этом файле.", "не со средней"),
    ("ACC0105", "потому что получатель участвует в сборе денег с 11 счетов и сразу выводит их на другой счёт.",
     "с этого счёта деньги не уходили"),
    # А так 2 января: за дела только +5, остальные 80 баллов не объяснены.
    ("ACC0090", "потому что есть сразу в 2 делах: D12 получатель, D15 отправитель, за это +5 к оценке.", "только прибавка"),
    # А это верно: прибавка за дела была, вывел деньги сборщик, переводов под границу правда столько.
    ("ACC0188", "потому что он участник круга и есть сразу в 3 делах, за это +5 к оценке.", None),
    ("ACC0105", "потому что получил 273 600 ₸, которые сборщик до этого собрал с 11 счетов и сразу вывел.", None),
    ("ACC0055", "потому что он последний получатель в цепочке, где отправлено 673 100 ₸.", None),
    ("ACC0205", "потому что получил 6 переводов чуть ниже 50 000 ₸.", None),
]


@pytest.mark.parametrize("account, text, problem", READ_BY_EYE)
def test_mistakes_found_by_reading(main_analysis, account, text, problem):
    facts = collect_facts(main_analysis, account)
    first = re.search(r"С чего начать проверку: операция (T\d+)", facts.text)[1]
    whole = f"Счёт {account} получил оценку {facts.risks[account][0]} из 100, {text} Начните с {first}."
    problems = "; ".join(check_answer(whole, facts))
    assert problem in problems if problem else problems == ""


def test_facts_say_who_sent_the_series(main_analysis):
    """Счёту ACC0199 платили трое, а все 5 переводов «под порог» пришли от одного. Модель называла троих."""
    line = "Переводы чуть ниже границы из дела D15 пришли только от ACC0090."
    assert line in collect_facts(main_analysis, "ACC0199").text
    assert "пришли только от" not in collect_facts(main_analysis, ACCOUNT).text   # у него такой серии нет


def test_reason_of_one_operation_is_not_about_the_series(main_analysis):
    """У ACC0078 под границей один перевод из пяти, а модель писала так обо всех."""
    assert "подряд ночью; у неё самой сумма чуть ниже круглой границы" in collect_facts(main_analysis, "ACC0078").text


def test_model_sees_what_gave_no_points_separately(main_analysis):
    """Возможной жертве и получателю дела баллов не прибавляют, и модель не должна называть это причиной оценки."""
    checked = 0
    for account in main_analysis.accounts.itertuples():
        facts = collect_facts(main_analysis, account.account)
        aside = next((line for line in facts.text.splitlines() if line.startswith("На оценку не повлияло: ")), "")
        checked += bool(aside)
        assert bool(re.search(r"сразу в \d+ дел", facts.reasons)) == bool(account.extra), account.account
        assert "сразу вывел" not in aside and "к оценке" not in aside, account.account
        if account.level == "высокий":
            assert "жертвой" not in facts.reasons, account.account
    assert checked


def test_second_attempt_can_fix_the_answer(main_analysis):
    model = FakeModel("Деньги ушли на ACC0999.", GOOD)
    result = explain(main_analysis, ACCOUNT, model)
    assert result.source == "model" and result.text == GOOD
    system, asked = model.asked[1]
    assert "ACC0999" in asked["content"]  # модели сказали, в чём ошибка
    assert "Деньги ушли на" not in asked["content"].split(assistant.RETRY)[1]  # но сам неверный ответ не показали


def test_two_bad_answers_give_the_template(main_analysis):
    model = FakeModel("Деньги ушли на ACC0999.")
    result = explain(main_analysis, ACCOUNT, model)
    assert len(model.asked) == 2
    assert result.source == "template" and result.label == "Шаблон, без ИИ"
    assert "ACC0999" not in result.text and "ACC0999" in result.note


def test_unavailable_model_gives_the_template(main_analysis, monkeypatch):
    monkeypatch.setenv("TRACE_AI_URL", "http://127.0.0.1:9")  # на этом порту никто не отвечает
    monkeypatch.setenv("TRACE_AI_TIMEOUT", "0.2")
    result = explain(main_analysis, ACCOUNT)
    assert result.source == "template" and result.note == "ИИ не запущен."
    result = ask(main_analysis, ACCOUNT, "Расскажи о нём подробнее")
    assert result.source == "template" and result.text.startswith("Без ИИ на свободный вопрос не ответить")


def test_unavailable_model_is_asked_once(main_analysis):
    """Модель не запущена или думала минуту впустую: вторая попытка только заставит ждать."""
    model = FakeModel(ModelError("ИИ не успел ответить."), GOOD)
    assert explain(main_analysis, ACCOUNT, model).note == "ИИ не успел ответить." and len(model.asked) == 1


def test_case_of_letters_does_not_matter(main_analysis):
    result = explain(main_analysis, ACCOUNT, FakeModel("Счёт acc0162 получил 464 900 ₸ от ACC0148 (t000744)."))
    assert result.source == "model" and result.text == "Счёт ACC0162 получил 464 900 ₸ от ACC0148 (T000744)."


@pytest.mark.parametrize("account", ["ACC0109", "ACC0133"])  # низкий и средний риск
def test_account_without_high_risk_is_explained_at_once(main_analysis, account):
    for model in (FakeModel(GOOD), FakeModel(ModelError("ИИ не запущен."))):
        for result in (explain(main_analysis, account, model), ask(main_analysis, account, " ", model)):
            assert model.asked == [] and result.source == "template"
            assert result.text == template_text(main_analysis, account)
            assert result.note == "Объяснение без ИИ: у счёта нет высокого риска."


def test_answer_remembers_its_account(main_analysis):
    for model in (FakeModel(GOOD), FakeModel(ModelError("ИИ не запущен."))):
        assert explain(main_analysis, ACCOUNT, model).account == ACCOUNT
    assert ask(main_analysis, ACCOUNT, "Кто такой ACC9999?", FakeModel(GOOD)).account == ACCOUNT


def test_templates_pass_the_same_check(main_analysis):
    """Шаблон пишем мы сами, но и в нём не должно быть лишнего. Заодно проверяем факты всех счетов."""
    for account in main_analysis.accounts["account"]:
        text = template_text(main_analysis, account)
        assert check_answer(text, collect_facts(main_analysis, account)) == [], text


def test_thinking_is_removed(main_analysis):
    result = explain(main_analysis, ACCOUNT, FakeModel(f"<think>ACC0999?</think>\n{GOOD}"))
    assert result.text == GOOD


@pytest.mark.parametrize("content, text", [
    (json.dumps({"answer": f" {GOOD}\n"}), GOOD), (GOOD, GOOD), ('{"answer": "оборв', '{"answer": "оборв'),
    ('{"other": 1}', '{"other": 1}'), ('{"answer": 5}', '{"answer": 5}'), ("[]", "[]"),
])
def test_reading_the_form(content, text):
    assert read_answer(content) == text


def test_numbers_and_names_are_read_separately():
    names, numbers, dates, measures = read_all("T1: 2,4 раза, 12:14, 1 200,50 ₸, 3 млн")
    assert names == {"T1", "12:14"} and numbers == {2.4, 1200.5, 3_000_000}
    assert dates == set() and measures == {(2.4, "раз"), (1200.5, "₸"), (3_000_000, "₸")}


def test_unknown_account(main_analysis):
    with pytest.raises(ValueError, match="НЕТ"):
        explain(main_analysis, "НЕТ", FakeModel(GOOD))


@pytest.fixture
def ollama_double(monkeypatch):
    """Маленький сервер, который отвечает в том же формате, что и настоящая Ollama."""
    seen = {"reply": json.dumps({"message": {"role": "assistant", "content": GOOD}}), "status": 200, "delay": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            time.sleep(seen["delay"])
            self.send_response(seen["status"])
            self.end_headers()
            self.wfile.write(seen["reply"].encode("utf-8"))

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("TRACE_AI_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("TRACE_AI_MODEL", "проверка")
    yield seen
    server.shutdown()
    server.server_close()


def test_request_to_ollama(main_analysis, ollama_double):
    assert explain(main_analysis, ACCOUNT).source == "model"
    assert ollama_double["path"] == "/api/chat"
    body = ollama_double["body"]
    assert body["model"] == "проверка" and body["stream"] is False and body["think"] is False
    assert body["format"]["required"] == ["answer"]  # без формы qwen3:4b рассуждает вслух и не успевает ответить


def test_topic_request_to_ollama(main_analysis, ollama_double):
    ollama_double["reply"] = json.dumps({"message": {"content": json.dumps({"answer": "ночь"})}})
    assert ask(main_analysis, ACCOUNT, "Что было, пока все спали?").note == "Тема вопроса: ночь."
    assert "ночь" in ollama_double["body"]["format"]["properties"]["answer"]["enum"]


def test_answer_in_the_form(main_analysis, ollama_double):
    ollama_double["reply"] = json.dumps({"message": {"content": json.dumps({"answer": GOOD})}})
    assert explain(main_analysis, ACCOUNT).text == GOOD


def test_memory_is_freed_from_time_to_time(ollama_double, monkeypatch):
    """Ollama помнит каждый запрос, и на 16 ГБ памяти это быстро кончается."""
    monkeypatch.setattr(assistant, "REQUESTS", itertools.count(1))
    kept = []
    for _ in range(2 * c.AI_UNLOAD_EVERY):
        assistant.ask_ollama([{"content": "Факты"}])
        kept.append(ollama_double["body"]["keep_alive"])
    assert [number for number, keep in enumerate(kept, start=1) if keep == 0] == [c.AI_UNLOAD_EVERY, 2 * c.AI_UNLOAD_EVERY]


@pytest.fixture
def cold(monkeypatch):
    """Как после запуска программы: модель ещё не грели."""
    monkeypatch.setitem(assistant.WARM, "until", 0.0)
    monkeypatch.setattr(assistant, "REQUESTS", itertools.count(1))


def wait_for_warm_up():
    for thread in threading.enumerate():
        if getattr(thread, "_target", None) is assistant.read_rules:
            thread.join(timeout=20)


def test_warm_up_reads_the_rules_once(ollama_double, cold, monkeypatch):
    sent, real = [], assistant.ask_ollama
    monkeypatch.setattr(assistant, "ask_ollama", lambda *args, **more: (real(*args, **more), sent.append(ollama_double["body"])))
    for _ in range(3):
        warm_up()
    wait_for_warm_up()
    warm_up()
    wait_for_warm_up()
    assert [body["messages"][0]["content"] for body in sent] == [assistant.TOPIC_RULES, assistant.RULES]
    assert all(body["keep_alive"] == "30m" and body["options"]["num_predict"] == 1 for body in sent)
    assert next(assistant.REQUESTS) == 1  # прогрев не приближает выгрузку модели


def test_warm_up_begins_like_a_real_request(main_analysis, ollama_double, cold):
    """Прочитанное заранее пригодится, только если настоящий запрос начинается так же и с теми же настройками."""
    assistant.read_rules()
    warm = ollama_double["body"]
    explain(main_analysis, ACCOUNT)
    real = ollama_double["body"]
    assert real["messages"][0] == warm["messages"][0]
    assert real["messages"][1]["content"].startswith(warm["messages"][1]["content"])
    assert real["options"]["num_ctx"] == warm["options"]["num_ctx"]


def test_warm_up_is_possible_again_after_the_memory_is_freed(ollama_double, cold):
    assistant.read_rules()
    assert assistant.WARM["until"] > time.monotonic()
    for _ in range(c.AI_UNLOAD_EVERY):
        assistant.ask_ollama([{"content": "Факты"}])
    assert ollama_double["body"]["keep_alive"] == 0 and assistant.WARM["until"] == 0


def test_warm_up_without_ollama_is_quiet(cold, monkeypatch, capfd):
    monkeypatch.setenv("TRACE_AI_URL", "http://127.0.0.1:9")
    start = time.monotonic()
    assert warm_up() is None and time.monotonic() - start < 1
    wait_for_warm_up()
    assert capfd.readouterr() == ("", "")


def test_second_attempt_is_not_a_copy_of_the_first(ollama_double):
    temperatures = []
    for text in ("Факты", f"Факты\n{assistant.RETRY}: в фактах нет: 7."):
        assistant.ask_ollama([{"content": text}])
        temperatures.append(ollama_double["body"]["options"]["temperature"])
    assert temperatures[0] == 0 < temperatures[1]


def test_slow_model_gives_the_template(main_analysis, ollama_double, monkeypatch):
    monkeypatch.setenv("TRACE_AI_TIMEOUT", "0.3")
    ollama_double["delay"] = 0.8
    result = explain(main_analysis, ACCOUNT)
    assert result.source == "template" and result.note == "ИИ не успел ответить."


@pytest.mark.parametrize("reply, status", [("не JSON", 200), ("{}", 200), ("[]", 200), ('{"error": "нет модели"}', 404)])
def test_strange_replies_give_the_template(main_analysis, ollama_double, reply, status):
    ollama_double.update(reply=reply, status=status)
    result = explain(main_analysis, ACCOUNT)
    assert result.source == "template"
    assert result.note == ("Модель проверка не скачана." if status == 404 else "ИИ ответил в непонятном виде.")
