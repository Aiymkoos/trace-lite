"""Оценка операций и счетов: схемы и слабые признаки превращаются в число 0-100."""
from collections import defaultdict

from . import config as c
from .rules import ratio_text
from .words import capital, count, minutes_between, money, of_accounts, of_transfers, passed_on_text, transfers

NO_SIGNS = "Обычная сумма и время для этого счёта"
NO_SIGNS_NO_HISTORY = "Признаков риска нет: сумма обычная для этого файла, своей истории у счёта мало"
NOTICEABLE_RATIO = 2   # только для текста причины, на оценку не влияет


def level(score):
    if score >= c.HIGH_FROM:
        return c.LEVEL_HIGH
    return c.LEVEL_MEDIUM if score >= c.MEDIUM_FROM else c.LEVEL_LOW


def group_by_row(items, rows_of_item):
    grouped = defaultdict(list)
    for item in items:
        for row in rows_of_item(item):
            grouped[row].append(item)
    return grouped


def top_reasons(texts):
    """Не больше трёх причин, без повторов, сильные первыми."""
    return list(dict.fromkeys(texts))[:c.MAX_REASONS]


# ---------- Операции ----------

def score_transactions(book, schemes, weak):
    """Возвращает два списка по номеру операции: оценки и причины."""
    schemes_of = group_by_row(schemes, lambda scheme: scheme.rows)
    weak_of = group_by_row(weak, lambda sign: [sign.row])
    scores, reasons = [], []
    for t in book.txs:
        found = sorted(schemes_of[t.row], key=lambda s: -c.SCHEME_BASE[s.kind])
        signs = sorted(weak_of[t.row], key=lambda s: -c.WEAK_POINTS[s.kind])
        scores.append(transaction_score(found, signs))
        texts = [s.reason_for(t.row) for s in found] + [s.text for s in signs]
        reasons.append(top_reasons(texts) or [no_signs(book, t)])
    return scores, reasons


def no_signs(book, t):
    """Признаков нет, но «обычная сумма» пишем, только если она правда обычная."""
    if book.ratio[t.row] >= NOTICEABLE_RATIO:
        return f"Сумма {ratio_text(book, t)}. Других признаков нет"
    return NO_SIGNS if book.has_history(t) else NO_SIGNS_NO_HISTORY


def transaction_score(schemes, signs):
    if not schemes:
        return min(c.MAX_SCORE_WITHOUT_SCHEME, sum(c.WEAK_POINTS[s.kind] for s in signs))
    score = max(c.SCHEME_BASE[s.kind] for s in schemes)
    score += c.EXTRA_SCHEME_POINTS * (len(schemes) - 1)
    if signs:
        score += c.WEAK_BONUS_POINTS
    return min(c.MAX_SCORE, score)


# ---------- Счета ----------

def score_accounts(book, schemes, cases, tx_scores, tx_reasons):
    """Список словарей, по одному на счёт, от самых рискованных."""
    cases_of = defaultdict(list)  # счёт -> дела, в которых он есть
    for case in cases:
        for account in case["accounts"]:
            cases_of[account].append(case)
    parts_of = defaultdict(list)  # счёт -> [(баллы, схема, роль)]
    for scheme in schemes:
        for account, role in scheme.roles.items():
            parts_of[account].append((role_points(scheme, account), scheme, role))
    rows = []
    for account in book.accounts:
        parts = sorted(parts_of[account], key=lambda part: -part[0])
        score = account_score(book, account, parts, tx_scores)
        more = extra_case_points(score, sum(counts(case, account) for case in cases_of[account]))
        score += more
        rows.append({
            "account": account, "score": score, "extra": more, "level": level(score),
            "role": account_role(book, account, parts),
            "reasons": add_cases_reason(account_reasons(book, account, parts, tx_scores, tx_reasons),
                                        account, cases_of[account], more),
            **account_totals(book, account),
        })
    return sorted(rows, key=lambda row: (-row["score"], row["account"]))


def role_points(scheme, account):
    """Сколько баллов схема даёт счёту: база схемы на вес роли. Без роли схема счёт не касается."""
    role = scheme.roles.get(account)
    return round(c.SCHEME_BASE[scheme.kind] * c.ROLE_WEIGHT[role]) if role else 0


def account_score(book, account, parts, tx_scores):
    """Счёт в схеме: база схемы на вес роли. Вне схем: самая высокая оценка его переводов."""
    own = max((tx_scores[t.row] for t in book.sent.get(account, [])), default=0)
    own = min(own, c.MAX_SCORE_WITHOUT_SCHEME)
    if not parts:
        return own
    return max(parts[0][0], min(own, c.MAX_OWN_SCORE_WITH_ROLE))


def counts(case, account):
    """Идёт ли дело в прибавку. Источник мог быть жертвой, а просто получить деньги не вина."""
    return case["roles"][account] != c.SOURCE and case["points"][account] > 0


def extra_case_points(score, n_cases):
    """Прибавка за участие в нескольких делах. Поднять счёт до высокого риска она не может."""
    limit = c.MAX_SCORE if score >= c.HIGH_FROM else c.MAX_SCORE_WITHOUT_SCHEME
    return min(c.EXTRA_CASE_POINTS * max(n_cases - 1, 0), limit - score)


def add_cases_reason(reasons, account, cases, more):
    """«Есть сразу в 3 делах: D10 участник круга, D11 отправитель, D13 получатель, за это +10 к оценке»."""
    if len(cases) < 2:
        return reasons
    named = ", ".join(f"{case['id']} {case['roles'][account]}" for case in cases[:c.MAX_NAMED_CASES])
    text = f"Есть сразу в {count(len(cases), 'деле', 'делах', 'делах')}: {named}"
    if len(cases) > c.MAX_NAMED_CASES:
        text += " и другие"
    if more:
        text += f", за это +{more} к оценке"
    if any(case["roles"][account] == c.SOURCE for case in cases):
        text += ". За дела, где он источник, баллов нет: он мог быть жертвой"
    if any(case["roles"][account] != c.SOURCE and not counts(case, account) for case in cases):
        text += ". За дела, где он только получил деньги, баллов нет"
    return reasons[:c.MAX_REASONS - 1] + [text]


def account_role(book, account, parts):
    if parts:
        return parts[0][2]
    return c.SHOP_ROLE if account in book.shops else c.PLAIN_ROLE


def account_totals(book, account):
    received, sent = book.received.get(account, []), book.sent.get(account, [])
    return {
        "n_in": len(received), "n_out": len(sent),
        "sum_in": sum(t.amount for t in received), "sum_out": sum(t.amount for t in sent),
    }


def account_reasons(book, account, parts, tx_scores, tx_reasons):
    if parts:
        return top_reasons(role_reason(book, scheme, account, role) for _, scheme, role in parts)
    incoming, outgoing = book.received.get(account, []), book.sent.get(account, [])
    if account in book.shops:
        people = len({t.sender for t in incoming})
        buyers = count(people, "разный счёт", "разных счёта", "разных счетов")
        return [f"Похож на магазин: платили {buyers}, исходящих переводов нет"]
    if not outgoing:
        total = money(sum(t.amount for t in incoming))
        return [f"Только получает: {transfers(len(incoming))} на {total}, своих переводов нет"]
    strongest = max(outgoing, key=lambda t: tx_scores[t.row])
    if tx_scores[strongest.row] == 0:
        usual = ("суммы и время обычные для этого счёта" if book.has_history(strongest)
                 else "признаков риска нет, но и своей истории у счёта мало")
        return [f"{capital(transfers(len(outgoing)))}: {usual}"]
    return [f"Перевод {strongest.id}. {text}" for text in tx_reasons[strongest.row]]


def middleman_speed(got, gave):
    """«, за 27 минут дальше ушло 96% денег»."""
    if not got or not gave or gave[-1].time < got[0].time:
        return ""
    share = sum(t.amount for t in gave) / sum(t.amount for t in got)
    return ", " + passed_on_text(minutes_between(got[0].time, gave[-1].time), share)


def role_reason(book, scheme, account, role):
    """Одна фраза: что счёт делал в схеме."""
    txs = [book.txs[row] for row in scheme.rows]
    got = [t for t in txs if t.receiver == account]
    gave = [t for t in txs if t.sender == account]
    got_sum, gave_sum = money(sum(t.amount for t in got)), money(sum(t.amount for t in gave))
    if scheme.kind == c.CHAIN:
        size = f"цепочке из {of_transfers(len(txs))}"
        return {
            c.MIDDLEMAN: f"Посредник в {size}: получил {got_sum}, отправил {gave_sum}{middleman_speed(got, gave)}",
            c.SOURCE: f"Первый отправитель в {size}: {gave_sum}. Может быть жертвой",
            c.RECEIVER: f"Последний получатель в {size}: {got_sum}",
        }[role]
    if scheme.kind == c.COLLECTOR:
        people = of_accounts(scheme.facts["people"])
        return {
            c.COLLECTOR_ROLE: f"Собрал {got_sum} с {people} и сразу вывел {gave_sum}",
            c.SOURCE: f"Перевёл {gave_sum} на счёт-сборщик. Может быть жертвой",
            c.RECEIVER: f"Получил {got_sum}, собранные с {people}",
        }[role]
    if scheme.kind == c.CIRCLE:
        return f"Участник круга из {of_transfers(len(txs))}: отправил {gave_sum}, деньги вернулись к началу"
    if scheme.kind == c.SPLIT:
        limit = money(scheme.facts["limit"])
        verb = "Отправил" if role == c.SENDER else "Получил"
        return f"{verb} {transfers(len(txs))} чуть ниже {limit}, всего {money(sum(t.amount for t in txs))}"
    if scheme.kind == c.NIGHT:
        if role == c.RECEIVER:
            return f"Получил ночью {got_sum}"
        return f"Отправил ночью подряд {transfers(len(txs))} разным людям на {gave_sum}"
    if role == c.RECEIVER:
        return f"Получил этот перевод: {got_sum}"
    return f"Перевод {txs[0].id}. {scheme.reason}"
