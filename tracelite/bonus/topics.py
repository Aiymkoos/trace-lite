"""Ответы на вопросы о счёте. Модель только выбирает тему из TOPICS, а ответ собирает программа.

Когда модель писала ответы сама, на новых счетах в каждом четвёртом была неточность.
Чтобы добавить тему, напишите функцию (analysis, account) -> текст и строку в TOPICS.
"""
import re

import pandas as pd

from .. import config as c
from ..words import capital, city_name, clock, count, day, money, transfers
from .answer_check import find_names
from .facts import (case_title, cases_with, first_and_last, first_operation, first_to_check, in_full, lines_about,
                    main_partners, night_operations, night_text, operation_line, partners_text, pause_text, some,
                    template_text)
from .report import account_transactions, find_account

CHANNELS = {"card": "карта", "mobile": "приложение", "web": "сайт", "atm": "банкомат"}


def history(analysis, account):
    """Операции счёта по порядку: все, только входящие, только исходящие."""
    tx = account_transactions(analysis, account).sort_values("timestamp", kind="stable")
    return tx, tx[tx["receiver_account"] == account], tx[tx["sender_account"] == account]


def rows(tx):
    return list(tx.itertuples())


def score(analysis, account):
    row = find_account(analysis, account)
    return (f"Оценка счёта {account}: {row['score']} из {c.MAX_SCORE}, {row['level']} риск. Роль: {row['role']}.\n"
            f"Причины: {in_full('; '.join(row['reasons']))}.\n"
            f"Средний риск начинается с {c.MEDIUM_FROM} баллов, высокий с {c.HIGH_FROM}.")


def money_in(analysis, account):
    _, came, _ = history(analysis, account)
    return partners_text("от", came, "sender_account", main_partners(came, "sender_account")) + largest(came)


def money_out(analysis, account):
    _, _, went = history(analysis, account)
    return partners_text("на", went, "receiver_account", main_partners(went, "receiver_account")) + largest(went)


def largest(tx):
    if tx.empty:
        return ""
    top = tx.sort_values("amount", ascending=False, kind="stable")
    return f"\nСамый крупный перевод: {operation_line(rows(top)[0])}."


def total(analysis, account):
    tx, came, went = history(analysis, account)
    return (f"Всего у счёта {transfers(len(tx))}. Пришло: {transfers(len(came))}, {money(came['amount'].sum())}. "
            f"Ушло: {transfers(len(went))}, {money(went['amount'].sum())}.{largest(tx)}")


def first(analysis, account):
    return first_or_last(analysis, account, 0)


def last(analysis, account):
    return first_or_last(analysis, account, -1)


def first_or_last(analysis, account, place):
    by_time = rows(history(analysis, account)[0])
    if len(by_time) == 1:
        return f"У счёта всего один перевод: {operation_line(by_time[0])}."
    return first_and_last(by_time)[place]


def night(analysis, account):
    by_time = rows(history(analysis, account)[0])
    if not night_operations(by_time):
        return f"Ночью (с {c.NIGHT_FROM} до {c.NIGHT_TO} часов) у счёта {account} переводов нет."
    return night_text(by_time)


def order(analysis, account):
    """Что было раньше и как быстро полученные деньги ушли дальше."""
    _, came, went = history(analysis, account)
    if came.empty or went.empty:
        lines = [f"Деньги {'на счёт не приходили' if came.empty else 'со счёта не уходили'}.",
                 first(analysis, account), last(analysis, account)]
        return "\n".join(dict.fromkeys(lines))  # у единственного перевода обе строки одинаковые
    starts = sorted([(rows(came)[0], "пришли"), (rows(went)[0], "ушли")], key=lambda start: start[0].timestamp)
    lines = [f"{when} деньги {what}: {operation_line(t)}." for when, (t, what) in zip(("Сначала", "Потом"), starts)]
    sent_on = [text for case in cases_with(analysis, account) if (text := pause_in_case(case, account))]
    return "\n".join(lines + (sent_on or ["Дел, где счёт получил деньги и отправил их дальше, программа не нашла."]))


def pause_in_case(case, account):
    """«В деле D05 деньги пришли в 12:14 (T000744) и ушли дальше через 27 минут, в 12:41 (T000748).»"""
    came = None
    for step in case["steps"]:  # шаги идут по времени
        if step["sender"] == account and came:
            return (f"В деле {case['id']} деньги пришли {day(came['time'])} в {clock(came['time'])} ({came['tx_id']}) "
                    f"и ушли дальше {pause_text(came['time'], step['time'])}, в {clock(step['time'])} ({step['tx_id']}).")
        if step["receiver"] == account:
            came = step
    return ""


def riskiest(analysis, account):
    tx = account_transactions(analysis, account)  # самые рискованные сверху
    top = rows(tx)[0]
    same = tx["transaction_id"][tx["risk_score"] == top.risk_score].tolist()[1:]
    text = "" if top.risk_score >= c.MEDIUM_FROM else "Тревожных операций у счёта нет. "
    text += f"Самая высокая оценка у операции {operation_line(top)}."
    if top.risk_score:
        text += f"\nПричины: {in_full('; '.join(top.reasons))}."
        text += f"\nТакая же оценка у {some(same, c.AI_NAMES)}." if same else ""
    return text


def what_to_check(analysis, account):
    tx = account_transactions(analysis, account)
    start = first_operation(analysis, account, tx)["transaction_id"]
    then = [name for name in tx["transaction_id"][tx["risk_score"] >= c.MEDIUM_FROM] if name != start]
    return first_to_check(analysis, account, tx) + (f"\nПотом посмотрите {some(then, c.AI_NAMES)}." if then else "")


def in_cases(analysis, account):
    cases = cases_with(analysis, account)
    if not cases:
        return "Счёта нет ни в одном деле: схем с ним программа не нашла."
    return "\n".join([f"Счёт есть в {count(len(cases), 'деле', 'делах', 'делах')}."]
                     + [case_text(case, account) for case in cases])


def case_text(case, account):
    text = f"Дело {case['id']}: {case_title(case)}. Оценка дела {case['score']}."
    if account not in case["accounts"]:
        return f"{text} Счёта {account} в этом деле нет."
    mine = [step["tx_id"] for step in case["steps"] if account in (step["sender"], step["receiver"])]
    return f"{text} Роль счёта: {case['roles'][account]}, его операции: {some(mine, c.AI_NAMES)}."


def neighbours(analysis, account):
    tx, came, went = history(analysis, account)
    sides = pd.concat([came["sender_account"], went["receiver_account"]])  # второй участник каждого перевода
    near = analysis.accounts[analysis.accounts["account"].isin(sides)]
    lines = [f"Счёт связан переводами с {count(len(near), 'счётом', 'счетами', 'счетами')}. Самые рискованные:"]
    for other in near.head(c.AI_NAMES).itertuples():
        ids = tx["transaction_id"][sides.reindex(tx.index) == other.account].tolist()
        lines.append(f"- {other.account}: оценка {other.score}, {other.level} риск, {other.role}. "
                     f"Между ними {transfers(len(ids))}: {some(ids, 3)}.")
    return "\n".join(lines)


def age(analysis, account):
    _, _, went = history(analysis, account)
    if went.empty:
        return "Возраст счёта в данных есть только у отправителя, а этот счёт ничего не отправлял. Ответа в данных нет."
    t = rows(went)[-1]
    days, opened = t.sender_account_age_days, t.timestamp - pd.Timedelta(days=t.sender_account_age_days)
    new = f" Программа считает новым счёт моложе {c.NEW_ACCOUNT_DAYS} дней." if days < c.NEW_ACCOUNT_DAYS else ""
    return (f"На день последнего своего перевода ({t.transaction_id}, {day(t.timestamp)} {t.timestamp.year}) счёту "
            f"было {count(days, 'день', 'дня', 'дней')}. Значит, открыт он примерно {day(opened)} {opened.year}.{new}")


def places(analysis, account):
    """Город и канал в файле относятся к отправителю, поэтому о получателе по ним судить нельзя."""
    _, came, went = history(analysis, account)
    if went.empty:
        return ("Город и способ перевода в данных есть только у отправителя, а этот счёт ничего не отправлял.\n"
                f"Ему переводили из городов: {tally(came, 'city')}.")
    return (f"Счёт отправлял деньги из городов: {tally(went, 'city')}. Город получателя в данных не указан.\n"
            f"Способы: {tally(went.assign(channel=went['channel'].replace(CHANNELS)), 'channel')}.")


def tally(tx, column):
    """«Актобе (2 перевода, например T000581), Шымкент (1 перевод, T000583)»: сначала то, что чаще."""
    names = tx[column].map(city_name) if column == "city" else tx[column]
    groups = sorted(tx.groupby(names)["transaction_id"], key=lambda group: -len(group[1]))
    return ", ".join(f"{name} ({transfers(len(ids))}, {'например ' if len(ids) > 1 else ''}{ids.iloc[0]})"
                     for name, ids in groups)


def guilt(analysis, account):
    return ("Опасен ли счёт, виноват ли кто-то и можно ли ему верить, решает человек. Вот что известно.\n"
            + template_text(analysis, account))


def balance(analysis, account):
    return ("В данных нет ответа на этот вопрос: остаток на счёте там не указан. Известно, сколько пришло и ушло.\n"
            + total(analysis, account))


def not_in_data(analysis, account):
    return ("В данных нет ответа на этот вопрос. Там есть переводы, города и возраст счетов. "
            "Спросите, например, откуда деньги, куда они ушли или что проверить первым.")


# Тема -> как объяснить её модели (с примерами вопросов) и какая функция отвечает.
TOPICS = {
    "оценка": ("почему такая оценка, балл, риск, какие признаки сработали, почему счёт подозрителен, что в нём необычного. "
               "«за что столько баллов», «чем он не понравился программе», «Бұл шот неге күдікті?»", score),
    "откуда деньги": ("от кого пришли деньги, кто отправитель, кто перевёл больше всех, сколько пришло, "
                      "чей перевод на счёт самый большой. "
                      "«кто давал ему деньги», «с каких счетов падали деньги», «Ақшаны кім салды?»", money_in),
    "куда деньги": ("кому и куда ушли деньги, кто получатель, сколько ушло, кто получил больше всех. "
                    "«кому он всё раскидал», «на какие счета выводил», «Ақшаны кімге аударды?»", money_out),
    "сколько всего": ("сколько всего переводов, оборот, сколько денег прошло через счёт, самая большая сумма. "
                      "«много ли операций», «сколько прокрутил за месяц», «Айналымы қанша?»", total),
    "первый перевод": ("какой перевод был самым первым, с чего начинается выписка. "
                       "«с какого перевода всё началось», «Алғашқы аударым қандай?»", first),
    "последний перевод": ("какой перевод был самым последним, чем кончается выписка. "
                          "«самая свежая операция», «чем всё закончилось», «Соңғы аударым қашан?»", last),
    "ночь": ("были ли переводы ночью. «в три часа утра что-то было?», «Түнде аударым болды ма?»", night),
    "время и порядок": ("когда и через сколько минут деньги ушли дальше, что было раньше. "
                        "«сколько деньги пролежали на счёте», «быстро ли перевёл дальше», "
                        "«долго ли он держал их у себя», "
                        "«Ақша қанша уақыттан кейін кетті?»", order),
    "самая рискованная операция": ("какая операция самая подозрительная, есть ли подозрительные операции. "
                                   "«самый странный перевод», «у какой операции выше балл», «Ең күдікті аударым қайсы?»", riskiest),
    "что проверить": ("с чего начать проверку, что смотреть первым, что и в каком порядке делать, совет аналитику. "
                      "«куда копать», «с какой операции начать разбор», «Тексеруді неден бастау керек?», "
                      "«Бірінші қайсысын қарау керек?»", what_to_check),
    "дела": ("в какие дела попал счёт, в какой он схеме, участвовал ли в цепочке или круге. "
             "«есть ли тут цепочка, круг или кольцо», «Бұл шот қандай іске қатысты?», "
             "«Ол бір схемаға кірген бе?»", in_cases),
    "связи": ("с какими счетами связан. "
              "«кто в его окружении», «есть ли среди контактов рискованные», «Кімдермен байланысты?»", neighbours),
    "возраст": ("как давно открыт сам счёт, новый ли он. «давно ли он клиент», «Шотқа неше күн болды?», "
                "«Шот көптен бері бар ма?»", age),
    "город и способ": ("в каких городах были переводы, через приложение, сайт, карту или банкомат. "
                       "«откуда географически», «Қай қалада аударған?»", places),
    "вина": ("виноват ли человек, вор он или жертва, можно ли ему верить. "
             "«он в этом замешан?», «сам придумал или его заставили», «Ол кінәлі ме?»", guilt),
    # Четыре темы, на которые в данных ответа нет. Одну общую тему модель путала с другими.
    "остаток": ("баланс, сколько денег осталось на счёте, все ли деньги ушли. "
                "«сколько сейчас лежит на счёте», «Шотта қанша ақша қалды?»", balance),
    "владелец": ("имя, сколько лет человеку, адрес, телефон, работа, зарплата владельца, его банк и устройство. "
                 "«где он живёт», «с какого устройства заходил», «Иесі қайда тұрады?»", not_in_data),
    "цель": ("зачем владелец это сделал, на что потратил деньги. «что он купил», «Не үшін аударды?»", not_in_data),
    "другое": ("просьбы не о счёте. «расскажи анекдот», «переведи на английский», «Ауа райы қандай?»", not_in_data),
}

# Темы для списка на экране: без «вины» и без четырёх тем, на которые в данных ответа нет.
TOPIC_NAMES = [topic for topic in TOPICS if topic not in ("вина", "остаток", "владелец", "цель", "другое")]


# ---------- Вопросы, где назван номер ----------

def known_names(analysis):
    """Номера операций, счетов и дел. Короткое число номером не считаем: в вопросе оно может значить что угодно."""
    names = [*analysis.accounts["account"], *analysis.tx["transaction_id"], *(case["id"] for case in analysis.cases)]
    return {name for name in names if re.search(r"\d", name) and not re.fullmatch(r"\d{1,5}", name)}


def answer_by_names(analysis, account, question):
    """Что известно о номерах из вопроса. Если номеров нет, вернёт пустую строку."""
    names = known_names(analysis)
    found = [name for name in find_names(question, names) if name != account]
    parts = [answer_by_name(analysis, account, name) for name in found[:c.AI_NAMES]]
    unknown = sorted(set(re.findall(r"[^\W\d_]+\d\w*", question)) - names)
    if unknown:
        parts.append(f"В данных нет ответа: в файле не встречается {', '.join(unknown)}.")
    return "\n".join(parts)


def answer_by_name(analysis, account, name):
    if case := analysis.case(name):
        return case_text(case, account)
    if lines := lines_about(analysis, name):
        t = analysis.tx[analysis.tx["transaction_id"] == name].iloc[0]
        reasons = f" Причины: {in_full('; '.join(t['reasons']))}." if t["reasons"] else ""
        cases = f" Дело: {', '.join(t['case_ids'])}." if t["case_ids"] else ""
        mine = account in (t["sender_account"], t["receiver_account"])
        return f"{lines[0]}.{reasons}{cases}" + ("" if mine else f" Счёт {account} в этой операции не участвует.")
    row, tx = find_account(analysis, name), account_transactions(analysis, account)
    ids = tx[(tx["sender_account"] == name) | (tx["receiver_account"] == name)]["transaction_id"].tolist()
    common = [case["id"] for case in cases_with(analysis, account) if name in case["accounts"]]
    between = f"между ним и {account} {transfers(len(ids))}: {some(ids, c.AI_NAMES)}" if ids else \
        f"прямых переводов между ним и {account} нет"
    return (f"{name}: оценка {row['score']} из {c.MAX_SCORE}, {row['level']} риск, {row['role']}. {capital(between)}."
            + (f" Общие дела: {', '.join(common)}." if common else ""))
