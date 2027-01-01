"""Факты о счёте готовыми фразами: из них состоят ответы программы, и их же читает модель.

Здесь ничего не ищется и не оценивается: всё уже посчитали правила. Моделям плохо даётся счёт,
поэтому минуты между шагами, проценты и количества тоже пишем заранее.
"""
import re

from .. import config as c
from ..rules import is_night
from ..words import clock, count, day, minutes_between, money, span, transfers
from .answer_check import ORDER, Facts, Operation, find_names
from .report import account_transactions, find_account


def collect_facts(analysis, account):
    """Всё, что модели разрешено знать о счёте. Обычный текст, уже посчитанный правилами.

    Моделям плохо даётся счёт, поэтому минуты между шагами, проценты и количества считаем сами.
    """
    row = find_account(analysis, account)
    why, aside = split_reasons(row["reasons"])
    lines = [
        f"Счёт: {account}. Оценка: {row['score']} из {c.MAX_SCORE}, {row['level']} риск. Роль: {row['role']}.",
        f"Причины: {why}.",
        *([f"На оценку не повлияло: {aside}."] if aside else []),
        f"Всего у счёта {transfers(row['n_in'] + row['n_out'])}.",
    ]
    tx = account_transactions(analysis, account)
    came, went = tx[tx["receiver_account"] == account], tx[tx["sender_account"] == account]
    by_time = list(tx.sort_values("timestamp", kind="stable").itertuples())
    top_senders, top_receivers = main_partners(came, "sender_account"), main_partners(went, "receiver_account")
    lines += [partners_text("от", came, "sender_account", top_senders),
              *series_senders(analysis, account, row["reasons"], set(came["sender_account"])),
              partners_text("на", went, "receiver_account", top_receivers),
              *first_and_last(by_time), night_text(by_time), first_to_check(analysis, account, tx)]
    cases = cases_with(analysis, account)
    shown_cases = cases[:c.AI_MAX_CASES]
    lines.append(f"Счёт есть в {count(len(cases), 'деле', 'делах', 'делах')}." if cases
                 else "Счёта нет ни в одном деле.")
    for case in shown_cases:
        lines += case_facts(case, account)
    chosen = tx["transaction_id"].head(c.AI_MAX_TRANSACTIONS).tolist()  # самые рискованные
    steps = [step["tx_id"] for case in shown_cases for step in case["steps"][:c.AI_MAX_STEPS]]
    ends = [by_time[0].transaction_id, by_time[-1].transaction_id]
    named = {*steps, *chosen, *ends, *night_operations(by_time)[:c.AI_NAMES]}
    shown = list(analysis.tx[analysis.tx["transaction_id"].isin(named)].itertuples())
    operations = {t.transaction_id: read_operation(analysis, t, ends) for t in shown}
    risks = {t.transaction_id: (t.risk_score, t.risk_level) for t in shown}
    years = sorted({t.timestamp.year for t in shown})
    dull = {t.transaction_id for t in shown if not t.risk_score}  # у обычных операций причину не пишем: так быстрее
    if len(by_time) > 1:  # первая и последняя уже написаны выше
        chosen = [i for i in chosen if i not in ends or i not in dull]
    if chosen:
        lines.append(f"{'Главные операции' if len(tx) > len(chosen) else 'Операции'} счёта "
                     f"({', '.join(map(str, years))} год):")
    for i in chosen:
        # Кто, кому и когда, уже написано в шагах дела. Второй раз не повторяем: модель читает медленно.
        line = f"{i}: оценка {risks[i][0]}" if i in steps else operations[i].line
        lines.append(f"- {line}" + ("" if i in dull else f"; {operations[i].reasons}"))
    others = list(partners(analysis, tx, account).itertuples())
    lines.append("Связанные счета:")
    lines += [f"- {a.account}: оценка {a.score}, {a.level} риск, {a.role}" for a in others]

    # Те же факты, но не текстом, а таблицами: по ним проверяется ответ.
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
    sender_counts = {came["sender_account"].nunique()}
    for case in shown_cases:
        sender_counts.add(len({step["sender"] for step in case["steps"] if step["receiver"] == account}))
    return Facts("\n".join(lines), account, why, operations, accounts | {account}, risks, roles,
                 {round(x, 2) for x in received | set(top_senders.values())},
                 {round(x, 2) for x in sent | set(top_receivers.values())},
                 top_senders, top_receivers, sender_counts)


def split_reasons(reasons):
    """Что дало счёту оценку и что показано рядом без баллов: роль источника и дела, за которые прибавки нет.

    Пока это стояло в одной строке, модель писала «оценка 80, потому что он первый отправитель в цепочке»,
    а такой счёт мог быть жертвой. Первая причина всегда главная, её не переносим.
    """
    aside = [reason for reason in reasons[1:]
             if "Может быть жертвой" in reason or reason.startswith("Есть сразу в ") and "к оценке" not in reason]
    return tuple(in_full("; ".join(part)) for part in ([r for r in reasons if r not in aside], aside))


def series_senders(analysis, account, reasons, everyone):
    """От кого пришли переводы «под порог», если счёту платили и другие: модель приписывала эти переводы всем."""
    if not any(re.match(r"Получил \d+ перевод\w* чуть ниже", reason) for reason in reasons):
        return []
    lines = []
    for case in cases_with(analysis, account):
        senders = list(dict.fromkeys(step["sender"] for step in case["steps"] if step["receiver"] == account))
        if case["title"].startswith("Под порог") and senders and everyone - set(senders):
            lines.append(f"Переводы чуть ниже границы из дела {case['id']} пришли только от {', '.join(senders)}.")
    return lines


def main_partners(tx, side):
    """С кем больше всего денег: {счёт: сумма}. Обычно он один, но суммы могут и совпасть."""
    sums = tx.groupby(side)["amount"].sum().round(2)
    return sums[sums == sums.max()].to_dict()


def partners_text(link, tx, side, top):
    """«Деньги пришли от 11 счетов: 11 переводов, 285 000 ₸. Больше всех перевёл ACC0100: 1 перевод на 44 000 ₸.»"""
    came = link == "от"
    if tx.empty:
        return f"Деньги {'на счёт не приходили' if came else 'со счёта не уходили'}: 0 переводов, 0 ₸."
    names = tx[side].unique().tolist()
    many = count(len(names), "счёта", "счетов", "счетов") if came else count(len(names), "счёт", "счёта", "счетов")
    who = ", ".join(names) if len(names) <= c.AI_NAMES else many
    text = f"Деньги {'пришли' if came else 'ушли'} {link} {who}: {transfers(len(tx))}, {money(tx['amount'].sum())}."
    if len(names) > 1:
        best = next(iter(top))
        ids = tx[tx[side] == best]["transaction_id"].tolist()
        text += (f" {'Больше всех перевёл' if came else 'Больше всего отправлено на'} {best}: "
                 f"{transfers(len(ids))} на {money(top[best])} ({some(ids, 3)}).")
    return text


def some(ids, limit):
    return ", ".join(ids[:limit]) + (" и другие" if len(ids) > limit else "")


def first_and_last(by_time):
    if len(by_time) < 2:
        return []
    return [f"{which} перевод счёта: {operation_line(t)}."
            for which, t in (("Первый", by_time[0]), ("Последний", by_time[-1]))]


def night_operations(by_time):
    return [t.transaction_id for t in by_time if is_night(t.timestamp)]


def night_text(by_time):
    ids, last = night_operations(by_time), by_time[-1]
    hours = f"Ночью (с {c.NIGHT_FROM} до {c.NIGHT_TO} часов)"
    if not ids:
        return f"{hours} переводов у счёта нет, например {last.transaction_id} прошла в {clock(last.timestamp)}."
    return f"{hours} у счёта {transfers(len(ids))}: {some(ids, c.AI_NAMES)}."


def first_operation(analysis, account, tx):
    """Если в причине счёта названа операция, начинать надо с неё. Если нет, то с самой рискованной."""
    reasons = " ".join(find_account(analysis, account)["reasons"])
    named = tx[tx["transaction_id"].isin(re.findall(r"\w+", reasons))]
    return (tx if named.empty else named).iloc[0]


def first_to_check(analysis, account, tx):
    """С чего начать, решает программа, а не модель: иначе та придумывает свою причину."""
    top = first_operation(analysis, account, tx)
    calm = "" if tx["risk_score"].max() >= c.MEDIUM_FROM else "Тревожных операций у счёта нет. "
    return (f"{calm}С чего начать проверку: операция {top['transaction_id']}, {top['sender_account']} "
            f"отправил {money(top['amount'])} на {top['receiver_account']}. "
            f"Причина: {in_full('; '.join(map(about_this_one, top['reasons'])))}.")


def about_this_one(reason):
    """Иначе модель относит сумму к соседней причине: «5 переводов ночью с суммой чуть ниже 100 000»."""
    return reason.replace("Сумма чуть ниже", "у неё самой сумма чуть ниже")


# Краткие причины человек поймёт, а модель понимала их неверно: «перевод от Актобе», «пришло от 11 счетов».
FULL_REASONS = [
    ("обычной для этого счёта", "обычной для отправителя"),
    ("своей истории у счёта мало", "своей истории у отправителя мало"),
    (r"(\w[\w-]*) и (\w[\w-]*) за (\d+ минут\w*)", r"Счётом отправителя пользовались в двух городах, \1 и \2, за \3"),
    (r"(\d+ перевод\w*): (признаков|суммы)", r"Сам счёт отправил \1: \2"),
    (r"Участник круга из (\d+ перевод\w*): отправил", r"Участник круга из \1: сам отправил"),
    (r"собранные с (\d+ счет\w*)", r"которые сборщик до этого собрал с \1"),
    (r"Счёту отправителя всего (\d+ \w+)", r"В день перевода счёту отправителя было всего \1"),
    (r"(?:^|(?<=; ))Перевод (\S+)\. (.)", lambda found: f"В операции {found[1]} {found[2].lower()}"),
]


def case_title(case):
    """В названии дела «этот счёт» всегда отправитель, а объяснять могут счёт получателя."""
    return case["title"].replace("обычной для этого счёта", "обычной для отправителя")


def in_full(reasons):
    for short, full in FULL_REASONS:
        reasons = re.sub(short, full, reasons)
    return reasons


def read_operation(analysis, t, ends=("", "")):
    when = t.timestamp
    return Operation(
        sender=t.sender_account, receiver=t.receiver_account, amount=float(t.amount),
        time=clock(when), date=f"{when.day}.{when.month:02d}",
        accounts={t.sender_account, t.receiver_account}.union(*(analysis.case(i)["accounts"] for i in t.case_ids)),
        reasons=in_full("; ".join(t.reasons)),
        pauses={pause for i in t.case_ids for step, pause in zip(analysis.case(i)["steps"], pauses(analysis.case(i)))
                if step["tx_id"] == t.transaction_id},
        places=set().union(*(step_places(analysis.case(i)["steps"], t.transaction_id) for i in t.case_ids)),
        sent_on=any(step["receiver"] == t.sender_account and step["time"] <= when
                    for i in t.case_ids for step in analysis.case(i)["steps"]),
        own_places={word for word, name in zip(("перв", "последн"), ends) if name == t.transaction_id},
        line=operation_line(t))


def step_places(steps, name):
    """Место операции в деле: {"втор"} для второго шага, {"пят", "последн"} для пятого из пяти."""
    place = [step["tx_id"] for step in steps].index(name)
    words = [*ORDER][:-1][place:place + 1]  # дальше девятого шага словами не считаем
    return {*words, "последн"} if place == len(steps) - 1 else set(words)


def operation_line(t):
    """Готовая строка об операции. Её пишет программа, поэтому она всегда верна."""
    return (f"{t.transaction_id}, {day(t.timestamp)} {t.timestamp.year}, {clock(t.timestamp)}: "
            f"{t.sender_account} отправил {money(t.amount)} на {t.receiver_account}; оценка {t.risk_score}")


def lines_about(analysis, text):
    """Строки обо всех операциях, номера которых есть в тексте, по порядку."""
    names = find_names(text, analysis.tx["transaction_id"])
    rows = {t.transaction_id: t for t in analysis.tx[analysis.tx["transaction_id"].isin(names)].itertuples()}
    return [operation_line(rows[name]) for name in names]


def turnover(case, account):
    """Сколько счёт получил и сколько отправил внутри дела."""
    got = sum(step["amount"] for step in case["steps"] if step["receiver"] == account)
    return got, sum(step["amount"] for step in case["steps"] if step["sender"] == account)


def case_facts(case, account):
    steps = case["steps"]
    lines = [f"Дело {case['id']}: {case_title(case)}. Оценка дела {case['score']}. В деле {transfers(len(steps))} "
             f"и {count(len(case['accounts']), 'счёт', 'счёта', 'счетов')}. Роль счёта в деле: {case['roles'][account]}."]
    got, gave = turnover(case, account)
    if got and gave:
        lines.append(f"В этом деле на счёт пришло {money(got)}, а дальше с него ушло {money(gave)}: "
                     f"{round(100 * gave / got)}% полученного.")
    lines.append("Шаги:")
    for number, (step, pause) in enumerate(zip(steps[:c.AI_MAX_STEPS], pauses(case)), start=1):
        after = f" ({pause} после {steps[number - 2]['tx_id']})" if pause else ""
        lines.append(f"- шаг {number}, {step['tx_id']}, {step['text']}{after}")
    return lines


def pauses(case):
    """Сколько прошло перед каждым шагом дела. У первого шага пусто."""
    times = [step["time"] for step in case["steps"]]
    return [""] + [pause_text(before, now) for before, now in zip(times, times[1:])]


def pause_text(before, now):
    """Сколько прошло после прошлого шага."""
    return f"через {span(minutes_between(before, now))}"


def cases_with(analysis, account):
    return [case for case in analysis.cases if account in case["accounts"]]


def partners(analysis, tx, account):
    """Соседи счёта, самые рискованные сверху: так они уже отсортированы в таблице счетов."""
    names = (set(tx["sender_account"]) | set(tx["receiver_account"])) - {account}
    return analysis.accounts[analysis.accounts["account"].isin(names)].head(c.AI_MAX_PARTNERS)


def template_text(analysis, account):
    """Объяснение без ИИ: те же факты, расставленные по готовым фразам."""
    row = find_account(analysis, account)
    parts = [f"Счёт {account}: оценка {row['score']} из {c.MAX_SCORE}, {row['level']} риск. Роль: {row['role']}.",
             "Почему: " + "; ".join(row["reasons"]) + "."]
    cases = cases_with(analysis, account)
    if cases:
        listed = "; ".join(f"{case['id']} «{case_title(case)}»" for case in cases[:c.AI_MAX_CASES])
        parts.append(f"Счёт есть в {count(len(cases), 'деле', 'делах', 'делах')}: {listed}.")
    tx = account_transactions(analysis, account)
    top = first_operation(analysis, account, tx)
    risky = tx[tx["risk_score"] >= c.MEDIUM_FROM]["transaction_id"].tolist()
    if risky:
        first = list(dict.fromkeys([top["transaction_id"], *risky]))[:3]
        parts.append(f"Проверку начните с операций: {', '.join(first)}.")
    else:
        parts.append(f"Тревожных операций у счёта нет. Начать можно с {top['transaction_id']}: "
                     f"оценка {top['risk_score']}.")
    return "\n".join(parts)
