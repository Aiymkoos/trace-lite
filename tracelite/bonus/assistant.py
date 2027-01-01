"""Бонус «ИИ-следователь»: объясняет рискованный счёт словами и отвечает на вопросы.

«Объясни»: модель пересказывает готовые факты (facts.py), а её слова сверяет с ними answer_check.py.
Вопрос: модель называет только тему, а ответ собирает программа (topics.py).
Личные данные, которые программа узнала, до модели не доходят: их убирает personal.py.
"""
import itertools
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field, replace
from functools import partial
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from .. import config as c
from ..words import without_invisible
from .answer_check import check_answer
from .facts import collect_facts, lines_about, template_text
from .personal import Pseudonyms, hide_personal
from .questions import is_about_guilt, ready_topic, topic_by_words, without_blame
from .report import find_account
from .topics import TOPICS, answer_by_names, guilt, known_names

MODEL, TEMPLATE = "model", "template"
LABELS = {MODEL: "Черновик для аналитика", TEMPLATE: "Шаблон, без ИИ"}
TOPIC_LABEL = "Тему вопроса определил ИИ, ответ собрала программа"
PROGRAM_LABEL = "Ответ программы, без ИИ"

RULES = """Ты помогаешь банковскому аналитику разобраться в переводах одного счёта.
Отвечай по-русски, простыми словами, обычным текстом без списка. Нужны ровно три предложения:
«Счёт … получил оценку … из 100, потому что …». Причина тут только из строки «Причины», вместе с ролью счёта.
«Начать проверку лучше с операции …, где … отправил … ₸ на …».
«Её стоит проверить первой, потому что …». Причина тут из строки «С чего начать проверку», операцию не повторяй.
Не толкуй оценку операции и не пиши, какая она по счёту в цепочке.
Пересказывай только факты из сообщения. Ничего не придумывай, не складывай, не округляй и не сравнивай сам.
Не пиши, опасный счёт или безопасный и можно ли верить владельцу: это решает человек.
Номера операций, счета, суммы и время переписывай точно так, как они написаны в фактах, числа пиши цифрами.
Обязательно назови хотя бы одну операцию по номеру, например в скобках после суммы.
Оценка это подсказка, а не доказательство: никого не обвиняй и не советуй наказывать."""
EXPLAIN = "Объясни, почему у счёта такая оценка и с какой операции начать проверку."
RETRY = "Прошлый ответ не подошёл"

TOPIC_RULES = """Ты помогаешь аналитику банка. Определи, к какой теме относится вопрос о банковском счёте.
Вопрос может быть на русском или казахском, с опечатками. После описания темы в кавычках примеры вопросов.
Тему «вина» называй, только если спрашивают, виноват ли человек, жертва ли он или можно ли ему верить.
Темы:
""" + "\n".join(f"- {topic}: {about}" for topic, (about, _) in TOPICS.items())

# Просим ответ в форме {"answer": "..."}. Без этого qwen3:4b сначала долго рассуждает вслух, хотя мы просим
# не рассуждать ("think": False), и до самого ответа не доходит. В форме для темы можно назвать только тему из списка.
ANSWER_FORM = {"type": "string"}
TOPIC_FORM = {"type": "string", "enum": list(TOPICS)}


@dataclass
class Answer:
    text: str
    source: str     # кто написал текст: "model" или "template" (программа)
    label: str      # подпись под ответом, показывать обязательно
    note: str = ""  # пояснение: какая тема у вопроса или почему нет ответа модели
    account: str = ""  # о каком счёте ответ: в досье чужого дела он не попадёт
    operations: list = field(default_factory=list)  # что посчитала программа об операциях из ответа


class ModelError(Exception):
    """Модель недоступна или ответила непонятно."""


def explain(analysis, account, model=None):
    """Кнопка «Объясни этот счёт». Две попытки спросить модель, а не вышло: честно показываем шаблон."""
    if find_account(analysis, account)["level"] != c.LEVEL_HIGH:  # тут модель чаще ошибалась, а объяснять почти нечего
        return by_program(analysis, account, template_text(analysis, account),
                          "Объяснение без ИИ: у счёта нет высокого риска.")
    model = model or ask_ollama
    facts = collect_facts(analysis, account)
    secret = Pseudonyms(facts.accounts)  # счёт в файле мог быть назван телефоном или именем человека
    messages = [{"role": "system", "content": RULES},
                {"role": "user", "content": f"Факты:\n{secret.hide(facts.text)}\n\n{EXPLAIN}"}]
    note = ""
    for _ in range(c.AI_ATTEMPTS):
        try:
            text = right_case(secret.show(clean(model(messages))), [*facts.accounts, *facts.operations])
        except ModelError as error:
            note = str(error)
            break  # модель не запущена или не успела: второй раз будет то же самое
        problems = check_answer(text, facts)
        if not problems:
            return Answer(text, MODEL, LABELS[MODEL], "", account, lines_about(analysis, text))
        note = "Ответ ИИ не прошёл проверку: " + "; ".join(problems) + "."
        # Сам неверный ответ не показываем: увидев его, модель почти всегда писала то же самое.
        messages = [messages[0], {"role": "user", "content": f"{messages[1]['content']}\n\n{RETRY}: "
                                  f"{secret.hide('; '.join(problems))}. Ответь заново, только по фактам."}]
    return by_program(analysis, account, template_text(analysis, account), note)


def ask(analysis, account, question, model=None):
    """Свободный вопрос аналитика о счёте. Модель нужна, только чтобы понять, о чём он."""
    whole = question
    question = right_case(question.strip()[:c.AI_MAX_QUESTION], known_names(analysis))
    if not question:
        return explain(analysis, account, model)
    if topic := ready_topic(question):
        return answer_topic(analysis, account, topic)
    about = without_blame(question)   # «мошенническая схема» -> «схема»
    judge = " Мошенничество это или нет, решает человек." if about != question else ""
    question = about
    if is_about_guilt(question):  # на такое модель не отвечает
        return by_program(analysis, account, guilt(analysis, account), "На такой вопрос ИИ не отвечает.")
    if text := answer_by_names(analysis, account, question):
        return by_program(analysis, account, text, "Номер из вопроса программа нашла сама.")
    if topic := topic_by_words(question):
        answer = answer_topic(analysis, account, topic)
        return replace(answer, note=answer.note + judge)
    model = model or partial(ask_ollama, form=TOPIC_FORM)
    # Прячем во всём вопросе и только потом обрезаем: половину телефона по виду уже не узнать.
    safe, hidden = hide_personal(without_blame(whole.strip()))
    note = f"До отправки в ИИ скрыто: {', '.join(hidden)}." if hidden else ""
    try:
        topic = model([{"role": "system", "content": TOPIC_RULES},
                       {"role": "user", "content": f"Вопрос: {safe[:c.AI_MAX_QUESTION]}\nНазови одну тему."}])
        if topic not in TOPICS:
            raise ModelError("ИИ не понял вопрос.")
    except ModelError as error:
        text = "Без ИИ на свободный вопрос не ответить. Вот что известно.\n" + template_text(analysis, account)
        return by_program(analysis, account, text, f"{error} {note}".strip())
    answer = answer_topic(analysis, account, topic, TOPIC_LABEL)
    return replace(answer, note=f"{answer.note}{judge} {note}".strip())


def answer_topic(analysis, account, topic, label=PROGRAM_LABEL):
    """Ответ на тему из списка или с кнопки. Модель не нужна, поэтому он готов сразу."""
    if topic not in TOPICS:
        raise ValueError(f"Нет темы «{topic}». Есть: {', '.join(TOPICS)}.")
    write_answer = TOPICS[topic][1]
    return by_program(analysis, account, write_answer(analysis, account), f"Тема вопроса: {topic}.", label)


def by_program(analysis, account, text, note, label=LABELS[TEMPLATE]):
    lines = [line for line in lines_about(analysis, text) if line not in text]
    return Answer(text, TEMPLATE, label, note, account, lines)


def clean(text):
    """Убирает «размышления» перед ответом и невидимые знаки внутри слов."""
    return without_invisible(re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)).strip()


def right_case(text, names):
    """«acc0148» -> «ACC0148»: регистр в номерах не важен ни в вопросе, ни в ответе."""
    names = {name for name in names if re.search(r"\d", name)}
    spelling = {name.upper(): name for name in names}
    return re.sub(r"\w+", lambda word: word[0] if word[0] in names else spelling.get(word[0].upper(), word[0]), text)


# ---------- Ollama ----------

REQUESTS = itertools.count(1)  # сколько раз спросили модель
WARM = {"until": 0.0, "lock": threading.Lock()}  # до какого времени греть модель снова не нужно


def warm_up():
    """Готовит модель заранее, чтобы первый ответ пришёл быстрее. Работает в фоне и сразу возвращается."""
    with WARM["lock"]:
        if time.monotonic() < WARM["until"]:
            return  # модель уже греется или готова
        WARM["until"] = time.monotonic() + 60  # не вышло, например Ollama выключена: пробуем не чаще раза в минуту
    threading.Thread(target=read_rules, daemon=True).start()


def read_rules():
    """Модель загружается и читает правила, они в каждом запросе одни и те же."""
    try:
        for rules, start in ((TOPIC_RULES, "Вопрос: "), (RULES, "Факты:\n")):
            ask_ollama([{"role": "system", "content": rules}, {"role": "user", "content": start}], letters=1, keep=True)
        WARM["until"] = time.monotonic() + 60 * (c.AI_KEEP_MINUTES - 5)
    except ModelError:
        pass  # без ИИ экран работает как обычно


def ask_ollama(messages, form=ANSWER_FORM, letters=c.AI_MAX_ANSWER, keep=False):
    """Запрос к модели на этом же компьютере. Данные никуда не уходят."""
    unload = not keep and next(REQUESTS) % c.AI_UNLOAD_EVERY == 0
    if unload:
        WARM["until"] = 0.0  # после выгрузки модель можно снова прогреть
    url = os.environ.get("TRACE_AI_URL", c.AI_URL).rstrip("/") + "/api/chat"
    body = {
        "model": os.environ.get("TRACE_AI_MODEL", c.AI_MODEL), "messages": messages, "stream": False, "think": False,
        "format": {"type": "object", "properties": {"answer": form}, "required": ["answer"]},
        "keep_alive": 0 if unload else f"{c.AI_KEEP_MINUTES}m",
        # При температуре 0 вторая попытка слово в слово повторяла первую, поэтому ей даём больше свободы.
        "options": {"temperature": 0.7 if RETRY in messages[-1]["content"] else 0, "seed": 1,
                    "num_ctx": c.AI_CONTEXT, "num_predict": letters},
    }
    try:
        timeout = float(os.environ.get("TRACE_AI_TIMEOUT", c.AI_TIMEOUT))
        request = Request(url, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
        opener = build_opener(ProxyHandler({}))  # без прокси: адрес локальный
        with opener.open(request, timeout=timeout) as response:
            return read_answer(json.loads(response.read().decode("utf-8"))["message"]["content"])
    except HTTPError as error:
        missing = error.code == 404  # так Ollama отвечает, когда такой модели у неё нет
        raise ModelError(f"Модель {body['model']} не скачана." if missing else "ИИ ответил ошибкой.") from error
    except (OSError, HTTPException) as error:
        # Не дождались ответа: TimeoutError. Не смогли даже подключиться: URLError.
        raise ModelError("ИИ не успел ответить." if isinstance(error, TimeoutError) else "ИИ не запущен.") from error
    except (ValueError, KeyError, TypeError) as error:
        raise ModelError("ИИ ответил в непонятном виде.") from error


def read_answer(content):
    """Достаёт текст из {"answer": "..."}. Модель ответила не по форме: берём как есть, проверка всё равно строгая."""
    try:
        return json.loads(content)["answer"].strip()
    except (ValueError, KeyError, TypeError, AttributeError):
        return content
