"""Настоящую модель тесты не вызывают: её место занимают поддельные ответы."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from tracelite.api import ask, explain
from tracelite.bonus.answer_check import check_answer, read_all
from tracelite.bonus.assistant import ModelError, collect_facts, template_text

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


def test_second_attempt_can_fix_the_answer(main_analysis):
    model = FakeModel("Деньги ушли на ACC0999.", GOOD)
    result = explain(main_analysis, ACCOUNT, model)
    assert result.source == "model" and result.text == GOOD
    assert "ACC0999" in model.asked[1][-1]["content"]  # модели сказали, в чём ошибка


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
    result = ask(main_analysis, ACCOUNT, "Куда ушли деньги?")
    assert result.source == "template" and result.text.startswith("Без ИИ на свободный вопрос не ответить")


def test_unavailable_model_is_asked_once(main_analysis):
    """Модель не запущена или думала минуту впустую: вторая попытка только заставит ждать."""
    model = FakeModel(ModelError("ИИ не успел ответить."), GOOD)
    assert explain(main_analysis, ACCOUNT, model).note == "ИИ не успел ответить." and len(model.asked) == 1


def test_question_about_unknown_account_does_not_reach_the_model(main_analysis):
    model = FakeModel(GOOD)
    result = ask(main_analysis, ACCOUNT, "Как счёт связан с ACC9999?", model)
    assert model.asked == [] and "нет ответа" in result.text and result.source == "template"


def test_question_about_an_operation_outside_the_first_twenty(main_analysis):
    """У магазина 35 операций, а в факты входят 20. Названную в вопросе операцию добавляем всегда."""
    assert "T000449" not in collect_facts(main_analysis, "ACC0006").text
    model = FakeModel("По T000449 счёт ACC0006 получил 7 130 ₸ от ACC0078.")
    result = ask(main_analysis, "ACC0006", "Расскажи про операцию T000449", model)
    assert result.source == "model" and "ACC0078 отправил 7 130 ₸ на ACC0006" in model.asked[0][1]["content"]
    result = ask(main_analysis, "ACC0006", "Расскажи про операцию T000449", FakeModel(ModelError("ИИ не запущен.")))
    assert "ACC0078 отправил 7 130 ₸ на ACC0006" in result.text  # ответ есть и без ИИ


def test_case_of_letters_does_not_matter(main_analysis):
    model = FakeModel("Счёт acc0162 получил 464 900 ₸ от ACC0148 (t000744).")
    result = ask(main_analysis, ACCOUNT, "Что с acc0148 и t000744?", model)
    assert "Что с ACC0148 и T000744?" in model.asked[0][1]["content"]
    assert result.source == "model" and result.text == "Счёт ACC0162 получил 464 900 ₸ от ACC0148 (T000744)."


def test_answer_remembers_its_account(main_analysis):
    for model in (FakeModel(GOOD), FakeModel(ModelError("ИИ не запущен."))):
        assert explain(main_analysis, ACCOUNT, model).account == ACCOUNT
    assert ask(main_analysis, ACCOUNT, "Кто такой ACC9999?", FakeModel(GOOD)).account == ACCOUNT


def test_question_reaches_the_model(main_analysis):
    model = FakeModel(GOOD)
    assert ask(main_analysis, ACCOUNT, "Кому ушли деньги?", model).source == "model"
    assert "Кому ушли деньги?" in model.asked[0][1]["content"]


def test_templates_pass_the_same_check(main_analysis):
    """Шаблон пишем мы сами, но и в нём не должно быть лишнего. Заодно проверяем факты всех счетов."""
    for account in main_analysis.accounts["account"]:
        text = template_text(main_analysis, account)
        assert check_answer(text, collect_facts(main_analysis, account)) == [], text


def test_thinking_is_removed(main_analysis):
    result = explain(main_analysis, ACCOUNT, FakeModel(f"<think>ACC0999?</think>\n{GOOD}"))
    assert result.text == GOOD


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
    assert ollama_double["body"]["model"] == "проверка" and ollama_double["body"]["stream"] is False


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
