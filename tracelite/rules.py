"""Поиск схем и слабых признаков.

Каждая функция find_* отвечает за одно правило и возвращает два списка:
схемы (Scheme, сами по себе дают высокий риск) и слабые признаки (Weak).
Правила видят только обязательные колонки файла. Разметка label сюда не попадает.
"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from itertools import combinations, islice
from statistics import median
from typing import NamedTuple

import networkx as nx
import numpy as np
import pandas as pd

from . import config as c
from .words import (city_name, clock, count, minutes_between, money, of_accounts, of_transfers, passed_on_text, span,
                    times, transfers)


class Tx(NamedTuple):
    """Одна операция. row: её номер в списке, отсортированном по времени."""
    row: int
    id: str
    time: pd.Timestamp
    sender: str
    receiver: str
    amount: float
    city: str
    age: float


class Weak(NamedTuple):
    row: int
    kind: str
    text: str


@dataclass
class Scheme:
    kind: str
    rows: list           # номера операций по порядку времени
    reason: str          # причина, которую увидит аналитик у операции
    roles: dict          # счёт -> роль
    facts: dict = field(default_factory=dict)  # числа для заголовков и пояснений
    details: dict = field(default_factory=dict)  # номер операции -> её причина, если у операций схемы они разные

    def reason_for(self, row):
        return self.details.get(row, self.reason)


class Book:
    """Все операции по порядку времени и быстрый поиск операций одного счёта."""

    def __init__(self, df):
        self.txs = to_transactions(df)
        self.sent, self.received = defaultdict(list), defaultdict(list)
        for t in self.txs:
            self.sent[t.sender].append(t)
            self.received[t.receiver].append(t)
        self.accounts = sorted(set(self.sent) | set(self.received))
        self.shops = {a for a in self.accounts if self.looks_like_shop(a)}
        self.ratio = self.amount_ratios()

    def looks_like_shop(self, account):
        """Магазину платят разные люди в разные дни, а сам он никому не переводит."""
        incoming = self.received.get(account, [])
        return (account not in self.sent
                and len({t.sender for t in incoming}) >= c.SHOP_MIN_SENDERS
                and len({t.time.date() for t in incoming}) >= c.SHOP_MIN_DAYS)

    def has_history(self, t):
        """Есть ли у отправителя свои привычки: достаточно ли других исходящих переводов."""
        return len(self.sent[t.sender]) - 1 >= c.USUAL_MIN_HISTORY

    def amount_ratios(self):
        """Во сколько раз каждая сумма выше обычной.

        Обычная это медиана остальных переводов отправителя, а если их мало, медиана всего файла.
        """
        if not self.txs:
            return {}
        file_median = median(t.amount for t in self.txs)
        ratios = {}
        for outgoing in self.sent.values():
            amounts = sorted(t.amount for t in outgoing)
            for t in outgoing:
                # Саму операцию не считаем, иначе крупный перевод спрячет сам себя.
                place = bisect_left(amounts, t.amount)
                others = amounts[:place] + amounts[place + 1:]
                ratios[t.row] = t.amount / (median(others) if self.has_history(t) else file_median)
        return ratios


def to_transactions(df):
    df = df[c.REQUIRED_COLUMNS].copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    # Номер операции решает спор при одинаковом времени: порядок строк в файле не важен.
    df = df.sort_values(["timestamp", "transaction_id"], kind="stable")
    columns = [df[name].tolist() for name in (
        "transaction_id", "timestamp", "sender_account", "receiver_account",
        "amount", "city", "sender_account_age_days")]
    columns[5] = [city_name(city) if city else city for city in columns[5]]   # «астана» и «Астана» это один город
    return [Tx(row, *values) for row, values in enumerate(zip(*columns))]


def between(txs, start, end):
    """Операции от start до end включительно. txs уже идут по времени."""
    left = bisect_left(txs, start, key=lambda t: t.time)
    right = bisect_right(txs, end, key=lambda t: t.time)
    return txs[left:right]


def after(txs, start, end):
    """То же, но строго позже start: деньги нельзя отправить раньше, чем они пришли."""
    return [t for t in between(txs, start, end) if t.time > start]


def passed_on(sent, received):
    """Правда ли, что дальше ушла почти вся полученная сумма."""
    share = sent / received
    return (share >= c.PASS_MIN) & (share <= c.PASS_MAX)  # & работает и для числа, и для массива


def rows_of(txs):
    return sorted({t.row for t in txs})


def full_windows(txs, length):
    """Все отрезки длиной length, кроме тех, что целиком лежат внутри предыдущего."""
    last_row = -1
    for t in txs:
        window = between(txs, t.time, t.time + length)
        if window[-1].row > last_row:
            last_row = window[-1].row
            yield window


def episodes(txs, gap):
    """Делит переводы на отдельные серии: перерыв больше gap начинает новую."""
    parts = []
    for t in sorted(txs, key=lambda t: t.row):
        if parts and t.time - parts[-1][-1].time <= gap:
            parts[-1].append(t)
        else:
            parts.append([t])
    return parts


def find_series(txs, length, is_dense):
    """Серии, в которых за время length набралось достаточно переводов."""
    found = set()
    for window in full_windows(txs, length):
        if is_dense(window):
            found |= set(window)
    return episodes(found, length)


def ratio_text(book, t):
    """«в 59 раз выше обычной ...»: честно говорим, с чем сравнивали сумму."""
    usual = "для этого счёта" if book.has_history(t) else "в этом файле, своей истории у счёта мало"
    return f"в {times(book.ratio[t.row])} выше обычной {usual}"


def find_all(book):
    circles, weak = find_circles(book)
    in_circles = {row for scheme in circles for row in scheme.rows}
    schemes = list(circles)
    for found, signs in (
        find_chains(book, in_circles), find_collectors(book), find_splits(book),
        find_night_series(book), find_two_cities(book),
    ):
        schemes += found
        weak += signs
    in_schemes = {row for scheme in schemes for row in scheme.rows}
    unusual, signs = find_unusual_amounts(book, in_schemes)
    return schemes + unusual, weak + signs + find_new_accounts(book)


# ---------- Круг ----------

def find_circles(book):
    schemes, used = [], set()
    for t in book.txs:
        if t.amount < c.CIRCLE_MIN_AMOUNT or t.row in used:
            continue
        path = way_back(book, t)
        if not path:
            continue
        used |= {x.row for x in path}
        middle = count(len(path) - 1, "счёт", "счёта", "счетов")
        schemes.append(Scheme(
            c.CIRCLE, rows_of(path), f"Деньги вернулись на {t.sender} через {middle}",
            {x.sender: c.IN_CIRCLE for x in path}, {"middle": len(path) - 1}))
    return schemes, []


def way_back(book, first):
    """Путь, по которому деньги вернулись к отправителю, или None."""
    for path in islice(follow_money(book, [first]), c.CIRCLE_MAX_STEPS):
        if path[-1].receiver == first.sender:
            return path
    return None


def follow_money(book, path):
    """Идёт за деньгами от счёта к счёту и по очереди отдаёт все пути, которые видит."""
    first, last = path[0], path[-1]
    visited = {t.sender for t in path}
    deadline = first.time + timedelta(hours=c.CIRCLE_MAX_HOURS)
    for t in after(book.sent.get(last.receiver, []), last.time, deadline):
        if not passed_on(t.amount, last.amount):
            continue
        if t.receiver == first.sender:
            if len(path) >= c.CIRCLE_MIN_MIDDLE:
                yield path + [t]
        elif len(path) < c.CIRCLE_MAX_LENGTH and t.receiver not in visited:
            yield path + [t]
            yield from follow_money(book, path + [t])


# ---------- Цепочка ----------

def find_chains(book, in_circles):
    next_rows = {}
    for t in book.txs:
        parts = money_went_on(book, t)
        if parts:
            next_rows[t.row] = {x.row for x in parts}
    links = nx.Graph((a, b) for a, following in next_rows.items() for b in following)
    links.remove_nodes_from(in_circles)  # круг уже найден, дальше смотрим только на то, что осталось
    depth = chain_depths(next_rows, links)
    schemes, weak = [], []
    for part in nx.connected_components(links):
        rows = sorted(part)
        if max(depth[row] for row in rows) >= c.CHAIN_MIN_LENGTH:
            schemes.append(make_chain(book, rows, next_rows))
        else:
            weak += [Weak(row, "pass_through", "Деньги пришли и почти сразу ушли дальше")
                     for row in rows]
    return schemes, weak


def money_went_on(book, t):
    """Переводы, которыми получатель t почти сразу отправил эти деньги дальше."""
    if t.amount < c.CHAIN_MIN_AMOUNT or t.receiver in book.shops:
        return None
    deadline = t.time + timedelta(minutes=c.CHAIN_MAX_GAP_MIN)
    candidates = [x for x in after(book.sent.get(t.receiver, []), t.time, deadline)
                  if x.receiver not in book.shops and x.receiver != t.sender]
    return parts_that_fit(candidates[:c.CHAIN_MAX_CANDIDATES], t.amount)


def parts_that_fit(candidates, received):
    """Сумму могли раздробить, поэтому пробуем один перевод, потом любые два, и так до пяти.

    Наборов бывает 68 тысяч, поэтому numpy складывает их все сразу, а не по одному.
    """
    amounts = np.array([x.amount for x in candidates], dtype=float)
    for size in range(1, min(len(candidates), c.CHAIN_MAX_PARTS) + 1):
        sets = all_sets(len(candidates), size)
        fits = passed_on(amounts[sets].sum(axis=1), received)
        if fits.any():
            return [candidates[i] for i in sets[fits.argmax()]]  # argmax: первый подходящий набор
    return None


@lru_cache(maxsize=None)  # одни и те же номера нужны много раз, строим их однажды
def all_sets(n, size):
    return np.array(list(combinations(range(n), size)))


def chain_depths(next_rows, links):
    """Сколько переводов подряд идёт от каждой операции. Считаем с конца файла к началу."""
    depth = {}
    for row in sorted(links, reverse=True):
        depth[row] = 1 + max((depth[x] for x in next_rows.get(row, ()) if x in links), default=0)
    return depth


def make_chain(book, rows, next_rows):
    txs = [book.txs[row] for row in rows]
    senders, receivers = {t.sender for t in txs}, {t.receiver for t in txs}
    roles = {}
    for account in sorted(senders | receivers):
        if account in senders and account in receivers:
            roles[account] = c.MIDDLEMAN
        else:
            roles[account] = c.SOURCE if account in senders else c.RECEIVER
    reason = f"Звено цепочки из {of_transfers(len(rows))}"
    details = {t.row: f"{reason}: {what_happened_next(book, txs[0], t, next_rows)}" for t in txs}
    return Scheme(c.CHAIN, rows, reason, roles, details=details)


def what_happened_next(book, first, t, next_rows):
    """Как быстро и какая доля денег ушла дальше. У последнего звена: за сколько деньги до него дошли."""
    parts = [book.txs[row] for row in sorted(next_rows.get(t.row, ()))]
    if not parts:
        return f"деньги дошли сюда за {span(minutes_between(first.time, t.time))} от первого перевода"
    return passed_on_text(minutes_between(t.time, parts[-1].time), sum(x.amount for x in parts) / t.amount)


# ---------- Сборщик ----------

def find_collectors(book):
    schemes, weak = [], []
    for account, incoming in book.received.items():
        if account in book.shops:
            continue
        for crowd in all_crowds(incoming):
            scheme = make_collector(book, account, crowd)
            if scheme:
                schemes.append(scheme)
            else:
                text = f"Часть сбора из {of_transfers(len(crowd))}, но быстрого вывода не было"
                weak += [Weak(t.row, "crowd", text) for t in crowd]
    return schemes, weak


def all_crowds(incoming):
    """Все сборы по очереди: настоящий сборщик мог сначала собрать на подарок.

    Сбор это 48 часов, за которые счёту перевели не меньше восьми разных людей.
    """
    last_row = -1
    for t in incoming:
        if t.row <= last_row:
            continue  # этот перевод уже в прошлом сборе, на куски сбор не режем
        window = between(incoming, t.time, t.time + timedelta(hours=c.COLLECT_HOURS))
        if count_senders(window) >= c.COLLECT_MIN_SENDERS:
            last_row = window[-1].row
            yield window


def count_senders(txs):
    return len({t.sender for t in txs})


def make_collector(book, account, crowd):
    """Схема, если собранное быстро вывели, иначе None."""
    people, total = count_senders(crowd), sum(t.amount for t in crowd)
    taken_out = big_withdrawals(book, account, crowd, total)
    if sum(t.amount for t in taken_out) < c.COLLECT_OUT_SHARE * total:
        return None
    roles = {t.sender: c.SOURCE for t in crowd}
    roles.update({t.receiver: c.RECEIVER for t in taken_out})
    roles[account] = c.COLLECTOR_ROLE
    return Scheme(
        c.COLLECTOR, rows_of(crowd + taken_out),
        f"Сбор с {of_accounts(people)} на {account}, и деньги сразу вывели", roles,
        {"account": account, "people": people, "total": total})


def big_withdrawals(book, account, crowd, total):
    start = crowd[c.COLLECT_MIN_SENDERS - 1].time  # вывод бывает и до последнего взноса
    end = crowd[-1].time + timedelta(hours=c.COLLECT_OUT_HOURS)
    # Покупка в магазине не вывод: люди скинулись на подарок, и его купили.
    return [t for t in after(book.sent.get(account, []), start, end)
            if t.amount >= c.COLLECT_OUT_PART * total and t.receiver not in book.shops]


# ---------- Под порог ----------

def find_splits(book):
    groups = defaultdict(list)
    for t in book.txs:
        limit = limit_just_above(t.amount)
        if limit:
            groups[t.sender, t.receiver, limit].append(t)
    schemes, weak = [], []
    for (sender, receiver, limit), txs in groups.items():
        found = []
        if receiver not in book.shops:  # три одинаковые покупки в магазине никого не обманывают
            found = find_series(txs, timedelta(hours=c.SPLIT_HOURS),
                                lambda window: len(window) >= c.SPLIT_MIN_COUNT)
        for series in found:
            text = f"{transfers(len(series))} чуть ниже {money(limit)} одному получателю"
            schemes.append(Scheme(c.SPLIT, rows_of(series), text,
                                  {sender: c.SENDER, receiver: c.RECEIVER}, {"limit": limit}))
        if not found:
            weak += [Weak(t.row, "near_limit", f"Сумма чуть ниже круглой границы {money(limit)}")
                     for t in txs]
    return schemes, weak


def limit_just_above(amount):
    for limit in c.SPLIT_LIMITS:
        if c.SPLIT_MIN_SHARE * limit <= amount < limit:
            return limit
    return None


# ---------- Ночная серия ----------

def is_night(time):
    return c.NIGHT_FROM <= time.hour < c.NIGHT_TO


def find_night_series(book):
    schemes, weak = [], []
    for sender, outgoing in book.sent.items():
        at_night = [t for t in outgoing if is_night(t.time)]
        to_people = [t for t in at_night if t.receiver not in book.shops]  # ночные покупки это не серия
        found = find_series(to_people, timedelta(minutes=c.NIGHT_WINDOW_MIN),
                            lambda window: len({t.receiver for t in window}) >= c.NIGHT_MIN_RECEIVERS)
        for series in found:
            text = f"{transfers(len(series))} разным людям подряд ночью"
            schemes.append(Scheme(c.NIGHT, rows_of(series), text, {sender: c.SENDER}))
        in_series = {t.row for series in found for t in series}
        weak += [Weak(t.row, "night", f"Перевод ночью, в {clock(t.time)}")
                 for t in at_night if t.row not in in_series]
    return schemes, weak


# ---------- Два города ----------

def find_two_cities(book):
    schemes, weak = [], []
    for sender, outgoing in book.sent.items():
        home = home_city(outgoing)
        checked = set()
        for before, now in zip(outgoing, outgoing[1:]):
            spent_min = max((now.time - before.time).total_seconds() / 60, 1)
            km = c.CITY_KM.get(frozenset((before.city, now.city)))
            if not too_fast(before.city, now.city, spent_min, km):
                continue
            t = now if now.city != home else before  # подозрителен перевод не из родного города
            if t.row in checked:
                continue  # уехал и вернулся: это одна и та же операция, второй раз не считаем
            checked.add(t.row)
            text = f"{before.city} и {now.city} за {span(max(1, minutes_between(before.time, now.time)))}"
            if km is None:  # не знаем расстояния, значит, не знаем и скорости: это повод проверить, а не схема
                weak.append(Weak(t.row, "unknown_cities", f"{text}, расстояние между ними неизвестно"))
            elif book.ratio[t.row] >= c.CITY_MIN_RATIO:
                schemes.append(Scheme(
                    c.CITIES, [t.row], f"{text}, и сумма {ratio_text(book, t)}",
                    {sender: c.SENDER}, {"where": text}))
            else:
                weak.append(Weak(t.row, "two_cities", text))
    return schemes, weak


def home_city(outgoing):
    """Город, откуда счёт платит чаще всего. При равенстве первый по алфавиту."""
    cities = Counter(t.city for t in outgoing if t.city)
    return min(cities, key=lambda city: (-cities[city], city), default="")


def too_fast(city_a, city_b, spent_min, km):
    """km: расстояние или None, если такой пары городов нет в таблице."""
    if not city_a or not city_b or city_a == city_b:
        return False
    if km is None:
        return spent_min <= c.UNKNOWN_CITY_MIN
    return km / (spent_min / 60) > c.MAX_SPEED_KMH


# ---------- Необычная сумма и новый счёт ----------

def find_unusual_amounts(book, in_schemes):
    schemes, weak = [], []
    for t in book.txs:
        ratio = book.ratio[t.row]
        text = f"Сумма {ratio_text(book, t)}"
        if ratio >= c.UNUSUAL_RATIO and t.amount >= c.UNUSUAL_MIN_AMOUNT:
            if t.receiver in book.shops:
                weak.append(Weak(t.row, "shop_purchase", f"{text}. Но получатель похож на магазин"))
            else:
                roles = {} if t.row in in_schemes else {t.sender: c.SENDER}
                schemes.append(Scheme(c.UNUSUAL, [t.row], text, roles,
                                      {"ratio": ratio, "own_history": book.has_history(t)}))
        elif ratio >= c.WEAK_RATIO:
            weak.append(Weak(t.row, "raised_amount", text))
    return schemes, weak


def find_new_accounts(book):
    return [Weak(t.row, "new_account", f"Счёту отправителя всего {count(t.age, 'день', 'дня', 'дней')}")
            for t in book.txs if t.age < c.NEW_ACCOUNT_DAYS]
