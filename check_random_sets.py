"""Проверка на придуманных данных: числа для таблицы «Насколько это точно» в README.

Берём обычные переводы из файла организаторов и добавляем к ним схемы и ловушки, про которые мы
точно знаем, что это. Потом смотрим, сколько схем нашла программа и сколько раз ошиблась.

Запуск: python check_random_sets.py [сколько наборов]
Каждый набор задан своим номером, поэтому числа при каждом запуске одинаковы.
"""
import random
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

from tracelite.api import analyse, load_csv
from tracelite.config import HIGH_FROM, MEDIUM_FROM

SETS = 60
CITIES = ["Актобе", "Астана", "Алматы", "Караганда", "Атырау", "Шымкент", "Уральск"]


class Background:
    """Обычные переводы организаторов, их счета и магазины."""

    def __init__(self):
        result = analyse(load_csv(Path(__file__).parent / "data" / "transactions.csv").df)
        calm = result.tx["risk_score"] < MEDIUM_FROM
        self.tx = result.tx.loc[calm].drop(columns=["risk_score", "risk_level", "reasons", "case_ids"])
        self.shops = sorted(result.shops)
        self.people = sorted((set(self.tx["sender_account"]) | set(self.tx["receiver_account"])) - set(self.shops))
        by_sender = self.tx.groupby("sender_account")
        self.home = by_sender["city"].agg(lambda city: city.mode()[0]).to_dict()
        self.age = by_sender["sender_account_age_days"].max().to_dict()
        self.usual = by_sender["amount"].median().to_dict()


class RandomSet:
    """Один набор. hard_share: какая доля схем намеренно обходит наши пороги."""

    def __init__(self, base, seed, hard_share):
        self.base, self.random, self.hard_share = base, random.Random(seed), hard_share
        self.rows, self.schemes = [], set()
        self.next_account = 300
        for _ in range(3):
            self.add_schemes(hard=self.random.random() < hard_share)

    def between(self, low, high):
        return self.random.uniform(low, high)

    def minutes(self, low, high):
        return timedelta(minutes=self.between(low, high))

    def moment(self, from_hour, to_hour):
        return pd.Timestamp("2026-11-02") + timedelta(
            days=self.random.randint(0, 26), minutes=self.between(from_hour * 60, to_hour * 60))

    def new_account(self):
        self.next_account += 1
        return f"ACC0{self.next_account - 1}"

    def add(self, is_scheme, time, sender, receiver, amount, channel="mobile", age=None):
        tx_id = f"S{len(self.rows) + 1:05d}"
        city = self.base.home.get(sender) or self.random.choice(CITIES)
        age = age or int(self.base.age.get(sender, 0)) or self.random.randint(5, 40)
        self.rows.append((tx_id, time, sender, receiver, int(amount), channel, city, age))
        if is_scheme:
            self.schemes.add(tx_id)

    def add_schemes(self, hard):
        self.add_chain(hard)
        self.add_circle(hard)
        self.add_collector(hard)
        self.add_split(hard)
        self.add_night(hard)
        self.add_unusual(hard)
        self.add_traps(hard)

    # Схемы. В сложном варианте деньги идут медленнее, частями и ближе к порогам.

    def add_chain(self, hard):
        time, amount = self.moment(8, 20), self.between(150e3, 900e3)
        accounts = [self.random.choice(self.base.people)]
        accounts += [self.new_account() for _ in range(self.random.randint(3, 6))]
        for sender, receiver in zip(accounts, accounts[1:]):
            self.add(True, time, sender, receiver, amount)
            amount *= self.between(.7, .99) if hard else self.between(.86, .99)
            time += self.minutes(30, 300) if hard else self.minutes(5, 90)

    def add_circle(self, hard):
        time, amount = self.moment(8, 18), self.between(120e3, 500e3)
        accounts = self.random.sample(self.base.people, self.random.randint(3, 5))
        for sender, receiver in zip(accounts, accounts[1:] + accounts[:1]):
            self.add(True, time, sender, receiver, amount, "web")
            amount *= self.between(.95, .995)
            time += self.minutes(300, 1800) if hard else self.minutes(30, 300)

    def add_collector(self, hard):
        account, time, total = self.new_account(), self.moment(8, 20), 0
        count = self.random.randint(5, 9) if hard else self.random.randint(8, 14)
        for sender in self.random.sample(self.base.people, count):
            amount = self.between(10e3, 60e3)
            total += amount
            self.add(True, time, sender, account, amount)
            time += self.minutes(10, 240)
        time += self.minutes(30, 600)
        self.add(True, time, account, self.new_account(), total * self.between(.85, .98),
                 age=self.random.randint(3, 25))

    def add_split(self, hard):
        sender, receiver = self.random.sample(self.base.people, 2)
        limit, time = self.random.choice([50e3, 100e3, 200e3]), self.moment(9, 16)
        for _ in range(self.random.randint(3, 6)):
            share = self.between(.88, .99) if hard else self.between(.96, .999)
            self.add(True, time, sender, receiver, limit * share)
            time += self.minutes(10, 90)

    def add_night(self, hard):
        sender = self.random.choice(self.base.people)
        time = self.moment(0, 6.5) if hard else self.moment(0, 5)
        for receiver in self.random.sample(self.base.people, self.random.randint(3, 6)):
            self.add(True, time, sender, receiver, self.between(20e3, 150e3))
            time += self.minutes(4, 20) if hard else self.minutes(1, 6)

    def add_unusual(self, hard):
        sender = self.random.choice(self.base.people)
        time, receiver = self.moment(9, 21), self.random.choice(self.base.people)
        if hard:
            amount = self.between(60e3, 150e3)
        else:
            amount = max(100e3, self.base.usual.get(sender, 1e4)) * self.between(12, 40)
        self.add(True, time, sender, receiver, amount)

    # Ловушки: похоже на схему, но тревоги быть не должно.

    def add_traps(self, hard):
        boss, time = self.new_account(), self.moment(9, 10)
        for worker in self.random.sample(self.base.people, 14):  # зарплата
            self.add(False, time, boss, worker, self.between(150e3, 400e3), "web", self.random.randint(400, 2000))
            time += self.minutes(.5, 5)
        friend, time = self.random.choice(self.base.people), self.moment(9, 12)
        others = [person for person in self.base.people if person != friend]
        for person in self.random.sample(others, 12):  # сбор на подарок
            self.add(False, time, person, friend, 5000)
            time += self.minutes(5, 200)
        time, buyer = self.moment(10, 20), self.random.choice(self.base.people)
        self.add(False, time, buyer, self.random.choice(self.base.shops), self.between(5e5, 5e6), "web")
        sender, receiver = self.random.sample(self.base.people, 2)  # вернули долг, и он сразу заплатил за квартиру
        time = self.moment(9, 18)
        debt = self.between(100e3, 200e3) if hard else self.between(30e3, 90e3)
        self.add(False, time, sender, receiver, debt)
        self.add(False, time + timedelta(minutes=40), receiver, self.random.choice(self.base.people), int(debt) * .95)

    def table(self):
        df = pd.concat([self.base.tx, pd.DataFrame(self.rows, columns=self.base.tx.columns)], ignore_index=True)
        return df[df["sender_account"] != df["receiver_account"]]


def measure(base, hard_share, sets=SETS):
    """Возвращает (сколько операций схем нашли, сколько их было, сколько тревог всего)."""
    found = planted = alarms = 0
    for seed in range(sets):
        one = RandomSet(base, seed, hard_share)
        tx = analyse(one.table()).tx
        high = set(tx.loc[tx["risk_score"] >= HIGH_FROM, "transaction_id"])
        planted += len(one.schemes & set(tx["transaction_id"]))
        found += len(high & one.schemes)
        alarms += len(high)
    return found, planted, alarms


def main(sets=SETS):
    base = Background()
    for hard_share, name in ((0, "похожие схемы"), (1, "схемы обходят пороги")):
        found, planted, alarms = measure(base, hard_share, sets)
        print(f"{name}, {sets} наборов: найдено {found} из {planted} операций схем ({found / planted:.1%}), "
              f"верных тревог {found} из {alarms} ({found / alarms:.1%})")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*map(int, sys.argv[1:2]))
