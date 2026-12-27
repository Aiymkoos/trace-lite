"""Бонус «Группы»: счета, которые тесно связаны переводами между собой.

Метод Louvain ищет такие группы, внутри которых переводов много, а между ними мало.
Группа значит «тесно связаны», а не «сообщники»: на оценку она не влияет.
"""
import networkx as nx

from .. import config as c


def find_groups(tx, shops):
    """Список групп (отсортированные списки счетов), самые большие первыми."""
    graph = transfer_graph(tx, shops)
    if not graph:
        return []
    found = nx.community.louvain_communities(graph, seed=c.GROUP_SEED)
    return sorted((sorted(group) for group in found), key=lambda group: (-len(group), group))


def transfer_graph(tx, shops):
    """Магазины убираем: у них платят все подряд, и чужие люди слиплись бы в одну группу."""
    graph = nx.Graph()
    ordered = tx.sort_values(["timestamp", "transaction_id"], kind="stable")
    for a, b, score in zip(ordered["sender_account"], ordered["receiver_account"], ordered["risk_score"]):
        if a in shops or b in shops:
            continue
        weight = 1 + score / c.GROUP_SCORE_DIVIDER if score >= c.HIGH_FROM else 1
        before = graph[a][b]["weight"] if graph.has_edge(a, b) else 0
        graph.add_edge(a, b, weight=weight + before)
    return graph


def describe_groups(analysis):
    """Таблица групп для экрана: размер, самый рискованный счёт, дела внутри группы."""
    accounts = analysis.accounts
    cases_of = {}
    for case in analysis.cases:
        for account in case["accounts"]:
            cases_of.setdefault(account, set()).add(case["id"])
    groups = []
    for group_id, members in accounts.dropna(subset=["group_id"]).groupby("group_id"):
        names = members["account"].tolist()
        groups.append({
            "group_id": int(group_id), "size": len(names), "accounts": names,
            "top_account": names[0], "top_score": int(members["score"].iloc[0]),
            "high_accounts": int((members["level"] == c.LEVEL_HIGH).sum()),
            "case_ids": sorted(set().union(*(cases_of.get(name, set()) for name in names))),
        })
    return groups
