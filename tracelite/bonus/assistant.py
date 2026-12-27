"""Бонус «ИИ-следователь»: объясняет счёт словами и отвечает на вопросы.

Модель ничего не считает и не решает. Она получает готовые факты и пересказывает их.
Ответ сверяет с фактами answer_check.py. Нашлось лишнее: вместо ответа показываем шаблон.
"""
import json
import os
import re
from dataclasses import dataclass, field
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from .. import config as c
from ..words import clock, count, day, minutes, money, transfers, without_invisible
from .answer_check import Facts, Operation, check_answer, find_names, read_all
from .report import account_transactions, find_account

MODEL, TEMPLATE = "model", "template"
LABELS = {MODEL: "Черновик для аналитика", TEMPLATE: "Шаблон, без ИИ"}

RULES = """Ты помогаешь банковскому аналитику разобраться в переводах одного счёта.
Отвечай по-русски, простыми словами, от трёх до шести коротких предложений.
Используй только факты из сообщения. Ничего не придумывай, не складывай и не округляй.
Номера операций, счета, суммы и время переписывай точно так, как они написаны в фактах, числа пиши цифрами.
Обязательно назови хотя бы одну операцию по номеру, например в скобках после суммы.
Если ответа в фактах нет, напиши только одну фразу: «В данных нет ответа на этот вопрос».
Оценка это подсказка, а не доказательство: никого не обвиняй и не советуй наказывать."""

EXPLAIN = "Объясни, почему у счёта такая оценка и что аналитику проверить первым."


@dataclass
class Answer:
    text: str
    source: str     # "model" или "template"
    label: str      # подпись под ответом, показывать обязательно
    note: str = ""  # почему показан шаблон, а не ответ модели
    account: str = ""  # о каком счёте ответ: в досье чужого дела он не попадёт
    operations: list = field(default_factory=list)  # что посчитала программа об операциях из ответа


class ModelError(Exception):
    """Модель недоступна или ответила непонятно."""


def explain(analysis, account, model=None):
    """Кнопка «Объясни этот счёт»."""
    facts = collect_facts(analysis, account)
    return answer(facts, EXPLAIN, template_text(analysis, account), model)


def ask(analysis, account, question, model=None):
    """Свободный вопрос аналитика о счёте."""
    question = question.strip()[:c.AI_MAX_QUESTION]
    if not question:
        return explain(analysis, account, model)
    names = [*analysis.accounts["account"], *analysis.tx["transaction_id"], *(case["id"] for case in analysis.cases)]
    question = right_case(question, names)
    facts = collect_facts(analysis, account, question)
    unknown = unknown_ids(question, facts.text)
    if unknown:  # модель тут не нужна: мы и так знаем, что ответа нет
        text = f"В данных нет ответа: среди фактов о счёте {account} не встречается {', '.join(unknown)}."
        return Answer(text, TEMPLATE, LABELS[TEMPLATE], "В вопросе есть номер, которого нет в фактах.", account)
    known = ["Без ИИ на свободный вопрос не ответить. Вот что известно.", *named_operations(question, facts),
             template_text(analysis, account)]
    return answer(facts, question, "\n".join(known), model)


def named_operations(text, facts):
    """Готовые строки об операциях, которые названы в тексте. Их считает программа, поэтому они всегда верны."""
    return [facts.operations[name].line for name in find_names(text, facts.operations)]


def answer(facts, question, fallback, model):
    """Две попытки спросить модель. Не вышло: честно показываем шаблон."""
    model = model or ask_ollama
    messages = [{"role": "system", "content": RULES},
                {"role": "user", "content": f"Факты:\n{facts.text}\n\nВопрос аналитика: {question}"}]
    note = ""
    for _ in range(c.AI_ATTEMPTS):
        try:
            text = right_case(clean(model(messages)), [*facts.accounts, *facts.operations])
        except ModelError as error:
            note = str(error)
            break  # модель не запущена или не успела: второй раз будет то же самое
        problems = check_answer(text, facts)
        if not problems:
            return Answer(text, MODEL, LABELS[MODEL], "", facts.account, named_operations(text, facts))
        note = "Ответ ИИ не прошёл проверку: " + "; ".join(problems) + "."
        messages = messages[:2] + [
            {"role": "assistant", "content": text},
            {"role": "user", "content": f"Ошибка: {'; '.join(problems)}. Ответь заново, только по фактам."}]
    lines = [line for line in named_operations(fallback, facts) if line not in fallback]
    return Answer(fallback, TEMPLATE, LABELS[TEMPLATE], note, facts.account, lines)


def clean(text):
    """Убирает «размышления», которые некоторые модели пишут перед ответом, и невидимые знаки внутри слов."""
    return without_invisible(re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)).strip()


def right_case(text, names):
    """«acc0148» -> «ACC0148»: регистр в номерах не важен ни в вопросе, ни в ответе."""
    names = {name for name in names if re.search(r"\d", name)}
    spelling = {name.upper(): name for name in names}
    return re.sub(r"\w+", lambda word: word[0] if word[0] in names else spelling.get(word[0].upper(), word[0]), text)


def unknown_ids(question, facts_text):
    """Номера вида ACC0001 из вопроса, которых нет в фактах."""
    names, known = read_all(question)[0], read_all(facts_text)[0]
    return sorted(name for name in names - known if re.search(r"\d", name) and re.search(r"[^\W\d_]", name))


# ---------- Факты ----------

def collect_facts(analysis, account, question=""):
    """Всё, что модели разрешено знать о счёте. Обычный текст, уже посчитанный правилами.

    Моделям плохо даётся счёт, поэтому минуты между шагами, проценты и количества считаем сами.
    """
    row = find_account(analysis, account)
    asked = set(re.findall(r"\w+", question)) - {account}
    lines = [
        f"Счёт: {account}. Оценка: {row['score']} из {c.MAX_SCORE}, {row['level']} риск. Роль: {row['role']}.",
        "Причины: " + "; ".join(row["reasons"]) + ".",
        f"Пришло: {transfers(row['n_in'])}, {money(row['sum_in'])}. "
        f"Ушло: {transfers(row['n_out'])}, {money(row['sum_out'])}. "
        f"Всего у счёта {transfers(row['n_in'] + row['n_out'])}.",
    ]
    cases = cases_with(analysis, account)
    cases.sort(key=lambda case: case["id"] not in asked)  # дело из вопроса должно попасть в факты
    shown_cases = cases[:c.AI_MAX_CASES]
    lines.append(f"Счёт есть в {count(len(cases), 'деле', 'делах', 'делах')}." if cases else "Счёта нет ни в одном деле.")
    for case in shown_cases:
        lines += case_facts(case, account)
    tx = account_transactions(analysis, account)
    chosen = choose_transactions(tx, asked)
    steps = [step["tx_id"] for case in shown_cases for step in case["steps"][:c.AI_MAX_STEPS]]
    shown = list(analysis.tx[analysis.tx["transaction_id"].isin({*steps, *chosen})].itertuples())
    operations = {t.transaction_id: read_operation(analysis, t) for t in shown}
    lines.append("Операции счёта:")
    lines += [f"- {operations[tx_id].line}; {operations[tx_id].reasons}" for tx_id in chosen]
    others = list(partners(analysis, tx, account, asked).itertuples())
    lines.append("Связанные счета:")
    lines += [f"- {a.account}: оценка {a.score}, {a.level} риск, {a.role}" for a in others]

    # Те же факты, но не текстом, а таблицами: по ним проверяется ответ.
    risks = {t.transaction_id: (t.risk_score, t.risk_level) for t in shown}
    risks |= {case["id"]: (case["score"], c.LEVEL_HIGH) for case in shown_cases}
    risks |= {a.account: (a.score, a.level) for a in others} | {account: (row["score"], row["level"])}
    roles = {a.account: {a.role} for a in others} | {account: {row["role"]}}
    for case in shown_cases:
        for name, role in case["roles"].items():
            roles.setdefault(name, set()).add(role)
    accounts = {a for t in operations.values() for a in (t.sender, t.receiver)} | {a.account for a in others}
    whole = [(row["sum_in"], row["sum_out"]), *(turnover(case, account) for case in shown_cases)]
    received = {got for got, _ in whole} | {t.amount for t in operations.values() if t.receiver == account}
    sent = {gave for _, gave in whole} | {t.amount for t in operations.values() if t.sender == account}
    return Facts("\n".join(lines), account, operations, accounts | {account}, risks, roles,
                 {round(x, 2) for x in received}, {round(x, 2) for x in sent})


def read_operation(analysis, t):
    when = t.timestamp
    return Operation(
        sender=t.sender_account, receiver=t.receiver_account, amount=float(t.amount),
        time=clock(when), date=f"{when.day}.{when.month:02d}",
        accounts={t.sender_account, t.receiver_account}.union(*(analysis.case(i)["accounts"] for i in t.case_ids)),
        reasons="; ".join(t.reasons),
        line=f"{t.transaction_id}, {day(when)} {when.year}, {clock(when)}: "
             f"{t.sender_account} отправил {money(t.amount)} на {t.receiver_account}; оценка {t.risk_score}")


def turnover(case, account):
    """Сколько счёт получил и сколько отправил внутри дела."""
    got = sum(step["amount"] for step in case["steps"] if step["receiver"] == account)
    return got, sum(step["amount"] for step in case["steps"] if step["sender"] == account)


def case_facts(case, account):
    steps = case["steps"]
    lines = [f"Дело {case['id']}: {case['title']}. Оценка дела {case['score']}. В деле {transfers(len(steps))} "
             f"и {count(len(case['accounts']), 'счёт', 'счёта', 'счетов')}. Роль счёта в деле: {case['roles'][account]}."]
    got, gave = turnover(case, account)
    if got and gave:
        lines.append(f"В этом деле счёт получил {money(got)} и отправил {money(gave)}, "
                     f"это {round(100 * gave / got)}% полученного.")
    lines.append("Шаги:")
    before = None
    for number, step in enumerate(steps[:c.AI_MAX_STEPS], start=1):
        pause = f" ({pause_text(before, step['time'])})" if before is not None else ""
        lines.append(f"- шаг {number}, {step['tx_id']}, {step['text']}{pause}")
        before = step["time"]
    return lines


def pause_text(before, now):
    """Сколько прошло после прошлого шага. Считаем по часам и минутам, которые видны на экране."""
    spent = int((now.floor("min") - before.floor("min")).total_seconds() // 60)
    hours, rest = divmod(spent, 60)
    if hours < 2:
        return f"через {minutes(spent)} после прошлого шага"
    if hours < 48:
        return f"через {count(hours, 'час', 'часа', 'часов')} {minutes(rest)} после прошлого шага"
    return f"через {count(hours // 24, 'день', 'дня', 'дней')} после прошлого шага"


def choose_transactions(tx, asked):
    """Номера операций: сначала те, о которых спросили, потом самые рискованные."""
    named = tx[tx[["transaction_id", "sender_account", "receiver_account"]].isin(asked).any(axis=1)]
    first = [*named["transaction_id"].head(c.AI_MAX_TRANSACTIONS), *tx["transaction_id"].head(c.AI_MAX_TRANSACTIONS)]
    return list(dict.fromkeys(first))


def cases_with(analysis, account):
    return [case for case in analysis.cases if account in case["accounts"]]


def partners(analysis, tx, account, asked):
    """Соседи счёта: сначала те, о ком спросили, потом самые рискованные."""
    names = (set(tx["sender_account"]) | set(tx["receiver_account"])) - {account}
    near = analysis.accounts[analysis.accounts["account"].isin(names)]
    order = (~near["account"].isin(asked)).sort_values(kind="stable").index
    return near.loc[order].head(c.AI_MAX_PARTNERS)


def template_text(analysis, account):
    """Объяснение без ИИ: те же факты, расставленные по готовым фразам."""
    row = find_account(analysis, account)
    parts = [f"Счёт {account}: оценка {row['score']} из {c.MAX_SCORE}, {row['level']} риск. Роль: {row['role']}.",
             "Почему: " + "; ".join(row["reasons"]) + "."]
    cases = cases_with(analysis, account)
    if cases:
        listed = "; ".join(f"{case['id']} «{case['title']}»" for case in cases[:c.AI_MAX_CASES])
        parts.append(f"Счёт есть в {count(len(cases), 'деле', 'делах', 'делах')}: {listed}.")
    tx = account_transactions(analysis, account)
    risky = tx[tx["risk_score"] >= c.MEDIUM_FROM]["transaction_id"].head(3).tolist()
    if risky:
        parts.append(f"Проверку начните с операций: {', '.join(risky)}.")
    else:
        top = tx.iloc[0]
        parts.append(f"Тревожных операций у счёта нет. Больше всего баллов у {top['transaction_id']}: "
                     f"оценка {top['risk_score']}.")
    return "\n".join(parts)


# ---------- Ollama ----------

def ask_ollama(messages):
    """Запрос к модели на этом же компьютере. Данные никуда не уходят."""
    url = os.environ.get("TRACE_AI_URL", c.AI_URL).rstrip("/") + "/api/chat"
    body = {
        "model": os.environ.get("TRACE_AI_MODEL", c.AI_MODEL), "messages": messages,
        "stream": False, "think": False,
        "options": {"temperature": 0, "num_ctx": c.AI_CONTEXT, "num_predict": c.AI_MAX_ANSWER},
    }
    try:
        timeout = float(os.environ.get("TRACE_AI_TIMEOUT", c.AI_TIMEOUT))
        request = Request(url, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
        opener = build_opener(ProxyHandler({}))  # без прокси: адрес локальный
        with opener.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))["message"]["content"]
    except HTTPError as error:
        missing = error.code == 404  # так Ollama отвечает, когда такой модели у неё нет
        raise ModelError(f"Модель {body['model']} не скачана." if missing else "ИИ ответил ошибкой.") from error
    except (OSError, HTTPException) as error:
        # Не дождались ответа: TimeoutError. Не смогли даже подключиться: URLError.
        raise ModelError("ИИ не успел ответить." if isinstance(error, TimeoutError) else "ИИ не запущен.") from error
    except (ValueError, KeyError, TypeError) as error:
        raise ModelError("ИИ ответил в непонятном виде.") from error
