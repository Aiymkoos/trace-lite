"""Бонус «Отчёт»: PDF и CSV по счёту и досье дела. Все функции возвращают байты для кнопки «Скачать»."""
import re

import pandas as pd

from .. import config as c
from ..graph import case_frames, neighbours
from ..words import clock, count, day, money, of_transfers, transfers
from .sheet import DARK, GREY, Sheet

HINT = "Оценка — подсказка. Решение принимает человек."
OPERATIONS_TITLE = "Операции из ответа (посчитано программой)"
LEVEL_COLORS = {c.LEVEL_HIGH: "#c0392b", c.LEVEL_MEDIUM: "#d98e04", c.LEVEL_LOW: "#7f95a3"}


# ---------- Отчёт по счёту ----------

def account_pdf(analysis, account):
    row = find_account(analysis, account)
    tx = account_transactions(analysis, account)
    sheet = Sheet(footer=HINT)
    sheet.text(f"Отчёт по счёту {account}", size=18, bold=True)
    write_score(sheet, row["score"], row["level"], f"роль: {row['role']}")
    if account in analysis.gaps:
        sheet.text(analysis.gaps[account], bold=True)
    if analysis.warning:
        sheet.text(analysis.warning, bold=True)
    sheet.heading("Почему такая оценка")
    sheet.bullets(row["reasons"])
    sheet.heading("Движение денег")
    sheet.text(f"Пришло: {transfers(row['n_in'])}, {money(row['sum_in'])}. "
               f"Ушло: {transfers(row['n_out'])}, {money(row['sum_out'])}.")
    cases = [case for case in analysis.cases if account in case["accounts"]]
    if cases:
        sheet.heading("В каких делах есть счёт")
        sheet.bullets(f"{case['id']}. {case['title']}. Роль: {case['roles'][account]}" for case in cases)
    graph = neighbours(analysis, account, depth=1, max_nodes=c.REPORT_MAX_NODES)
    sheet.heading("С кем связан счёт")
    draw_graph(sheet.picture(3.3 if len(graph["nodes"]) > 3 else 1.6), graph)
    if graph["hidden"]:
        sheet.text(f"Показаны самые рискованные. Скрыто счетов: {graph['hidden']}.", size=8, color=GREY)
    sheet.heading(f"Операции счёта: {len(tx)}, самые рискованные сверху")
    write_transactions(sheet, tx)
    return sheet.to_pdf()


def account_csv(analysis, account):
    """CSV открывается в русском Excel двойным щелчком: «;», запятая в дробях и метка UTF-8."""
    find_account(analysis, account)
    tx = account_transactions(analysis, account)
    table = pd.DataFrame({
        "Операция": tx["transaction_id"], "Время": tx["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S"),
        "Отправитель": tx["sender_account"], "Получатель": tx["receiver_account"], "Сумма": tx["amount"],
        "Канал": tx["channel"], "Город": tx["city"], "Оценка": tx["risk_score"], "Уровень": tx["risk_level"],
        "Причины": tx["reasons"].map("; ".join), "Дела": tx["case_ids"].map(", ".join),
    })
    for name in table.columns.drop(["Сумма", "Оценка"]):
        table[name] = table[name].astype(str).map(not_a_formula)
    return table.to_csv(index=False, sep=";", decimal=",", lineterminator="\r\n").encode("utf-8-sig")


def not_a_formula(text):
    """Excel выполняет ячейки, которые начинаются с этих знаков. Апостроф превращает их в текст."""
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t")) else text


def find_account(analysis, account):
    found = analysis.accounts[analysis.accounts["account"] == account]
    if found.empty:
        raise ValueError(f"Счёта {account} нет в файле.")
    return found.iloc[0]


def account_transactions(analysis, account):
    tx = analysis.tx
    mine = tx[(tx["sender_account"] == account) | (tx["receiver_account"] == account)]
    return mine.sort_values(["risk_score", "timestamp"], ascending=[False, True], kind="stable")


# ---------- Досье дела ----------

def case_pdf(analysis, case_id, wallets=(), explanation=None):
    """wallets: список из link_wallets. explanation: ответ ИИ-следователя (Answer). Оба можно не давать."""
    case = analysis.case(case_id)
    if case is None:
        raise ValueError(f"Дела {case_id} нет в этом файле.")
    if explanation is not None and explanation.account not in case["accounts"]:
        raise ValueError(f"Справка о счёте {explanation.account}, а его нет в деле {case_id}.")
    tx = analysis.tx[analysis.tx["transaction_id"].isin(case["tx_ids"])].sort_values(["timestamp", "transaction_id"])
    sheet = Sheet(footer=HINT)
    sheet.text(f"Досье дела {case['id']}", size=18, bold=True)
    sheet.text(case["title"], size=12)
    write_score(sheet, case["score"], c.LEVEL_HIGH, period(case))
    sheet.heading("Схема")
    draw_graph(sheet.picture(picture_height(case)), case_frames(analysis, case_id))
    sheet.heading("Почему это подозрительно")
    sheet.bullets(main_reasons(tx))
    sheet.heading("Кто есть кто")
    write_roles(sheet, analysis, case)
    unsure = [account for account in case["accounts"] if account in analysis.gaps]
    if unsure:
        sheet.text(f"Оценка может быть неточной, часть строк файла пропущена: {', '.join(unsure)}.", bold=True)
    if analysis.warning:
        sheet.text(analysis.warning, bold=True)
    sheet.heading("Что происходило по шагам")
    write_transactions(sheet, tx)
    links = [link for link in wallets if link["case_id"] == case_id]
    if links:
        sheet.heading("След в крипту")
        sheet.bullets(link["text"] for link in links)
    if explanation is not None:
        sheet.heading(f"Справка о счёте {explanation.account}")
        sheet.text(explanation.label, size=8, color=GREY)
        sheet.text(explanation.text)
        if explanation.operations:
            sheet.y -= 0.08
            sheet.text(OPERATIONS_TITLE, size=8, color=GREY)
            sheet.bullets(explanation.operations)
    return sheet.to_pdf()


# У каждого звена цепочки свои минуты и проценты. Они стоят в таблице операций, а здесь звенья считаем вместе.
CHAIN_DETAILS = re.compile(r"(?<=переводов): (?:за \d|деньги дошли).*")


def main_reasons(tx):
    """Самые частые причины операций дела: общая для всех схема окажется первой."""
    owners = {}
    for tx_id, texts in zip(tx["transaction_id"], tx["reasons"]):
        for text in texts:
            owners.setdefault(CHAIN_DETAILS.sub("", text), []).append(tx_id)
    top = sorted(owners, key=lambda text: -len(owners[text]))[:c.MAX_REASONS]
    return [whose_reason(owners[text], len(tx)) + text for text in top]


def whose_reason(tx_ids, total):
    """Причину части операций подписываем, чтобы её не приняли за свойство всего дела."""
    if len(tx_ids) == total:
        return ""
    return f"Перевод {tx_ids[0]}. " if len(tx_ids) == 1 else f"{len(tx_ids)} из {of_transfers(total)}: "


def write_roles(sheet, analysis, case):
    scores = dict(zip(analysis.accounts["account"], zip(analysis.accounts["score"], analysis.accounts["extra"])))
    rows = [[a, case["roles"][a], scores[a][0], case["reasons"][a] + score_origin(analysis, case, a, *scores[a])]
            for a in case["accounts"]]
    sheet.table(["Счёт", "Роль", "Оценка", "Что делал в этом деле"], rows, [1.2, 1.2, 0.65, 3.82])


def score_origin(analysis, case, account, score, extra):
    """Оценка у счёта одна на весь файл. Если она пришла не из этого дела или выросла из-за других дел, так и пишем."""
    own = score - extra
    others = [other["id"] for other in analysis.cases if other["points"].get(account) == own]
    if own in (0, case["points"][account]):
        text = ""
    else:
        text = f". Оценка из дела {others[0]}" if others else ". Оценка за другие переводы счёта"
    return text + (f". +{extra} за участие в нескольких делах" if extra else "")


def period(case):
    start, end = case["started_at"], case["finished_at"]
    if start == end:
        return f"{day(start)}, {clock(start)}"
    finish = clock(end) if start.date() == end.date() else f"{day(end)}, {clock(end)}"
    return f"{day(start)}, {clock(start)} – {finish}"


def picture_height(case):
    """Чем больше счетов в деле, тем выше рисунок, иначе подписи наедут друг на друга."""
    return min(5.0, max(2.4, 0.3 * len(case["accounts"])))


# ---------- Общие части ----------

def write_score(sheet, score, level, extra):
    sheet.y -= 0.05
    sheet.text(f"Оценка {score} из {c.MAX_SCORE}: {level} риск", size=13, bold=True, color=LEVEL_COLORS[level])
    sheet.text(extra, color=GREY)
    sheet.text(HINT, color=GREY)


def write_transactions(sheet, tx):
    shown = tx.head(c.REPORT_MAX_ROWS)
    rows = [[f"{t.transaction_id}\n{t.timestamp:%d.%m.%Y %H:%M}", f"{t.sender_account}\n→ {t.receiver_account}",
             money(t.amount), t.risk_score, t.reasons[0]] for t in shown.itertuples()]
    sheet.table(["Операция и время", "От кого → кому", "Сумма", "Оценка", "Главная причина"], rows,
                [1.35, 1.3, 1.05, 0.65, 2.52], right=(2, 3))
    if len(tx) > len(shown):
        rest = count(len(tx) - len(shown), "операция", "операции", "операций")
        sheet.text(f"Ещё {rest} есть в CSV-файле счёта.", size=8, color=GREY)


def draw_graph(axes, graph):
    places = {node["id"]: (node["x"], node["y"]) for node in graph["nodes"]}
    for edge in graph["edges"]:
        risky = edge["max_score"] >= c.HIGH_FROM
        axes.annotate("", places[edge["target"]], places[edge["source"]], arrowprops={
            "arrowstyle": "-|>", "color": LEVEL_COLORS[c.LEVEL_HIGH] if risky else "#b4bec6",
            "linewidth": 1.4 if risky else 0.8, "shrinkA": 7, "shrinkB": 7})
    xs, ys = [p[0] for p in places.values()], [p[1] for p in places.values()]
    axes.scatter(xs, ys, s=110, zorder=3, color=[node_color(node) for node in graph["nodes"]])
    for node in graph["nodes"]:
        write_label(axes, node)
    axes.set_xlim(min(xs) - 0.7, max(xs) + 0.7)
    axes.set_ylim(min(ys) - 0.4, max(ys) + 0.5)


def node_color(node):
    """Источник может быть жертвой, поэтому красным его не красим, даже если он рискованный в другом деле."""
    if node["role"] == c.SOURCE and node["level"] == c.LEVEL_HIGH:
        return LEVEL_COLORS[c.LEVEL_MEDIUM]
    return LEVEL_COLORS[node["level"]]


def short_name(account):
    """Номер из 20 знаков, как у IBAN, на рисунке не помещается. Полностью он есть в таблице."""
    return account if len(account) <= 14 else f"{account[:4]}…{account[-4:]}"


def write_label(axes, node):
    """Подпись рядом с кружком. С какой стороны, решает graph.py, чтобы она не закрыла стрелки."""
    vertical, horizontal = node["label_at"].split()  # как в Plotly: «middle left», «bottom center»
    name = short_name(node["id"])
    text = f"{name}\n{node['role']}" if horizontal == "center" else f"{name} · {node['role']}"
    axes.annotate(
        text, (node["x"], node["y"]), textcoords="offset points",
        xytext=({"left": -9, "center": 0, "right": 9 if vertical == "middle" else 3}[horizontal],
                {"top": 8, "middle": 0, "bottom": -8}[vertical]),
        ha={"left": "right", "center": "center", "right": "left"}[horizontal],
        va={"top": "bottom", "middle": "center", "bottom": "top"}[vertical],
        size=7, color=DARK, parse_math=False, zorder=4,
        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 0.4})
