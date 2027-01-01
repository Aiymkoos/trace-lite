"""Каждое правило: самый маленький пример, где оно срабатывает, и пример чуть за порогом."""
import time
from itertools import combinations
from random import Random
from types import SimpleNamespace

import pandas as pd
import pytest
from conftest import habit, kinds, scores, table, tx

from tracelite.api import analyse
from tracelite import config
from tracelite.rules import parts_that_fit
from tracelite.scoring import NO_SIGNS, NO_SIGNS_NO_HISTORY


def run(rows):
    return analyse(table(rows))


def reasons(result, id):
    return result.tx.set_index("transaction_id").loc[id, "reasons"]


def account(result, name):
    return result.accounts.set_index("account").loc[name]


# ---------- Цепочка ----------

def chain(amount=200_000, share=0.95, gap_min=30, length=3):
    rows = []
    for i in range(length):
        total = gap_min * i
        rows.append(tx(f"C{i}", f"10 {10 + total // 60}:{total % 60:02d}", f"A{i}", f"A{i + 1}", amount))
        amount = round(amount * share)
    return rows


def test_chain_found():
    result = run(chain())
    assert kinds(result) == ["Цепочка"]
    assert result.cases[0]["roles"] == {"A0": "источник", "A1": "посредник", "A2": "посредник", "A3": "получатель"}
    assert all(scores(result)[f"C{i}"] >= 90 for i in range(3))


@pytest.mark.parametrize("change", [
    {"length": 2},          # только два перевода подряд
    {"gap_min": 121},       # деньги пролежали дольше двух часов
    {"share": 0.79},        # дальше ушло меньше 80%
    {"share": 1.06},        # ушло больше, чем пришло
    {"amount": 99_000},     # мелкая сумма
])
def test_chain_just_over_the_line(change):
    assert "Цепочка" not in kinds(run(chain(**change)))


def test_chain_says_how_fast_and_how_much_went_on():
    result = run(chain(gap_min=27))
    assert reasons(result, "C0")[0] == "Звено цепочки из 3 переводов: за 27 минут дальше ушло 95% денег"
    assert reasons(result, "C2")[0] == (
        "Звено цепочки из 3 переводов: деньги дошли сюда за 54 минуты от первого перевода")
    assert account(result, "A1")["reasons"] == [
        "Посредник в цепочке из 3 переводов: получил 200 000 ₸, отправил 190 000 ₸, за 27 минут дальше ушло 95% денег"]


def test_speed_in_the_real_file_is_the_same_as_in_the_steps(main_analysis):
    """Время и долю в причинах сверяем с самими переводами: для каждого посредника считаем заново."""
    seen = 0
    for case in main_analysis.cases:
        for name, role in case["roles"].items():
            if case["kind"] != "Цепочка" or role != "посредник":
                continue
            got = [s for s in case["steps"] if s["receiver"] == name]
            gave = [s for s in case["steps"] if s["sender"] == name]
            share = round(100 * sum(s["amount"] for s in gave) / sum(s["amount"] for s in got))
            spent = gave[-1]["time"].floor("min") - got[0]["time"].floor("min")
            text = case["reasons"][name]
            assert f"за {spent.seconds // 60} минут" in text and f"дальше ушло {share}% денег" in text, text
            seen += 1
    assert seen == 21


def test_chain_with_split_and_merge():
    result = run([
        tx("S1", "10 10:00", "A", "B", 600_000),
        tx("S2", "10 10:20", "B", "C", 300_000), tx("S3", "10 10:25", "B", "D", 280_000),
        tx("S4", "10 10:50", "C", "E", 290_000), tx("S5", "10 10:55", "D", "E", 270_000),
        tx("S6", "10 11:20", "E", "F", 550_000),
    ])
    case = result.cases[0]
    assert case["kind"] == "Цепочка" and set(case["tx_ids"]) >= {"S1", "S2", "S3", "S4", "S5"}
    assert case["total"] == 600_000  # одни и те же деньги не считаем несколько раз
    assert reasons(result, "S1")[0].endswith(": за 25 минут дальше ушло 97% денег")   # две части: 300 000 и 280 000


# ---------- Круг ----------

def circle(amount=150_000, share=0.98, step_hours=2, middle=2):
    accounts = [f"K{i}" for i in range(middle + 1)] + ["K0"]
    rows = []
    for i, (a, b) in enumerate(zip(accounts, accounts[1:])):
        hours = i * step_hours
        rows.append(tx(f"K{i}", f"{10 + hours // 24} {hours % 24:02d}:30", a, b, amount))
        amount = round(amount * share)
    return rows


def test_circle_found():
    result = run(circle())
    assert "Круг" in kinds(result)
    case = next(case for case in result.cases if case["kind"] == "Круг")
    assert set(case["roles"].values()) == {"участник круга"}


@pytest.mark.parametrize("change", [
    {"middle": 1},          # просто вернули долг
    {"step_hours": 37},     # круг закрылся через 74 часа
    {"share": 0.79},        # вернулась не вся сумма
    {"amount": 99_000},
])
def test_circle_just_over_the_line(change):
    assert "Круг" not in kinds(run(circle(**change)))


def test_transfer_before_a_circle_is_not_a_chain():
    """Кто-то прислал деньги, и они пошли по кругу. Один перевод цепочкой не называем."""
    before = [tx("FIRST", "10 00:01", "X", "K0", 153_000)]
    result = run(before + habit("X", 150_000) + circle(step_hours=1))
    assert "Круг" in kinds(result) and "Цепочка" not in kinds(result)
    assert scores(result)["FIRST"] < 70


def test_three_transfers_before_a_circle_are_not_a_chain():
    """Трое перевели X, потом X пустил деньги по кругу: посредников тут нет, цепочки тоже."""
    rows = [tx(f"A{i}", f"5 11:{30 + i}", f"P{i}", "X", 510_000) for i in range(3)]
    rows += [tx("C1", "5 12:00", "X", "Y", 500_000), tx("C2", "5 12:30", "Y", "Z", 490_000),
             tx("C3", "5 13:00", "Z", "X", 480_000)]
    result = analyse(pd.DataFrame(rows))  # без фона: в файле только эти шесть переводов
    assert kinds(result) == ["Круг"]
    assert [scores(result)[f"A{i}"] for i in range(3)] == [50, 50, 50]


def test_chain_next_to_a_circle_is_still_found():
    """Часть денег пошла по кругу, часть по настоящей цепочке: видны обе схемы."""
    result = run([
        tx("A", "5 11:30", "P", "X", 1_000_000),
        tx("C1", "5 12:00", "X", "Y", 500_000), tx("C2", "5 12:30", "Y", "Z", 490_000),
        tx("C3", "5 13:00", "Z", "X", 480_000),
        tx("L1", "5 12:10", "X", "B", 480_000), tx("L2", "5 12:40", "B", "C", 470_000),
        tx("L3", "5 13:10", "C", "D", 460_000),
    ])
    assert kinds(result) == ["Круг", "Цепочка"]
    chain_case = next(case for case in result.cases if case["kind"] == "Цепочка")
    assert set(chain_case["tx_ids"]) == {"A", "L1", "L2", "L3"}


def test_busy_account_does_not_hang():
    """400 переводов пришло и 400 ушло за два часа. Раньше такой файл считался больше 12 секунд."""
    start = pd.Timestamp("2026-11-05 10:00")
    rows = []
    for i in range(400):
        rows.append(tx(f"I{i}", "5 10:00", f"S{i}", "УЗЕЛ", 5_000_000 + i)
                    | {"timestamp": start + pd.Timedelta(seconds=10 * i)})
        rows.append(tx(f"O{i}", "5 10:00", "УЗЕЛ", f"R{i}", 100_000 + i)
                    | {"timestamp": start + pd.Timedelta(minutes=20, seconds=10 * i)})
    began = time.perf_counter()
    result = analyse(pd.DataFrame(rows))
    assert time.perf_counter() - began < 5
    assert len(result.tx) == 800


def test_parts_are_the_same_as_in_a_simple_search():
    """Быстрый подбор частей обязан давать тот же ответ, что и простой перебор."""
    random = Random(1)
    for _ in range(60):
        parts = [SimpleNamespace(amount=random.randint(5, 600) * 1000.0) for _ in range(random.randint(1, 12))]
        received = random.randint(200, 900) * 1000.0
        simple = next((list(some) for size in range(1, 6) for some in combinations(parts, size)
                       if 0.80 <= sum(x.amount for x in some) / received <= 1.05), None)
        assert parts_that_fit(parts, received) == simple


# ---------- Сборщик ----------

def collector(people=8, step_hours=5, out_share=0.8):
    rows = [tx(f"S{i}", f"{10 + (8 + i * step_hours) // 24} {(8 + i * step_hours) % 24:02d}:00",
               f"P{i}", "СБОР", 20_000) for i in range(people)]
    return rows + [tx("OUT", "12 18:00", "СБОР", "ДАЛЬШЕ", round(20_000 * people * out_share))]


def test_collector_found():
    result = run(collector())
    assert "Сборщик" in kinds(result)
    accounts = result.accounts.set_index("account")
    assert accounts.loc["СБОР", "score"] == 80
    assert accounts.loc["P0", "score"] == 48  # отправитель может быть жертвой


@pytest.mark.parametrize("change", [
    {"people": 7},
    {"step_hours": 7},      # восьмой человек перевёл через 49 часов
    {"out_share": 0.79},
])
def test_collector_just_over_the_line(change):
    assert "Сборщик" not in kinds(run(collector(**change)))


def test_collector_late_withdrawal_is_not_a_scheme():
    rows = collector()[:-1] + [tx("OUT", "12 19:00", "СБОР", "ДАЛЬШЕ", 160_000)]
    assert "Сборщик" in kinds(run(rows))
    rows[-1] = tx("OUT", "12 19:01", "СБОР", "ДАЛЬШЕ", 160_000)  # прошли сутки и минута
    assert "Сборщик" not in kinds(run(rows))


def test_collector_does_not_hide_behind_a_gift():
    gift = [tx(f"G{i}", f"4 1{i}:00", f"ДРУГ{i}", "СБОР", 5_000) for i in range(9)]
    crowd = [tx(f"K{i}", f"20 {8 + i}:00", f"P{i}", "СБОР", 25_000 + i * 500) for i in range(11)]
    out = [tx("OUT", "21 07:00", "СБОР", "ДАЛЬШЕ", 290_000)]
    result = run(gift + crowd + out)
    assert kinds(result) == ["Сборщик"]
    assert set(result.cases[0]["tx_ids"]) == {f"K{i}" for i in range(11)} | {"OUT"}
    assert scores(result)["G0"] < 40
    assert [note["kind"] for note in result.safe_notes] == ["Сбор на подарок"]


def test_collector_right_after_a_gift():
    """Второй сбор начался меньше чем через двое суток после конца первого."""
    gift = [tx(f"G{i}", f"{4 + i // 5} {10 + i % 5}:00", f"ДРУГ{i}", "СБОР", 5_000) for i in range(9)]
    crowd = [tx(f"K{i}", f"6 {12 + i}:00", f"P{i}", "СБОР", 25_000) for i in range(11)]
    assert kinds(run(gift + crowd + [tx("OUT", "7 07:00", "СБОР", "ДАЛЬШЕ", 270_000)])) == ["Сборщик"]


def test_piece_of_a_gift_is_not_a_collector():
    """Подарок на 60 000 ₸ не тронули, а обычные покупки не должны сойти за вывод его половины."""
    gift = [tx(f"G{i}", f"{10 + i // 6} {10 + i % 6}:00", f"ДРУГ{i}", "СБОР", 5_000) for i in range(12)]
    usual = [tx("U1", "12 15:30", "P", "СБОР", 19_500), tx("U2", "12 19:00", "СБОР", "R1", 47_000),
             tx("U3", "13 10:00", "СБОР", "R2", 17_000)]
    assert kinds(run(gift + usual)) == []


def test_gift_bought_in_a_shop_is_not_a_withdrawal():
    """Люди скинулись на подарок, и его сразу купили. Те же деньги не в магазин это уже вывод."""
    gift = [tx(f"G{i}", f"12 1{i}:00", f"ДРУГ{i}", "СБОР", 5_000) for i in range(9)]
    bought = run(shop_history() + gift + [tx("OUT", "12 20:00", "СБОР", "МАГАЗИН0", 45_000)])
    assert kinds(bought) == [] and scores(bought)["G0"] < 40
    assert kinds(run(shop_history() + gift + [tx("OUT", "12 20:00", "СБОР", "ДАЛЬШЕ", 45_000)])) == ["Сборщик"]


def test_gift_in_the_real_file_bought_in_a_shop(main_df, main_analysis):
    """Тот же случай на файле организаторов: 13 человек скинулись ACC0058, он купил подарок в магазине ACC0109."""
    assert "ACC0109" in main_analysis.shops
    extra = main_df.iloc[[0]].assign(transaction_id="GIFT", timestamp=pd.Timestamp("2026-11-18 12:30"),
                                     sender_account="ACC0058", receiver_account="ACC0109", amount=62_000)
    result = analyse(pd.concat([main_df, extra], ignore_index=True))
    assert kinds(result) == kinds(main_analysis)
    assert sum(result.tx["risk_score"] >= 70) == sum(main_analysis.tx["risk_score"] >= 70) == 102


# ---------- Под порог ----------

def split(count=3, amount=49_000, step_hours=2):
    return [tx(f"L{i}", f"{10 + (8 + i * step_hours) // 24} {(8 + i * step_hours) % 24:02d}:00",
               "S", "R", amount) for i in range(count)]


def test_split_found():
    result = run(split())
    assert kinds(result) == ["Под порог"] and scores(result)["L0"] == 80


@pytest.mark.parametrize("limit", config.SPLIT_LIMITS)
def test_split_works_for_every_limit(limit):
    assert "Под порог" in kinds(run(split(amount=round(limit * 0.96))))


@pytest.mark.parametrize("change", [
    {"count": 2},
    {"amount": 50_000},     # ровно порог, а не чуть ниже
    {"amount": 47_400},     # 94,8% от порога
    {"step_hours": 25},     # не больше одного перевода в сутки
])
def test_split_just_over_the_line(change):
    assert "Под порог" not in kinds(run(split(**change)))


def test_split_needs_all_three_within_one_day():
    """Три перевода через 20 часов растянулись на 40 часов: это не серия за сутки."""
    assert kinds(run(split(step_hours=20))) == []
    assert kinds(run(split(step_hours=12))) == ["Под порог"]


def test_two_splits_are_two_cases():
    rows = [tx(f"P{day}{i}", f"{day} 1{i}:10", "S", "R", 49_500 + i * 100) for day in (10, 20) for i in range(3)]
    result = run(rows)
    assert kinds(result) == ["Под порог", "Под порог"]
    assert [len(case["tx_ids"]) for case in result.cases] == [3, 3]
    assert "3 перевода чуть ниже 50 000 ₸" in reasons(result, "P100")[0]


def shop_history():
    """Десять дней разные люди платили трём магазинам."""
    return [tx(f"B{shop}{i}", f"{i + 1} 18:00", f"ПОКУПАТЕЛЬ{i}", f"МАГАЗИН{shop}", 3_000)
            for shop in range(3) for i in range(10)]


def test_three_equal_purchases_in_a_shop_are_not_a_split():
    rows = [tx(f"Q{i}", f"12 1{i}:10", "S", "МАГАЗИН0", 49_900) for i in range(3)]
    result = run(shop_history() + rows)
    assert kinds(result) == [] and max(scores(result)[f"Q{i}"] for i in range(3)) <= 40
    assert "Сумма чуть ниже круглой границы 50 000 ₸" in reasons(result, "Q0")  # слабый признак остался


# ---------- Ночная серия ----------

def night(receivers=3, step_min=10, hour="02"):
    return [tx(f"N{i}", f"10 {hour}:{i * step_min:02d}", "S", f"R{i}", 12_000) for i in range(receivers)]


def test_night_found():
    result = run(night())
    assert kinds(result) == ["Ночная серия"]
    assert set(result.accounts.set_index("account").loc[["R0", "R1", "R2"], "score"]) == {0}


@pytest.mark.parametrize("change", [
    {"receivers": 2},
    {"step_min": 16},       # третий перевод через 32 минуты
    {"hour": "06"},         # уже утро
])
def test_night_just_over_the_line(change):
    assert "Ночная серия" not in kinds(run(night(**change)))


def test_two_nights_are_two_cases():
    rows = [tx(f"M{day}{i}", f"{day} 02:{10 + i * 4}", "S", f"R{i}", 30_000 + i * 1000)
            for day in (10, 20) for i in range(4)]
    result = run(rows)
    assert kinds(result) == ["Ночная серия", "Ночная серия"]
    assert all("4 перевода разным людям за 12 минут" in case["title"] for case in result.cases)


def test_night_purchases_are_not_a_series():
    rows = [tx(f"N{i}", f"12 01:{10 + i * 8}", "S", f"МАГАЗИН{i}", amount)
            for i, amount in enumerate((3_500, 2_800, 4_100))]
    result = run(shop_history() + rows)
    assert kinds(result) == []
    assert scores(result)["N0"] == 10 and reasons(result, "N0") == ["Перевод ночью, в 01:10"]


# ---------- Два города ----------

def cities(minutes=30, amount=20_000):
    return habit("S", 10_000) + [
        tx("G1", "10 15:00", "S", "R", 10_000),
        tx("G2", f"10 {15 + minutes // 60}:{minutes % 60:02d}", "S", "R", amount, city="Шымкент")]


def test_two_cities_found():
    result = run(cities())
    assert kinds(result) == ["Два города"] and scores(result)["G2"] == 75


def test_two_cities_needs_both_speed_and_amount():
    assert kinds(run(cities(minutes=70))) == []                 # 980 км за 70 минут: можно на самолёте
    result = run(cities(amount=19_900))                         # сумма меньше чем вдвое выше обычной
    assert kinds(result) == [] and scores(result)["G2"] == 40


def test_two_cities_there_and_back_is_one_case():
    rows = cities() + [tx("G3", "10 16:00", "S", "R", 10_000)]
    result = run(rows)
    assert kinds(result) == ["Два города"] and scores(result)["G2"] == 75
    calm = run(cities(amount=10_000) + [tx("G3", "10 16:00", "S", "R", 10_000)])
    assert kinds(calm) == [] and scores(calm)["G2"] == 40


@pytest.mark.parametrize("amount", [10_000, 20_000, 900_000])
def test_unknown_distance_is_never_a_scheme(amount):
    """Кокшетау нет в таблице расстояний. Раньше программа считала, что до него 500 км, и давала 75."""
    rows = [row | {"city": "Кокшетау"} if row["transaction_id"] == "G2" else row for row in cities(amount=amount)]
    result = run(rows)
    assert "Два города" not in kinds(result)
    assert "Астана и Кокшетау за 30 минут, расстояние между ними неизвестно" in reasons(result, "G2")


@pytest.mark.parametrize("first, second", [
    ("Астана", "астана"), ("Астана", "г. Астана "), ("Нур-Султан", "Астана"), ("Ақтөбе", "Актобе"), ("АЛМАТЫ", "Алма-Ата"),
    ("Almaty", "Алматы"), ("Орал", "Уральск"), ("Қарағанды қаласы", "Караганда"), ("Экибастуз", "ЭКИБАСТУЗ"),
])
def test_one_city_written_differently_is_one_city(first, second):
    rows = [row | {"city": second if row["transaction_id"] == "G2" else first} for row in cities()]
    result = run(rows)
    assert scores(result)["G2"] == 0 and not any("расстояние" in text for text in reasons(result, "G2"))


def test_other_spelling_still_finds_two_cities():
    usual = run(cities())
    names = {"Астана": "нұр-сұлтан", "Шымкент": "Чимкент", "Алматы": "алма-ата", "Актобе": "АҚТӨБЕ"}
    assert {row["city"] for row in cities()} <= set(names)
    assert scores(run([row | {"city": names[row["city"]]} for row in cities()])) == scores(usual)
    assert max(scores(usual).values()) >= 70


def test_unknown_distance_alone_is_a_low_risk():
    rows = [row | {"city": "Кокшетау"} if row["transaction_id"] == "G2" else row for row in cities()]
    assert scores(run(rows))["G2"] == 15
    late = [row | {"city": "Кокшетау"} if row["transaction_id"] == "G2" else row for row in cities(minutes=31)]
    assert scores(run(late))["G2"] == 0      # прошло больше получаса: говорить не о чем


# ---------- Необычная сумма ----------

def test_unusual_amount_found():
    result = run(habit("S", 10_000) + [tx("U", "10 12:00", "S", "R", 100_000)])
    assert kinds(result) == ["Необычная сумма"] and scores(result)["U"] == 72


@pytest.mark.parametrize("usual, amount", [(10_100, 100_000), (5_000, 99_400)])
def test_unusual_amount_just_over_the_line(usual, amount):
    assert kinds(run(habit("S", usual) + [tx("U", "10 12:00", "S", "R", amount)])) == []


def test_unusual_amount_to_a_shop_is_only_medium():
    buyers = [tx(f"B{i}", f"{i + 1} 18:00", f"ПОКУПАТЕЛЬ{i}", "МАГАЗИН", 3_000) for i in range(10)]
    result = run(buyers + habit("S", 10_000) + [tx("U", "11 12:00", "S", "МАГАЗИН", 900_000)])
    assert kinds(result) == [] and scores(result)["U"] == 45
    assert [note["kind"] for note in result.safe_notes] == ["Крупная покупка"]


def test_raised_amount_is_never_called_usual():
    """Сумма в 4,5 раза выше обычной баллов не даёт, но назвать её обычной было бы неправдой."""
    result = run(habit("S", 10_000) + [tx("U", "10 12:00", "S", "R", 45_000), tx("V", "11 12:00", "S", "R", 15_000)])
    assert scores(result)["U"] == scores(result)["V"] == 0
    assert reasons(result, "U") == ["Сумма в 4,5 раза выше обычной для этого счёта. Других признаков нет"]
    assert reasons(result, "V") == [NO_SIGNS]


def test_reason_says_what_the_amount_was_compared_with():
    """У счёта два перевода: привычек ещё нет, значит «обычной для этого счёта» писать нельзя."""
    new = run([tx("OLD", "9 12:00", "S", "R", 9_000), tx("U", "10 12:00", "S", "R", 590_000)])
    assert reasons(new, "U") == ["Сумма в 59 раз выше обычной в этом файле, своей истории у счёта мало"]
    assert "в 59 раз выше обычной в этом файле" in new.cases[0]["title"]
    assert reasons(new, "OLD") == [NO_SIGNS_NO_HISTORY]
    known = run(habit("S", 10_000) + [tx("U", "10 12:00", "S", "R", 590_000)])
    assert reasons(known, "U") == ["Сумма в 59 раз выше обычной для этого счёта"]
    assert reasons(known, "H-S-0") == [NO_SIGNS]
    assert scores(new)["U"] == scores(known)["U"] == 72


def test_no_text_promises_a_history_that_is_not_there(main_analysis):
    """То же на всём файле организаторов: операции, счета и названия дел."""
    sent = main_analysis.tx["sender_account"].value_counts()
    for row in main_analysis.tx.itertuples():
        text = " ".join(row.reasons)
        if sent[row.sender_account] < 4:
            assert "для этого счёта" not in text, (row.transaction_id, text)
        else:
            assert "истории у счёта мало" not in text, (row.transaction_id, text)
    for row in main_analysis.accounts.itertuples():
        if 0 < row.n_out < 4:
            assert "для этого счёта" not in " ".join(row.reasons), row.account
    owner = dict(zip(main_analysis.tx["transaction_id"], main_analysis.tx["sender_account"]))
    for case in main_analysis.cases:
        if case["kind"] == "Необычная сумма":
            assert ("для этого счёта" in case["title"]) == (sent[owner[case["tx_ids"][0]]] >= 4)


# ---------- Счёт в нескольких делах ----------

def moved(rows, days, **names):
    """Те же переводы на несколько дней позже, с другими номерами и, если надо, с другими счетами."""
    return [row | {"transaction_id": f"{row['transaction_id']}-{days}",
                   "timestamp": row["timestamp"] + pd.Timedelta(days=days),
                   "sender_account": names.get(row["sender_account"], row["sender_account"] + "x"),
                   "receiver_account": names.get(row["receiver_account"], row["receiver_account"] + "x")}
            for row in rows]


def test_middleman_of_two_chains_gets_more():
    one, two = run(chain()), run(chain() + moved(chain(), 3, A1="A1"))
    assert (account(one, "A1")["score"], account(two, "A1")["score"]) == (90, 95)
    assert account(two, "A2")["score"] == 90     # второй посредник есть только в одном деле
    assert account(two, "A1")["reasons"][-1] == (
        "Есть сразу в 2 делах: D01 посредник, D02 посредник, за это +5 к оценке")
    assert not any("Есть сразу" in text for text in account(one, "A1")["reasons"])


def test_possible_victim_never_becomes_high():
    """Один и тот же человек первым отправил деньги в восьми цепочках: его могли обмануть восемь раз."""
    rows = chain()
    for days in range(2, 16, 2):
        rows = rows + moved(chain(), days, A0="A0")
    result = run(rows)
    victim = account(result, "A0")
    assert kinds(result).count("Цепочка") == 8 and victim["role"] == "источник"
    assert (victim["score"], victim["extra"], victim["level"]) == (54, 0, "средний")
    assert "Может быть жертвой" in victim["reasons"][0]
    assert victim["reasons"][-1].startswith("Есть сразу в 8 делах: D01 источник, ")
    assert victim["reasons"][-1].endswith(" и другие. За дела, где он источник, баллов нет: он мог быть жертвой")


def test_receiving_money_gives_no_points(main_analysis):
    """Получить перевод не вина. Дело в причинах есть, а баллов за него нет."""
    rows = main_analysis.accounts.set_index("account")
    assert rows.loc["ACC0097", ["score", "extra"]].tolist() == [48, 0]
    assert rows.loc["ACC0097", "reasons"][-1].endswith("За дела, где он только получил деньги, баллов нет")
    assert rows[rows["extra"] > 0]["extra"].to_dict() == {"ACC0188": 5, "ACC0090": 5}


def test_every_account_with_several_cases_in_the_real_file(main_analysis):
    for connector in main_analysis.connectors:
        row = account(main_analysis, connector["account"])
        roles = [main_analysis.case(i)["roles"][connector["account"]] for i in connector["case_ids"]]
        active = [i for i, role in zip(connector["case_ids"], roles)
                  if role != "источник" and main_analysis.case(i)["points"][connector["account"]] > 0]
        assert row["extra"] == 5 * max(0, len(active) - 1)
        assert ("он мог быть жертвой" in row["reasons"][-1]) == ("источник" in roles)
        assert ("он только получил деньги" in row["reasons"][-1]) == (len(roles) > len(active) + roles.count("источник"))
        assert all(case_id in row["reasons"][-1] for case_id in connector["case_ids"])
        if set(roles) <= {"источник", "получатель"} and row["role"] == "источник":
            assert row["level"] == "средний"
    others = set(main_analysis.accounts["account"]) - {x["account"] for x in main_analysis.connectors}
    assert not main_analysis.accounts.set_index("account").loc[sorted(others), "extra"].any()


def test_several_cases_never_change_the_level():
    """Прибавка показывает, кого проверить раньше, но обвинить сама не может."""
    from tracelite.scoring import extra_case_points, level
    for score in range(101):
        for n in range(1, 30):
            total = score + extra_case_points(score, n)
            assert score <= total <= 100 and (level(total) == "высокий") == (level(score) == "высокий")


# ---------- Оценка ----------

def test_weak_signs_never_reach_high_risk():
    """Этика кейса: без схемы выше 69 нельзя, даже если сработали все слабые признаки."""
    from tracelite.rules import Weak
    from tracelite.scoring import transaction_score
    every_sign = [Weak(0, kind, "") for kind in config.WEAK_POINTS]
    assert sum(config.WEAK_POINTS.values()) > 69
    assert transaction_score([], every_sign) == 69


def test_city_age_channel_and_night_together_are_not_high():
    """То же на настоящих данных: чужой город, новый счёт, ночь, другой канал, сумма под порог."""
    rows = [
        tx("W1", "10 02:00", "S", "R", 10_000, age=3),
        tx("W2", "10 02:10", "S", "R", 49_500, city="Шымкент", age=3, channel="atm"),
    ] + habit("S", 25_000)
    result = run(rows)
    assert kinds(result) == [] and 40 <= scores(result)["W2"] <= 69


def test_every_scheme_alone_is_high():
    assert min(config.SCHEME_BASE.values()) >= config.HIGH_FROM > config.MAX_SCORE_WITHOUT_SCHEME
