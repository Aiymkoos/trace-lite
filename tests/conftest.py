"""Общие заготовки: маленькие файлы с переводами, которые легко придумать в голове."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tracelite.api import analyse, load_csv  # noqa: E402

DATA = ROOT / "data"


def tx(id, time, sender, receiver, amount, city="Астана", age=500, channel="web"):
    """Один перевод. time вида «10 12:30» значит 10 ноября, 12:30."""
    day, clock = time.split()
    return {"transaction_id": id, "timestamp": pd.Timestamp(f"2026-11-{int(day):02d} {clock}"),
            "sender_account": sender, "receiver_account": receiver, "amount": amount,
            "channel": channel, "city": city, "sender_account_age_days": age}


def table(rows):
    """Переводы плюс обычный фон, чтобы «обычная сумма» в файле была 10 000 ₸."""
    background = [tx(f"BG{i}", f"{i + 1} 12:00", f"ФОН{i}", f"ФОН{i + 50}", 10_000) for i in range(25)]
    return pd.DataFrame(background + rows)


def habit(sender, amount, n=5):
    """История счёта: n обычных переводов, чтобы было с чем сравнивать."""
    return [tx(f"H-{sender}-{i}", f"{i + 1} 15:00", sender, f"ДРУГ{i}", amount) for i in range(n)]


def scores(analysis):
    return dict(zip(analysis.tx["transaction_id"], analysis.tx["risk_score"]))


def kinds(analysis):
    return sorted(case["kind"] for case in analysis.cases)


@pytest.fixture(scope="session")
def main_df():
    loaded = load_csv(DATA / "transactions.csv")
    assert loaded.ok, loaded.errors
    return loaded.df


@pytest.fixture(scope="session")
def main_analysis(main_df):
    return analyse(main_df)


def as_file(df):
    """Таблица -> байты CSV, как будто файл загрузили через экран."""
    return df.to_csv(index=False).encode("utf-8")
