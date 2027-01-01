"""Единственная точка входа для экрана (app.py). Всё нужное импортируйте отсюда."""
from collections import defaultdict
from dataclasses import dataclass, field, replace

import pandas as pd

from . import cases as case_tools
from . import graph, rules, scoring
from .bonus import groups as group_tools
from .bonus import quality as quality_tools
from .bonus.assistant import Answer, answer_topic, ask, explain, warm_up
from .bonus.crypto import add_wallets, link_wallets, load_crypto
from .bonus.quality import Quality
from .bonus.questions import READY_QUESTIONS
from .bonus.report import account_csv, account_pdf, case_pdf
from .bonus.topics import TOPIC_NAMES
from .loader import LoadResult, load_csv

__all__ = [
    "LoadResult", "Analysis", "load_csv", "analyse", "neighbours", "case_frames",
    "Quality", "check_quality", "account_groups",
    "account_pdf", "account_csv", "case_pdf", "Answer", "explain", "ask",
    "answer_topic", "READY_QUESTIONS", "TOPIC_NAMES", "warm_up",
    "load_crypto", "link_wallets", "add_wallets",
]


@dataclass
class Analysis:
    tx: pd.DataFrame        # операции в том же порядке, что в файле, с оценками и причинами
    accounts: pd.DataFrame  # счета, самые рискованные сверху
    cases: list             # дела (словари), самые рискованные сверху
    connectors: list        # «Связной»: счета, которые есть в двух и более делах
    safe_notes: list        # «Почему это не мошенничество»
    shops: list             # счета, похожие на магазин
    gaps: dict = field(default_factory=dict)  # счёт -> почему его оценка может быть неточной
    warning: str = ""       # предупреждение обо всём файле: в пропущенной строке не указан счёт

    def case(self, case_id):
        """Дело по номеру или None, если такого номера нет."""
        return next((case for case in self.cases if case["id"] == case_id), None)


def analyse(df, gaps=None, warning=""):
    """Полный расчёт. Входную таблицу не меняет, между вызовами ничего не запоминает.

    gaps и warning: то же из LoadResult, что стало неточным без пропущенных строк. На оценки не влияют,
    только показываются рядом с ними.
    """
    book = rules.Book(df)
    schemes, weak = rules.find_all(book)
    scores, reasons = scoring.score_transactions(book, schemes, weak)
    cases = case_tools.build_cases(book, schemes, scores)
    accounts = pd.DataFrame(
        scoring.score_accounts(book, schemes, cases, scores, reasons),
        columns=["account", "score", "extra", "level", "role", "reasons", "n_in", "n_out", "sum_in", "sum_out"])
    account_scores = dict(zip(accounts["account"], accounts["score"]))
    tx = add_results(df, book, scores, reasons, cases)
    accounts["group_id"] = group_numbers(tx, book.shops, accounts["account"])
    return Analysis(
        tx=tx,
        accounts=accounts,
        cases=cases,
        connectors=case_tools.find_connectors(cases, account_scores),
        safe_notes=case_tools.find_safe_notes(book, weak, scores),
        shops=sorted(book.shops),
        gaps=gaps or {},
        warning=warning,
    )


def add_results(df, book, scores, reasons, cases):
    """Приклеивает оценки к исходной таблице по номеру операции, порядок строк сохраняется."""
    row_of = {t.id: t.row for t in book.txs}
    cases_of = defaultdict(list)
    for case in cases:
        for tx_id in case["tx_ids"]:
            cases_of[tx_id].append(case["id"])
    tx = df.copy()
    tx["timestamp"] = pd.to_datetime(tx["timestamp"])
    order = [row_of[tx_id] for tx_id in tx["transaction_id"]]
    tx["risk_score"] = [scores[row] for row in order]
    tx["risk_level"] = [scoring.level(scores[row]) for row in order]
    tx["reasons"] = [reasons[row] for row in order]
    tx["case_ids"] = [cases_of.get(tx_id, []) for tx_id in tx["transaction_id"]]
    return tx


def group_numbers(tx, shops, accounts):
    """Номер группы для каждого счёта, 1 у самой большой. Без группы остаются магазины
    и те, кто платил только в магазинах."""
    group_of = {account: number
                for number, group in enumerate(group_tools.find_groups(tx, shops), start=1)
                for account in group}
    return pd.array([group_of.get(account, pd.NA) for account in accounts], dtype="Int64")


def check_quality(file, known=None):
    """Бонус «Качество»: файл с разметкой label -> precision, recall, пропуски, ложные тревоги.

    known: выписка, на которой мы писали правила. Тогда в fresh лежит проверка построже: без операций, которые в ней
    уже есть, и с оценками, посчитанными заново.
    """
    loaded = load_csv(file)
    if not loaded.ok:
        return Quality(False, loaded.errors)
    report = replace(quality_tools.measure(loaded.df, analyse), skipped=loaded.skipped)
    source = load_csv(known) if known is not None and report.ok else None
    if source is None or not source.ok:
        return report
    rest = quality_tools.without_known(loaded.df, source.df)
    repeated = len(loaded.df) - len(rest)
    fresh = quality_tools.measure(rest, analyse) if repeated and len(rest) else None
    return replace(report, repeated=repeated, fresh=fresh)


account_groups = group_tools.describe_groups
neighbours = graph.neighbours
case_frames = graph.case_frames
