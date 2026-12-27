"""Данные для рисования: соседи счёта и шаги Play. Сам рисунок делает экран."""
import math
from collections import defaultdict

from . import config as c


# ---------- Соседи счёта ----------

def neighbours(analysis, account, depth=1, max_nodes=c.GRAPH_MAX_NODES):
    """Счета на расстоянии 1 или 2 переводов от выбранного.

    Возвращает {"nodes": [...], "edges": [...], "hidden": сколько счетов не поместилось}.
    """
    scores = dict(zip(analysis.accounts["account"], analysis.accounts["score"]))
    if account not in scores:
        return {"nodes": [], "edges": [], "hidden": 0}
    links = all_links(analysis.tx)
    parents = find_parents(links, account, depth, set(analysis.shops), scores)
    shown = keep_riskiest(account, parents, scores, max_nodes)
    places = ring_places(account, parents, shown, find_sides(analysis.tx, account))
    return {
        "nodes": make_nodes(analysis, places, label_near_ring),
        "edges": make_edges(analysis.tx, shown),
        "hidden": len(parents) + 1 - len(shown),
    }


def all_links(tx):
    links = defaultdict(set)
    for a, b in zip(tx["sender_account"], tx["receiver_account"]):
        links[a].add(b)
        links[b].add(a)
    return links


def find_parents(links, account, depth, shops, scores):
    """Сосед -> счёт, через который мы до него дошли. Через магазины дальше не идём."""
    parents, ring = {}, [account]
    for _ in range(max(1, min(depth, 2))):
        next_ring = []
        for a in sorted(ring, key=lambda x: (-scores[x], x)):
            if a in shops and a != account:
                continue  # у магазина сотня покупателей, они между собой не связаны
            for b in sorted(links[a]):
                if b != account and b not in parents:
                    parents[b] = a
                    next_ring.append(b)
        ring = next_ring
    return parents


def keep_riskiest(account, parents, scores, max_nodes):
    """Оставляем самые рискованные счета вместе с тем, кто связывает их с выбранным."""
    shown = {account}
    for a in sorted(parents, key=lambda x: (-scores[x], x)):
        needed = {a, parents[a]} - shown
        if len(shown) + len(needed) <= max_nodes:
            shown |= needed
    return shown


def find_sides(tx, account):
    """Кто только переводил счёту, тот слева, кому только переводил счёт, тот справа. Остальные сверху и снизу."""
    senders = set(tx.loc[tx["receiver_account"] == account, "sender_account"])
    receivers = set(tx.loc[tx["sender_account"] == account, "receiver_account"])
    both = sorted(senders & receivers)
    sides = dict.fromkeys(senders, "left") | dict.fromkeys(receivers, "right")
    return sides | {a: "bottom" if i % 2 else "top" for i, a in enumerate(both)}


def ring_places(account, parents, shown, sides):
    """Выбранный счёт в центре, соседи вокруг, соседи соседей на втором круге с той же стороны.

    Случайности нет, поэтому картинка одинакова при каждом запуске.
    """
    first = sorted(a for a in shown if parents.get(a) == account)
    second = sorted((a for a in shown if parents.get(a, account) != account),
                    key=lambda a: (first.index(parents[a]), a))
    places = {account: (0.0, 0.0)}
    places.update(on_circle(first, sides, 1.0))
    places.update(on_circle(second, {a: sides[parents[a]] for a in second}, 2.0))
    return places


def on_circle(accounts, sides, radius):
    """Делит круг на четыре дуги. Чем больше счетов сверху и снизу, тем уже дуги слева и справа."""
    groups = {side: [a for a in accounts if sides[a] == side] for side in ("left", "right", "top", "bottom")}
    flanks = max(len(groups["left"]), len(groups["right"]))
    poles = max(len(groups["top"]), len(groups["bottom"]))
    width = 180 * flanks / max(flanks + poles, 1)  # сколько градусов занимает дуга слева и такая же справа
    arcs = {"left": (180 - width / 2, width), "right": (width / 2, -width),
            "top": (180 - width / 2, width - 180), "bottom": (180 + width / 2, 180 - width)}
    places = {}
    for side, group in groups.items():
        start, size = arcs[side]
        for i, account in enumerate(group):
            angle = math.radians(start + size * (i + 0.5) / len(group))
            crowded = math.radians(abs(size)) * radius / len(group) < 0.2
            far = radius + 0.4 * (i % 2) if crowded else radius  # тесно: ставим в шахматном порядке
            places[account] = (round(far * math.cos(angle), 4), round(far * math.sin(angle), 4))
    return places


def label_near_ring(place, places):
    """Подпись снаружи круга: внутри идут стрелки. Слова такие же, как в textposition у Plotly."""
    x, y = place
    if place == (0.0, 0.0):
        return "bottom right"  # слева в выбранный счёт приходят стрелки
    has_outer_circle = max(math.hypot(*other) for other in places.values()) >= 2
    if abs(x) <= 0.3 or (has_outer_circle and math.hypot(x, y) < 2):
        return "top center" if y >= 0 else "bottom center"
    return "middle left" if x < 0 else "middle right"


def make_nodes(analysis, places, label_place, roles=None):
    """roles: роли в деле. Без них берём общую роль счёта."""
    found = analysis.accounts[analysis.accounts["account"].isin(places)]
    rows = {row.account: row for row in found.itertuples()}
    return [{
        "id": a, "score": int(rows[a].score), "level": rows[a].level,
        "role": roles[a] if roles else rows[a].role, "is_shop": a in analysis.shops,
        "x": x, "y": y, "label_at": label_place((x, y), places),
    } for a, (x, y) in places.items()]


def make_edges(tx, accounts):
    """Все переводы от одного счёта к другому складываются в одну стрелку."""
    inside = tx[tx["sender_account"].isin(accounts) & tx["receiver_account"].isin(accounts)]
    groups = defaultdict(list)
    for t in inside.itertuples():
        groups[t.sender_account, t.receiver_account].append(t)
    return [{
        "source": source, "target": target,
        "amount": sum(t.amount for t in group), "count": len(group),
        "max_score": int(max(t.risk_score for t in group)),
        "tx_ids": [t.transaction_id for t in group],
    } for (source, target), group in sorted(groups.items())]


# ---------- Play ----------

def case_frames(analysis, case_id):
    """Всё для Play: {"nodes": [...], "edges": [...], "frames": [...]}.

    nodes и edges рисуем серым один раз, а frames говорят, что закрасить на каждом шаге.
    """
    case = analysis.case(case_id)
    if case is None:
        return {"nodes": [], "edges": [], "frames": []}
    places = circle_places(case) if case["kind"] == c.CIRCLE else layer_places(case)
    case_tx = analysis.tx[analysis.tx["transaction_id"].isin(case["tx_ids"])]
    frames, nodes, edges, moved = [], [], [], 0
    for number, step in enumerate(case["steps"], start=1):
        edge = (step["sender"], step["receiver"])
        nodes += [a for a in edge if a not in nodes]
        edges += [edge] if edge not in edges else []
        moved += step["amount"]
        frames.append({
            "step": number, "time": step["time"], "tx_id": step["tx_id"], "edge": edge,
            "active_nodes": list(nodes), "active_edges": list(edges),
            "moved": moved, "text": step["text"],
        })
    return {
        "nodes": make_nodes(analysis, {a: places[a] for a in case["accounts"]}, label_in_case, case["roles"]),
        "edges": make_edges(case_tx, case["accounts"]),
        "frames": frames,
    }


def label_in_case(place, places):
    """Подпись там, где нет стрелок: у крайних счетов сбоку, у нижних снизу, у остальных сверху."""
    xs, ys = zip(*places.values())
    x, y = place
    middle = (min(ys) + max(ys)) / 2
    if x in (min(xs), max(xs)) and (y == middle or xs.count(x) > 3):
        return "middle left" if x == min(xs) else "middle right"
    if xs.count(x) > 3:
        return "middle right"
    if y == middle and xs.count(min(xs)) > 3:
        return "top right"  # слева сюда веером приходят стрелки
    return "bottom center" if y < middle else "top center"


def circle_places(case):
    """Круг рисуем кругом: первый отправитель сверху, дальше по часовой стрелке."""
    total = len(case["accounts"])
    places = {}
    for i, account in enumerate(case["accounts"]):
        angle = math.pi / 2 - 2 * math.pi * i / total
        places[account] = (round(math.cos(angle), 4), round(math.sin(angle), 4))
    return places


def layer_places(case):
    """Деньги идут слева направо: у каждого следующего счёта номер столбца на 1 больше."""
    layer = {}
    for step in case["steps"]:
        layer.setdefault(step["sender"], 0)
        layer.setdefault(step["receiver"], layer[step["sender"]] + 1)
    columns = defaultdict(list)
    for account in case["accounts"]:
        columns[layer[account]].append(account)
    single_line = all(len(column) == 1 for column in columns.values())
    places = {}
    for x, column in columns.items():
        for i, account in enumerate(column):
            y = (len(column) - 1) / 2 - i
            if single_line and len(columns) > 2:
                y = 0.4 * (x % 2)  # лёгкий зигзаг, чтобы подписи не слиплись в одну строку
            places[account] = (float(x), float(y))
    return places
