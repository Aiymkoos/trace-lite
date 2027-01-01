"""Бонус «Качество»: сравнивает оценки с разметкой в колонке label.

label: 1 значит «операция из схемы», 0 значит «обычная». Правила этой колонки не видят:
сначала считаем оценки, и только потом сверяемся с разметкой.
"""
from collections import Counter
from dataclasses import dataclass, field

import pandas as pd

from .. import config as c

SHOWN_COLUMNS = ["transaction_id", "timestamp", "sender_account", "receiver_account",
                 "amount", "risk_score", "reasons"]


@dataclass
class Quality:
    ok: bool
    errors: list = field(default_factory=list)
    marked: int = 0          # сколько операций помечено в файле как схема
    alarms: int = 0          # скольким операциям мы дали высокий риск
    found: int = 0           # сколько помеченных нашли
    recall: float = None     # found / marked: какую долю схем нашли
    precision: float = None  # found / alarms: какая доля тревог верная
    missed: pd.DataFrame = None        # пропуски: помечены, но оценка ниже высокой
    false_alarms: pd.DataFrame = None  # ложные тревоги: не помечены, но оценка высокая
    skipped: list = field(default_factory=list)  # пропущенные плохие строки: номер и причина
    rows: int = 0             # сколько операций в проверке
    repeated: int = 0         # сколько из них уже есть в выписке, на которой мы писали правила
    fresh: "Quality" = None   # та же проверка без этих операций, посчитанная заново


def measure(df, analyse):
    """df: таблица из load_csv с колонкой label. analyse: та же функция, что считает оценки на экране."""
    errors = check_labels(df)
    if errors:
        return Quality(False, errors)
    marked = (df["label"].astype(str).str.strip() == "1").to_numpy()
    tx = analyse(df.drop(columns="label")).tx
    alarm = (tx["risk_score"] >= c.HIGH_FROM).to_numpy()
    found = int((alarm & marked).sum())
    return Quality(
        ok=True, rows=len(df), marked=int(marked.sum()), alarms=int(alarm.sum()), found=found,
        recall=share(found, marked.sum()), precision=share(found, alarm.sum()),
        missed=tx.loc[marked & ~alarm, SHOWN_COLUMNS].reset_index(drop=True),
        false_alarms=tx.loc[alarm & ~marked, SHOWN_COLUMNS].reset_index(drop=True),
    )


def without_known(df, known):
    """Операции, которых нет в known. Сравниваем все поля, кроме номера: номера в разных файлах свои.
    Одна операция из known закрывает одну одинаковую, вторая такая же уже новая."""
    fields = [name for name in c.REQUIRED_COLUMNS if name != "transaction_id"]
    left = Counter(known[fields].itertuples(index=False, name=None))
    fresh = []
    for row in df[fields].itertuples(index=False, name=None):
        fresh.append(left[row] == 0)
        left[row] -= left[row] > 0
    return df[fresh].reset_index(drop=True)


def share(part, whole):
    """Доля или None, если делить не на что: «0 из 0» это не ноль процентов."""
    return round(part / int(whole), 3) if whole else None


def check_labels(df):
    if "label" not in df.columns:
        return ["Нет колонки label. В ней должно быть 1 для операций из схем и 0 для обычных."]
    wrong = df[~df["label"].astype(str).str.strip().isin(["0", "1"])]
    if wrong.empty:
        return []
    examples = [f"Операция {i}: в label должно быть 0 или 1, а там «{value}»."
                for i, value in zip(wrong["transaction_id"], wrong["label"])]
    limit = c.MAX_ERROR_EXAMPLES
    more = [f"Показаны первые {limit} ошибок, всего их {len(examples)}."] if len(examples) > limit else []
    return examples[:limit] + more
