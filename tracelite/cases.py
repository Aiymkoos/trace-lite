"""Дела: из найденных схем получается список, который аналитик читает сверху вниз."""
from collections import defaultdict
from datetime import timedelta

from . import config as c
from .rules import between, count_senders, episodes, is_night, ratio_text
from .scoring import role_points, role_reason
from .words import clock, count, day, minutes, money, of_transfers, plural, times, transfers


def build_cases(book, schemes, scores):
    """Каждая схема это дело. Необычная сумма только тогда, когда она ни во что не вошла."""
    in_schemes = {row for s in schemes if s.kind != c.UNUSUAL for row in s.rows}
    cases = [make_case(book, s, scores) for s in schemes
             if s.kind != c.UNUSUAL or s.rows[0] not in in_schemes]
    cases.sort(key=lambda case: (-case["score"], -case["total"], case["started_at"], case["tx_ids"]))
    # Номер ставим после сортировки: D01 всегда самое рискованное дело.
    return [{"id": f"D{number:02d}", **case} for number, case in enumerate(cases, start=1)]


def make_case(book, scheme, scores):
    txs = [book.txs[row] for row in scheme.rows]
    accounts = list(dict.fromkeys(a for t in txs for a in (t.sender, t.receiver)))
    total = money_entered(txs)
    # У получателей ночной серии роли в правилах нет: их оценку схема не повышает.
    roles = {a: scheme.roles.get(a, c.RECEIVER) for a in accounts}
    return {
        "kind": scheme.kind,
        "title": case_title(scheme, txs, total),
        "score": max(scores[row] for row in scheme.rows),
        "tx_ids": [t.id for t in txs],
        "accounts": accounts,
        "roles": roles,
        "reasons": {a: role_reason(book, scheme, a, roles[a]) for a in accounts},  # что счёт делал в этом деле
        "points": {a: role_points(scheme, a) for a in accounts},                   # сколько баллов дело дало счёту
        "total": total,
        "started_at": txs[0].time,
        "finished_at": txs[-1].time,
        "steps": make_steps(txs),
    }


def money_entered(txs):
    """Сколько денег вошло в схему.

    В цепочке одни и те же деньги переходят со счёта на счёт. Если сложить все переводы,
    получится в несколько раз больше, чем было. Поэтому считаем только тех отправителей,
    которым в этом деле ещё никто не платил.
    """
    paid, total = set(), 0
    for t in txs:
        if t.sender not in paid:
            total += t.amount
        paid.add(t.receiver)
    return total


def make_steps(txs):
    several_days = txs[0].time.date() != txs[-1].time.date()
    steps = []
    for t in txs:
        when = f"{day(t.time)}, {clock(t.time)}" if several_days else clock(t.time)
        steps.append({
            "tx_id": t.id, "time": t.time, "sender": t.sender, "receiver": t.receiver,
            "amount": t.amount,
            "text": f"{when}: {t.sender} отправил {money(t.amount)} на {t.receiver}",
        })
    return steps


def case_title(scheme, txs, total):
    start = f"{scheme.kind} от {day(txs[0].time)}"
    amount = money(total)
    if scheme.kind == c.CHAIN:
        middle = list(scheme.roles.values()).count(c.MIDDLEMAN)
        return f"{start}: {amount} через {count(middle, 'посредника', 'посредников', 'посредников')}"
    if scheme.kind == c.CIRCLE:
        middle = count(scheme.facts["middle"], "счёт", "счёта", "счетов")
        return f"{start}: {amount} ушли и вернулись через {middle}"
    if scheme.kind == c.COLLECTOR:
        people = scheme.facts["people"]
        verb = plural(people, "перевёл", "перевели", "перевели")
        senders = count(people, "счёт", "счёта", "счетов")
        return f"{start}: {senders} {verb} {money(scheme.facts['total'])} на один, и деньги сразу вывели"
    if scheme.kind == c.SPLIT:
        limit = money(scheme.facts["limit"])
        return f"{start}: {transfers(len(txs))} чуть ниже {limit}, всего {amount}"
    if scheme.kind == c.NIGHT:
        spent = minutes(max(1, round((txs[-1].time - txs[0].time).total_seconds() / 60)))
        return f"{start}: {transfers(len(txs))} разным людям за {spent}, всего {amount}"
    if scheme.kind == c.CITIES:
        return f"{start}: {scheme.facts['where']}, перевод на {amount}"
    usual = "для этого счёта" if scheme.facts["own_history"] else "в этом файле"
    return f"{start}: {amount}, в {times(scheme.facts['ratio'])} выше обычной {usual}"


# ---------- «Связной» ----------

def find_connectors(cases, account_scores):
    """Счета, которые есть сразу в нескольких делах. По отдельным операциям этого не видно."""
    cases_of = defaultdict(list)
    for case in cases:
        for account in case["accounts"]:
            cases_of[account].append(case)
    connectors = []
    for account, found in cases_of.items():
        if len(found) < 2:
            continue
        found = sorted(found, key=lambda case: case["started_at"])
        story = "; ".join(f"{day(case['started_at'])}: {case['kind'].lower()}, "
                          f"{case['roles'][account]}" for case in found)
        connectors.append({
            "account": account, "score": account_scores[account], "count": len(found),
            "case_ids": [case["id"] for case in found],
            "text": f"{account} есть в {count(len(found), 'деле', 'делах', 'делах')}. {story}",
        })
    return sorted(connectors, key=lambda x: (-x["count"], -x["score"], x["account"]))


# ---------- «Почему это не мошенничество» ----------

def find_safe_notes(book, weak, scores):
    """Объясняет, почему похожая на схему активность не вызвала тревогу."""
    return salary_notes(book, scores) + gift_notes(book, weak, scores) + purchase_notes(book, weak, scores)


def make_note(kind, title, text, account, txs):
    return {"kind": kind, "title": title, "text": text, "account": account,
            "tx_ids": [t.id for t in txs], "total": sum(t.amount for t in txs)}


def salary_notes(book, scores):
    """Своя история тут есть всегда: переводов не меньше восьми, поэтому «обычные для него» это правда."""
    notes = []
    for account, outgoing in book.sent.items():
        usual = [t for t in outgoing if not is_night(t.time)
                 and book.ratio[t.row] < c.WEAK_RATIO and scores[t.row] < c.MEDIUM_FROM]
        last_used = -1
        for t in usual:
            if t.row <= last_used:
                continue
            batch = between(usual, t.time, t.time + timedelta(hours=c.SALARY_HOURS))
            people = len({x.receiver for x in batch})
            if people < c.SALARY_MIN_RECEIVERS:
                continue
            last_used = batch[-1].row
            amounts = [x.amount for x in batch]
            notes.append(make_note(
                "Зарплата", f"Похоже на зарплату {day(t.time)}: {account}",
                f"{account} отправил {transfers(len(batch))} разным людям днём, одним списком. "
                f"Суммы от {money(min(amounts))} до {money(max(amounts))} для него обычные, "
                "поэтому риск низкий.", account, batch))
    return sorted(notes, key=lambda note: note["tx_ids"])


def gift_notes(book, weak, scores):
    crowds = defaultdict(list)
    for sign in weak:
        if sign.kind == "crowd":
            t = book.txs[sign.row]
            crowds[t.receiver].append(t)
    notes = []
    gap = timedelta(hours=c.COLLECT_HOURS)
    separate = [(account, part) for account, txs in sorted(crowds.items()) for part in episodes(txs, gap)]
    for account, txs in separate:
        total = sum(t.amount for t in txs)
        end = txs[-1].time + timedelta(hours=c.COLLECT_OUT_HOURS)
        spent = sum(t.amount for t in between(book.sent.get(account, []), txs[0].time, end))
        if spent > c.CROWD_MAX_SPENT * total or max(scores[t.row] for t in txs) >= c.HIGH_FROM:
            continue  # деньги разошлись или в сборе есть тревога: успокаивать нельзя
        people = count_senders(txs)
        notes.append(make_note(
            "Сбор на подарок", f"Похоже на сбор денег {day(txs[0].time)}: {account}",
            f"{count(people, 'счёт', 'счёта', 'счетов')} {plural(people, 'перевёл', 'перевели', 'перевели')} "
            f"на {account} всего {money(total)}. За сутки после сбора ушло {money(spent)}: "
            "деньги остались на счёте, а сборщик сразу вывел бы их.", account, txs))
    return notes


def purchase_notes(book, weak, scores):
    notes = []
    for sign in weak:
        if sign.kind != "shop_purchase" or scores[sign.row] >= c.HIGH_FROM:
            continue
        t = book.txs[sign.row]
        buyers = len({x.sender for x in book.received[t.receiver]})
        notes.append(make_note(
            "Крупная покупка", f"Похоже на покупку {day(t.time)}: {money(t.amount)}",
            f"{t.sender} заплатил {money(t.amount)} на {t.receiver}. Сумма {ratio_text(book, t)}. "
            f"Но получатель похож на магазин: ему платили {buyers} разных "
            f"{plural(buyers, 'счёт', 'счёта', 'счетов')}, а сам он никому не переводит. "
            "Поэтому риск средний, а не высокий.", t.sender, [t]))
    return notes
