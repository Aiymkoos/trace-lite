"""Адаптер только для представления. Все оценки, причины и связи готовит tracelite.api."""
from __future__ import annotations

from dataclasses import dataclass, field as dataclass_field
from pathlib import Path
import csv
import io
import json

import pandas as pd
from tracelite import api
from tracelite.config import GRAPH_MAX_NODES, HIGH_FROM
from tracelite.words import minutes_between
from ui import config

DATA = Path(__file__).resolve().parents[1] / "data"
DEMO = DATA / "transactions.csv"
QUALITY = DATA / "quality_demo.csv"
CRYPTO = DATA / "crypto_demo.csv"


def money(value):
    return f"{value:,.2f}".replace(",", " ").replace(".", ",").removesuffix(",00") + " ₸"


def stamp(value):
    return value.strftime("%d.%m.%Y · %H:%M:%S")


def duration(start, end):
    secs = int((end - start).total_seconds())
    if not secs:
        return "Одна операция"
    total = minutes_between(start, end)   # как в причинах: по часам, которые видны на экране
    if not total:
        return f"{secs} с"
    days, hours, mins = total // 1440, total // 60 % 24, total % 60
    # Две самые крупные части: «1 д 6 ч», «1 ч 20 мин», «47 мин». Минуты в деле на сутки уже не важны.
    parts = [(days, "д"), (hours, "ч")] if days else [(hours, "ч"), (mins, "мин")]
    return " ".join(f"{number} {unit}" for number, unit in parts if number)


def csv_text(table):
    """Не позволяем тексту из загруженного файла стать формулой в Excel."""
    output = io.StringIO()
    writer = csv.writer(output)
    for row in [table.columns, *table.itertuples(index=False, name=None)]:
        writer.writerow(["'" + s if isinstance(s, str) and s.lstrip().startswith(("=", "+", "-", "@")) else s
                         for s in row])
    return output.getvalue()


def operation(t):
    return dict(id=t.transaction_id, time=stamp(t.timestamp), sender=t.sender_account,
                receiver=t.receiver_account, amount=money(t.amount), value=t.amount,
                score=t.risk_score, level=t.risk_level, reasons=t.reasons,
                cases=t.case_ids, channel=t.channel, city=t.city, hour=t.timestamp.hour)


def scene(result, case, by_id, links=()):
    play = api.case_frames(result, case["id"])
    if links:
        play = api.add_wallets(play, links)
    rows = []
    for f in play["frames"]:
        t = by_id[f["tx_id"]]
        rows.append(dict(id=t["id"], sender=f["edge"][0], receiver=f["edge"][1],
                         time=t["time"], clock=f["time"].strftime("%H:%M"), value=t["value"],
                         amount=t["amount"], text=f["text"], wallet=False,
                         order=f["time"].isoformat()))
    for link in links:
        rows.append(dict(id=link["crypto_tx_id"], sender=link["account"], receiver=link["wallet"],
                         time=stamp(link["time"]), clock=link["time"].strftime("%H:%M"),
                         value=link["crypto_amount"], amount=money(link["crypto_amount"]),
                         text=link["text"], wallet=True, order=link["time"].isoformat()))
    rows.sort(key=lambda r: r["order"])
    focus = next((t["account"] for t in result.connectors if case["id"] in t["case_ids"]),
                 case["accounts"][0])
    level = max((by_id[t] for t in case["tx_ids"]), key=lambda t: t["score"])["level"]
    return dict(id=case["id"], title=case["kind"], name=case["title"], focus=focus,
                roles={**case["roles"], **{l["wallet"]: "кошелёк" for l in links}},
                reasons=case["reasons"], points=case["points"], nodes=play["nodes"],
                accounts=len(case["accounts"]), risk=f'{case["score"]} · {level}',
                score=case["score"], total=money(case["total"]), start=case["started_at"].isoformat(),
                wallets=len(links), rows=rows, values=[row["value"] for row in rows],
                date=case["started_at"].strftime("%d.%m.%Y"),
                duration=duration(case["started_at"], case["finished_at"]))


def quality_data(report):
    def records(df):
        return [dict(id=r.transaction_id, explanation=" · ".join([
            stamp(r.timestamp), f"{r.sender_account} → {r.receiver_account}",
            money(r.amount), f"оценка {r.risk_score}", *r.reasons])) for r in df.itertuples()]
    fresh = report.fresh and dict(found=report.fresh.found, total=report.fresh.marked, rows=report.fresh.rows,
                                  false_alarms=len(report.fresh.false_alarms),
                                  recall=report.fresh.recall, precision=report.fresh.precision)
    return dict(rows=report.rows, repeated=report.repeated, fresh=fresh, found=report.found, total=report.marked, false_alarms=len(report.false_alarms),
                recall=report.recall, precision=report.precision, missed=records(report.missed),
                false_alarm_items=records(report.false_alarms),
                limitations=["Качество рассчитано по отдельной разметке. Для выписки организаторов эталон неизвестен.",
                             "Серии с большими интервалами и небольшими суммами могут остаться незамеченными.",
                             "На короткой истории системе сложнее распознать регулярные покупки."])


@dataclass
class Dataset:
    result: api.Analysis
    summary: dict
    original: pd.DataFrame
    name: str
    skipped: list = dataclass_field(default_factory=list)   # строки файла, которые не удалось прочитать

    def snapshot(self, links=(), quality=None):
        result = self.result
        txs = [operation(t) for t in result.tx.sort_values("timestamp", kind="stable").itertuples()]
        lookup = {t["id"]: t for t in txs}
        cases = [scene(result, c, lookup) for c in result.cases]
        if config.CRYPTO:
            for case in result.cases:
                wallet = [l for l in links if l["case_id"] == case["id"]]
                if wallet:
                    cases.append(scene(result, case, lookup, wallet))
        accounts = {a.account: dict(role=a.role, score=a.score, level=a.level, reasons=a.reasons,
                    group=int(a.group_id) if config.GROUPS and pd.notna(a.group_id) else None,
                    incoming=money(a.sum_in), outgoing=money(a.sum_out), nIn=a.n_in, nOut=a.n_out,
                    gap=result.gaps.get(a.account, ""))
                    for a in result.accounts.itertuples()}
        normal = [dict(id=t["tx_ids"][0], ids=t["tx_ids"], title=t["title"], explanation=t["text"])
                  for t in result.safe_notes if t["tx_ids"]] if config.NORMAL else []
        linkers = {x["account"]: x["case_ids"] for x in result.connectors} if config.LINKERS else {}
        return dict(name=self.name, cases=cases, operations=txs, accounts=accounts,
                    total=money(self.summary["total"]), normal=normal, linkers=linkers,
                    shops=sorted(result.shops), graphLimit=GRAPH_MAX_NODES,
                    flags=config.flags(), review=config.REVIEW, csv=csv_text(self.original),
                    quality=quality_data(quality) if config.QUALITY and quality is not None else None)


def what_if(dataset, tx_id, amount, time):
    """Проба: у одного перевода другая сумма и время. Считает та же analyse, но на копии таблицы."""
    copy = dataset.original.copy()
    row = copy["transaction_id"] == tx_id
    copy.loc[row, "amount"] = amount
    copy.loc[row, "timestamp"] = pd.Timestamp(time)
    return verdict(api.analyse(copy), tx_id)


def verdict(result, tx_id):
    """Что программа говорит про один перевод: оценка, причины и дела, куда он попал."""
    t = result.tx[result.tx["transaction_id"] == tx_id].iloc[0]
    return dict(score=int(t["risk_score"]), level=t["risk_level"], reasons=list(t["reasons"]),
                schemes=[c["kind"] for c in result.cases if tx_id in c["tx_ids"]],
                high=int((result.tx["risk_score"] >= HIGH_FROM).sum()))


FIELD_CASES = 40    # больше фигур на первом экране не разглядеть


def field(snapshot):
    """Дела для первого экрана: где стоят счета и какой точкой нарисован каждый перевод."""
    number, cases = {}, []
    for case in [c for c in snapshot["cases"] if not c["wallets"]][:FIELD_CASES]:
        places = {n["id"]: i for i, n in enumerate(case["nodes"])}
        edges = [[places[r["sender"]], places[r["receiver"]], number.setdefault(r["id"], len(number))]
                 for r in case["rows"]]
        cases.append(dict(id=case["id"], title=case["title"], score=case["score"], total=case["total"],
                          level=case["risk"].split(" · ")[1], edges=edges,
                          nodes=[[n["x"], n["y"]] for n in case["nodes"]]))
    return dict(count=len(snapshot["operations"]), cases=cases,
                all=sum(not c["wallets"] for c in snapshot["cases"]))


def load(source, name="transactions.csv"):
    data = api.load_csv(source)
    if not data.ok:
        raise ValueError("\n".join(data.errors))
    return Dataset(api.analyse(data.df, data.gaps, data.warning), data.summary, data.df, name, data.skipped)


def wallets(dataset, source):
    loaded = api.load_crypto(source)
    if not loaded.ok:
        raise ValueError("\n".join(loaded.errors))
    return api.link_wallets(dataset.result, loaded.df), loaded.skipped


def quality(source):
    report = api.check_quality(source, known=DEMO)
    if not report.ok:
        raise ValueError("\n".join(report.errors))
    return report


def safe_json(data):
    def native(v):
        if hasattr(v, "item"):
            return v.item()
        raise TypeError(type(v).__name__)
    return (json.dumps(data, default=native, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
