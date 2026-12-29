"""Плохие файлы: понятная фраза вместо падения."""
import io

import pandas as pd
import pytest
from conftest import DATA

from tracelite.api import load_csv
from tracelite.config import REQUIRED_COLUMNS

HEADER = ",".join(REQUIRED_COLUMNS)
GOOD = "T1,2026-11-01 10:00:00,A,B,5000,card,Астана,100"


def load(*lines, header=HEADER):
    return load_csv("\n".join([header, *lines]).encode("utf-8"))


def test_good_file():
    result = load(GOOD)
    assert result.ok and result.errors == [] and len(result.df) == 1
    assert result.df["amount"].tolist() == [5000]


@pytest.mark.parametrize("line, phrase", [
    ("T2,вчера,A,B,5000,card,Астана,100", "Строка 3: не понятна дата «вчера»"),
    ("T2,2026-13-45 10:00:00,A,B,5000,card,Астана,100", "Строка 3: не понятна дата"),
    ("T2,2026-11-01,A,B,5000,card,Астана,100", "Строка 3: не понятна дата"),
    ("T2,2026-11-01 11:00:00,A,B,много,card,Астана,100", "Строка 3: сумма не число «много»"),
    ("T2,2026-11-01 11:00:00,A,B,nan,card,Астана,100", "Строка 3: сумма не число"),
    ("T2,2026-11-01 11:00:00,A,B,inf,card,Астана,100", "Строка 3: сумма не число"),
    ("T2,2026-11-01 11:00:00,A,B,,card,Астана,100", "Строка 3: сумма не число"),
    ("T2,2026-11-01 11:00:00,A,B,0,card,Астана,100", "Строка 3: сумма равна нулю"),
    ("T2,2026-11-01 11:00:00,A,B,-5,card,Астана,100", "Строка 3: сумма отрицательная"),
    ("T2,2026-11-01 11:00:00,A,B,1e300,card,Астана,100", "Строка 3: сумма слишком большая"),
    ("T1,2026-11-01 11:00:00,A,B,5000,card,Астана,100", "Строка 3: transaction_id T1 уже был в строке 2"),
    (",2026-11-01 11:00:00,A,B,5000,card,Астана,100", "Строка 3: пустой transaction_id"),
    ("T2,2026-11-01 11:00:00,,B,5000,card,Астана,100", "Строка 3: пустой счёт отправителя"),
    ("T2,2026-11-01 11:00:00,A,,5000,card,Астана,100", "Строка 3: пустой счёт получателя"),
    ("T2,2026-11-01 11:00:00,A,A,5000,card,Астана,100", "Строка 3: отправитель и получатель совпадают"),
    ("T2,2026-11-01 11:00:00,A,B,5000,card,Астана,давно", "Строка 3: возраст счёта не число"),
    ("T2,2026-11-01 11:00:00,A,B,5000", "Строка 3: значений 5, а колонок 8"),
])
def test_bad_row(line, phrase):
    result = load(GOOD, line)
    assert not result.ok and result.df is None
    assert any(phrase in error for error in result.errors), result.errors


@pytest.mark.parametrize("data, phrase", [
    (b"", "Файл пустой"),
    (b"  \n\n", "Файл пустой"),
    (b"\xef\xbb\xbf", "Файл пустой"),
    (HEADER.encode(), "нет ни одной операции"),
    (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "Это не CSV"),
    (b"PK\x03\x04\x14\x00\x06\x00", "Это не CSV"),
    ("Просто письмо другу, не таблица".encode(), "не похож на нужную таблицу"),
    (b'{"a": 1}', "не похож на нужную таблицу"),
])
def test_not_a_table(data, phrase):
    result = load_csv(data)
    assert not result.ok and phrase in result.errors[0], result.errors


@pytest.mark.parametrize("name", REQUIRED_COLUMNS)
def test_missing_column_is_named(name):
    columns = [column for column in REQUIRED_COLUMNS if column != name]
    result = load(header=",".join(columns))
    assert result.errors == [f"Нет колонки {name}."]


def at(id, time):
    return f"{id},{time},A,B,5000,card,Астана,100"


@pytest.mark.parametrize("first, second", [
    ("2026-11-01T00:25:07+05:00", "2026-11-01T00:25:07Z"),   # одинаковые часы, а разница пять часов
    ("2026-11-01T00:25:07+05:00", "2026-11-01T00:25:07+06:00"),
    ("2026-11-01T00:25:07+05:00", "2026-11-01 00:25:07"),
])
def test_mixed_time_zones_are_an_error(first, second):
    result = load(at("T1", first), at("T2", second))
    assert not result.ok and result.df is None
    assert "в разных часовых поясах (строка 2: +05:00, строка 3: " in result.errors[0]


@pytest.mark.parametrize("zone", ["Z", "+05:00", ""])
def test_one_time_zone_is_taken_as_written(zone):
    result = load(at("T1", "2026-11-01T00:25:07" + zone), at("T2", "2026-11-01T01:00:00" + zone))
    assert result.ok, result.errors
    assert result.df["timestamp"].tolist() == [pd.Timestamp("2026-11-01 00:25:07"), pd.Timestamp("2026-11-01 01:00")]


def test_missing_file():
    assert not load_csv(DATA / "нет_такого.csv").ok


def test_not_more_than_ten_examples():
    result = load(*[f"T{i},вчера,A,B,5000,card,Астана,100" for i in range(50)])
    assert len(result.errors) == 11 and "всего их 50" in result.errors[-1]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1251"])
@pytest.mark.parametrize("separator", [",", ";", "\t"])
def test_encodings_and_separators(encoding, separator, main_df):
    text = (DATA / "transactions.csv").read_text(encoding="utf-8").replace(",", separator)
    result = load_csv(io.BytesIO(text.encode(encoding)))
    assert result.ok, result.errors
    pd.testing.assert_frame_equal(result.df, main_df)


def test_russian_excel_format():
    result = load("T1;01.11.2026 10:30;A;B;12 000,50;card;Астана;100", header=HEADER.replace(",", ";"))
    assert result.ok, result.errors
    assert result.df["amount"][0] == 12000.5
    assert result.df["timestamp"][0] == pd.Timestamp("2026-11-01 10:30")


def test_extra_column_and_blank_lines():
    result = load(GOOD + ",заметка", "", "", header=HEADER + ",комментарий")
    assert result.ok and result.df["комментарий"].tolist() == ["заметка"]


def test_same_upload_can_be_read_twice():
    upload = io.BytesIO((HEADER + "\n" + GOOD).encode("utf-8"))
    assert load_csv(upload).ok and load_csv(upload).ok
