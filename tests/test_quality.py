import pandas as pd
import pytest
from conftest import DATA, as_file, table

from tracelite.api import analyse, check_quality, load_csv
from tracelite.bonus.quality import without_known


@pytest.fixture(scope="module")
def quality():
    return check_quality(DATA / "quality_demo.csv")


def test_numbers(quality):
    assert quality.ok and (quality.found, quality.marked, quality.alarms) == (68, 80, 70)
    assert (quality.recall, quality.precision) == (0.85, 0.971)


def test_examples_of_mistakes(quality):
    assert len(quality.missed) == 12 and (quality.missed["risk_score"] < 70).all()
    assert len(quality.false_alarms) == 2 and (quality.false_alarms["risk_score"] >= 70).all()


def test_stricter_check_without_rows_of_the_main_file(quality):
    """895 операций проверки взяты из основной выписки, и все они обычные. Без них находим чуть меньше."""
    report = check_quality(DATA / "quality_demo.csv", known=DATA / "transactions.csv")
    assert (report.found, report.marked, report.alarms) == (quality.found, quality.marked, quality.alarms) == (68, 80, 70)
    assert (report.rows, report.repeated, report.fresh.rows) == (1062, 895, 167)
    fresh = report.fresh
    assert (fresh.found, fresh.marked, fresh.alarms, len(fresh.false_alarms)) == (66, 80, 69, 3)
    assert (fresh.recall, fresh.precision) == (0.825, 0.957)
    assert quality.fresh is None and quality.repeated == 0


def test_repeated_rows_are_matched_one_to_one():
    known = table([])
    twice = pd.concat([known, known.head(1).assign(transaction_id="ДВОЙНИК"), known.head(2).assign(transaction_id=["Н1", "Н2"], amount=1)])
    assert without_known(twice, known)["transaction_id"].tolist() == ["ДВОЙНИК", "Н1", "Н2"]


def test_file_without_repeats_has_no_second_check():
    report = check_quality(as_file(table([]).assign(label="0")), known=DATA / "transactions.csv")
    assert report.ok and report.repeated == 0 and report.fresh is None


def test_label_does_not_change_scores():
    df = load_csv(DATA / "quality_demo.csv").df
    seen = []

    def spy(data):
        seen.append(list(data.columns))
        return analyse(data)

    from tracelite.bonus.quality import measure
    measure(df, spy)
    assert "label" not in seen[0] and "label" in df.columns


def test_file_without_label():
    result = check_quality(DATA / "transactions.csv")
    assert not result.ok and "Нет колонки label" in result.errors[0]


def test_wrong_label_is_named():
    result = check_quality(as_file(table([]).assign(label=["да"] + ["0"] * 24)))
    assert not result.ok and "BG0" in result.errors[0] and "«да»" in result.errors[0]


def test_skipped_rows_are_reported():
    df = table([]).assign(label="0")
    df["amount"] = df["amount"].astype(object)
    df.loc[3, "amount"] = "много"
    result = check_quality(as_file(df))
    assert result.ok and result.skipped == ["Строка 5 (BG3, ФОН3 → ФОН53): сумма не число «много»."]


def test_nothing_to_divide():
    """Ни схем, ни тревог: честно говорим «не посчитать», а не 0% или 100%."""
    result = check_quality(as_file(table([]).assign(label="0")))
    assert result.ok and result.recall is None and result.precision is None


def test_broken_file_does_not_crash():
    assert check_quality(b"").errors == ["Файл пустой."]
