"""Пропущенная строка файла: у каких счетов из-за неё оценка может быть неточной.

Сам перевод не угадываем и оценки не меняем. Ищем счета, через которые рядом с ним шли деньги: без одного звена
рвётся вся цепочка, круг или сборщик, и опасный счёт по соседству может остаться с нулём.
"""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import config as c

CHAIN_GAP = timedelta(minutes=c.CHAIN_MAX_GAP_MIN)
CIRCLE_TIME = timedelta(hours=c.CIRCLE_MAX_HOURS)
COLLECT_TIME = timedelta(hours=c.COLLECT_HOURS + c.COLLECT_OUT_HOURS)
BACK, FORWARD = -1, 1


@dataclass
class Transfer:
    sender: str
    receiver: str
    time: datetime = None   # None: в пропущенной строке не прочитать, подойдёт любое
    amount: float = None    # тоже
    line: int = None        # номер строки есть только у пропущенных

    @property
    def big(self):
        """Такой перевод может быть звеном цепочки или круга."""
        return self.amount is None or self.amount >= min(c.CHAIN_MIN_AMOUNT, c.CIRCLE_MIN_AMOUNT)


def find_gaps(transfers, lost):
    """{счёт: готовая фраза}. transfers: посчитанные переводы, lost: пропущенные."""
    if not lost:
        return {}
    own, near = defaultdict(set), defaultdict(set)   # счёт -> номера пропущенных строк
    routes = Routes(transfers + lost)
    for transfer in lost:
        for account in (transfer.sender, transfer.receiver):
            own[account].add(transfer.line)
        for account in routes.chain(transfer) | routes.circle(transfer) | routes.collector(transfer):
            near[account].add(transfer.line)
    known = {account for transfer in transfers for account in (transfer.sender, transfer.receiver)}
    texts = {account: gap_text(near[account], "рядом с переводами этого счёта") for account in near}
    texts |= {account: gap_text(own[account], "с переводом этого счёта") for account in own}
    return {account: texts[account] for account in sorted(known.intersection(texts))}


def gap_text(lines, where):
    what = "Пропущена строка" if len(lines) == 1 else "Пропущены строки"
    return f"{what} {numbers(sorted(lines))} {where}. Оценка может быть неточной."


def numbers(lines):
    """«5, 9 и другие»: длинный список номеров не поможет, они все есть под выпиской."""
    return ", ".join(map(str, lines[:c.MAX_ERROR_EXAMPLES])) + (" и другие" if len(lines) > c.MAX_ERROR_EXAMPLES else "")


class Routes:
    """Куда и откуда шли деньги рядом с пропущенным переводом. Пороги те же, что у правил."""

    def __init__(self, transfers):
        self.all = index(transfers)
        self.big = index(transfer for transfer in transfers if transfer.big)
        self.taken = index(transfer for transfer in transfers if transfer.line is None)

    def walk(self, account, time, way, window, max_steps):
        """Идёт по крупным переводам назад или вперёд по времени: {счёт: (путь до него, время последнего шага)}."""
        found = {account: ((account,), time)}
        queue = [account]
        for name in queue:
            path, now = found[name]
            if len(path) > max_steps or len(found) > c.CIRCLE_MAX_STEPS:
                break   # дальше в очереди пути не короче
            for other, step in near(self.big[way][name], now, way, window):
                if other not in found:
                    found[other] = (path + (other,), step)
                    queue.append(other)
        return found

    def chain(self, lost):
        """Меняется только обрывок короче цепочки, поэтому дальше двух шагов не смотрим."""
        if not lost.big:
            return set()
        steps = c.CHAIN_MIN_LENGTH - 1
        before = self.walk(lost.sender, lost.time, BACK, CHAIN_GAP, steps)
        after = self.walk(lost.receiver, lost.time, FORWARD, CHAIN_GAP, steps)
        if longest(before) + 1 + longest(after) < c.CHAIN_MIN_LENGTH:
            return set()
        accounts = set(before) | set(after)
        # Сумму могли раздробить: без одной части дальше прошло слишком мало, и остальные части тоже не звенья.
        for account, way in ((lost.sender, FORWARD), (lost.receiver, BACK)):
            for other, time in around(self.big[way][account], lost.time, CHAIN_GAP):
                accounts |= set(self.walk(other, time, way, CHAIN_GAP, steps))
        return accounts

    def circle(self, lost):
        """Круг был, если деньги от получателя дошли туда же, откуда пришли к отправителю."""
        if not lost.big:
            return set()
        steps = c.CIRCLE_MAX_LENGTH - 1
        before = self.walk(lost.sender, lost.time, BACK, CIRCLE_TIME, steps)
        after = self.walk(lost.receiver, lost.time, FORWARD, CIRCLE_TIME, steps)
        accounts = set()
        for start in set(before) & set(after):
            (back, began), (on, ended) = before[start], after[start]
            length = len(back) + len(on) - 1
            quick = began is None or ended is None or ended - began <= CIRCLE_TIME
            if c.CIRCLE_MIN_MIDDLE < length <= c.CIRCLE_MAX_LENGTH and quick:
                accounts |= set(back) | set(on)
        return accounts

    def collector(self, lost):
        """Без вывода денег сборщика не видно, а без одного из переводов ему может не хватить отправителей."""
        accounts = set()
        for account, paid_out in ((lost.sender, True), (lost.receiver, False)):
            people = self.payers(self.all, account, lost.time)
            enough = len(self.payers(self.taken, account, lost.time)) >= c.COLLECT_MIN_SENDERS
            if len(people) >= c.COLLECT_MIN_SENDERS and (paid_out or not enough):
                accounts |= people | {account}
                accounts |= {other for other, _ in around(self.all[FORWARD][account], lost.time, COLLECT_TIME)}
        return accounts

    def payers(self, transfers, account, time):
        return {other for other, _ in around(transfers[BACK][account], time, COLLECT_TIME)}


def index(transfers):
    """{куда смотрим: {счёт: {сосед: время переводов по порядку}}}. Пустое время стоит первым."""
    links = {FORWARD: defaultdict(lambda: defaultdict(list)), BACK: defaultdict(lambda: defaultdict(list))}
    for transfer in sorted(transfers, key=lambda transfer: transfer.time or datetime.min):
        links[FORWARD][transfer.sender][transfer.receiver].append(transfer.time)
        links[BACK][transfer.receiver][transfer.sender].append(transfer.time)
    return links


def near(neighbours, now, way, window):
    """Соседи, с которыми был перевод не позже окна: (счёт, время ближайшего). Неизвестное время подходит всегда."""
    for other, times in neighbours.items():
        if times[0] is None:
            yield other, now
        elif now is None:
            yield other, times[0 if way == FORWARD else -1]
        else:
            place = bisect_left(times, now) if way == FORWARD else bisect_right(times, now) - 1
            if 0 <= place < len(times) and abs(times[place] - now) <= window:
                yield other, times[place]


def around(neighbours, now, window):
    """То же в обе стороны по времени."""
    return dict([*near(neighbours, now, BACK, window), *near(neighbours, now, FORWARD, window)]).items()


def longest(found):
    return max(len(path) for path, _ in found.values()) - 1
