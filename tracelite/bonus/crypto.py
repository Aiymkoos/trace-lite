"""Бонус «Крипто»: куда деньги могли уйти после схемы.

Второй файл содержит учебные операции с кошельками. Если вскоре после схемы на кошелёк ушла почти
вся сумма последнего получателя, это «вероятная связь». Доказательством она не является:
время и сумма могли совпасть случайно. К настоящим криптосетям программа не подключается.
"""
from collections import defaultdict
from datetime import timedelta

import pandas as pd

from .. import config as c
from ..loader import LoadResult, amount_problems, check_rows, parse_field, parse_number, parse_time, read_table
from ..words import minutes, money


# ---------- Загрузка ----------

def load_crypto(file):
    """Проверяет файл так же строго, как основной: понятные фразы вместо падения."""
    header, rows, errors = read_table(file, c.CRYPTO_COLUMNS)
    if not errors:
        errors = check_rows(rows, "crypto_tx_id", parse_crypto)
    if errors:
        return LoadResult(False, errors)
    df = pd.DataFrame([values for _, values in rows], columns=header)
    return LoadResult(True, [], df, {
        "transactions": len(df), "wallets": df["wallet"].nunique(), "total": df["amount_kzt"].sum().item(),
        "start": df["timestamp"].min(), "end": df["timestamp"].max()})


def parse_crypto(values, comma_decimals):
    problems = []
    parse_field(values, "timestamp", parse_time, "не понятна дата", problems)
    parse_field(values, "amount_kzt", lambda text: parse_number(text, comma_decimals), "сумма не число", problems)
    if values["amount_kzt"] is not None:
        problems += amount_problems(values["amount_kzt"])
    if not values["wallet"]:
        problems.append("пустой кошелёк")
    return problems


# ---------- Поиск связей ----------

def link_wallets(analysis, crypto):
    """Список вероятных связей «последний получатель -> кошелёк», по порядку дел."""
    crypto = crypto.sort_values(["timestamp", "crypto_tx_id"], kind="stable")
    links = [make_link(end, t) for end in final_receivers(analysis)
             for t in matching_transactions(end, crypto).itertuples()]
    mark_ambiguous(links)
    for link in links:
        link["text"] = link_text(link)
    return links


def final_receivers(analysis):
    """Счета, на которых деньги остановились: в деле они получали, но сами дальше не отправляли."""
    ends = []
    for case in analysis.cases:
        if case["kind"] not in (c.CHAIN, c.COLLECTOR):
            continue  # в остальных схемах нет «последнего получателя»
        senders = {step["sender"] for step in case["steps"]}
        received = defaultdict(list)
        for step in case["steps"]:
            if step["receiver"] not in senders:
                received[step["receiver"]].append(step)
        ends += [{"case_id": case["id"], "account": account, "amount": sum(s["amount"] for s in steps),
                  "time": max(s["time"] for s in steps)} for account, steps in received.items()]
    return ends


def matching_transactions(end, crypto):
    """Переводы на кошельки за три часа после схемы, похожие по сумме."""
    if end["amount"] < c.CRYPTO_MIN_AMOUNT:
        return crypto.head(0)
    deadline = end["time"] + timedelta(hours=c.CRYPTO_HOURS)
    in_time = (crypto["timestamp"] > end["time"]) & (crypto["timestamp"] <= deadline)
    share = crypto["amount_kzt"] / end["amount"]
    return crypto[in_time & share.between(c.CRYPTO_MIN_SHARE, c.CRYPTO_MAX_SHARE)]


def make_link(end, t):
    return {
        "case_id": end["case_id"], "account": end["account"], "amount": end["amount"],
        "wallet": t.wallet, "crypto_tx_id": t.crypto_tx_id, "crypto_amount": t.amount_kzt, "time": t.timestamp,
        "minutes": round((t.timestamp - end["time"]).total_seconds() / 60),
        "share": round(t.amount_kzt / end["amount"], 3), "ambiguous": False,
    }


def mark_ambiguous(links):
    """Спорно, если счёту подошли два кошелька или один перевод подошёл двум счетам."""
    wallets, owners = defaultdict(set), defaultdict(set)
    for link in links:
        wallets[link["case_id"], link["account"]].add(link["wallet"])
        owners[link["crypto_tx_id"]].add(link["account"])
    for link in links:
        link["ambiguous"] = (len(wallets[link["case_id"], link["account"]]) > 1
                             or len(owners[link["crypto_tx_id"]]) > 1)


def link_text(link):
    text = (f"Вероятная связь: через {minutes(link['minutes'])} после того, как на {link['account']} пришло "
            f"{money(link['amount'])}, на кошелёк {link['wallet']} ушло {money(link['crypto_amount'])} "
            f"({round(link['share'] * 100)}% суммы)")
    return text + (". Подходит не один вариант, проверьте вручную." if link["ambiguous"] else ".")


# ---------- Кошельки на графе ----------

def add_wallets(play, links):
    """Добавляет кошельки в граф из case_frames. Исходный граф не меняет."""
    places = {node["id"]: (node["x"], node["y"]) for node in play["nodes"]}
    links = [link for link in links if link["account"] in places]
    nodes, edges = [dict(node) for node in play["nodes"]], list(play["edges"])
    for node in nodes:  # справа от счёта теперь пойдёт стрелка к кошельку, подпись убираем с её пути
        if node["label_at"] == "middle right" and node["id"] in {link["account"] for link in links}:
            node["label_at"] = "bottom center"
    right = max((node["x"] for node in nodes), default=0) + 1
    wallets = list(dict.fromkeys(link["wallet"] for link in links))
    for number, wallet in enumerate(wallets):
        y = places[next(link["account"] for link in links if link["wallet"] == wallet)][1]
        nodes.append({
            "id": wallet, "score": None, "level": None, "role": c.WALLET_ROLE, "is_shop": False,
            "x": right, "y": y + (len(wallets) - 1) / 2 - number, "label_at": "middle right"})
    for account, wallet in dict.fromkeys((link["account"], link["wallet"]) for link in links):
        found = [link for link in links if (link["account"], link["wallet"]) == (account, wallet)]
        edges.append({
            "source": account, "target": wallet, "amount": sum(link["crypto_amount"] for link in found),
            "count": len(found), "max_score": None, "tx_ids": [link["crypto_tx_id"] for link in found]})
    return {**play, "nodes": nodes, "edges": edges}
