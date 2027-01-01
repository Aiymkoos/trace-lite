"""Плохая строка пропускается с номером и причиной, а плохой файл даёт понятную фразу вместо падения."""
import io

import pandas as pd
import pytest
from conftest import DATA

from tracelite.api import analyse, load_csv
from tracelite.config import COLUMN_MEANING, REQUIRED_COLUMNS

HEADER = ",".join(REQUIRED_COLUMNS)
GOOD = "T1,2026-11-01 10:00:00,A,B,5000,card,Астана,100"


def load(*lines, header=HEADER):
    return load_csv("\n".join([header, *lines]).encode("utf-8"))


def test_good_file():
    result = load(GOOD)
    assert result.ok and result.errors == [] and len(result.df) == 1
    assert result.df["amount"].tolist() == [5000]


@pytest.mark.parametrize("line, phrase", [
    ("T2,вчера,A,B,5000,card,Астана,100", "не понятна дата «вчера»"),
    ("T2,2026-13-45 10:00:00,A,B,5000,card,Астана,100", "не понятна дата"),
    ("T2,2026-11-01,A,B,5000,card,Астана,100", "не понятна дата"),
    ("T2,2026-11-01 11:00:00,A,B,много,card,Астана,100", "сумма не число «много»"),
    ("T2,2026-11-01 11:00:00,A,B,nan,card,Астана,100", "сумма не число"),
    ("T2,2026-11-01 11:00:00,A,B,inf,card,Астана,100", "сумма не число"),
    ("T2,2026-11-01 11:00:00,A,B,,card,Астана,100", "сумма не число"),
    ("T2,2026-11-01 11:00:00,A,B,0,card,Астана,100", "сумма равна нулю"),
    ("T2,2026-11-01 11:00:00,A,B,-5,card,Астана,100", "сумма отрицательная"),
    ("T2,2026-11-01 11:00:00,A,B,1e300,card,Астана,100", "сумма слишком большая"),
    ("T1,2026-11-01 11:00:00,A,B,5000,card,Астана,100", "transaction_id T1 уже был в строке 2"),
    (",2026-11-01 11:00:00,A,B,5000,card,Астана,100", "пустой transaction_id"),
    ("T2,2026-11-01 11:00:00,,B,5000,card,Астана,100", "пустой счёт отправителя"),
    ("T2,2026-11-01 11:00:00,A,,5000,card,Астана,100", "пустой счёт получателя"),
    ("T2,2026-11-01 11:00:00,A,A,5000,card,Астана,100", "отправитель и получатель совпадают"),
    ("T2,2026-11-01 11:00:00,A,B,5000,card,Астана,давно", "возраст счёта не число"),
    ("T2,2026-11-01 11:00:00,A,B,5000", "значений 5, а колонок 8"),
])
def test_bad_row_is_skipped_and_named(line, phrase):
    result = load(GOOD, line)
    assert result.ok and result.errors == [], result.errors
    assert result.df["transaction_id"].tolist() == ["T1"] and result.summary["transactions"] == 1
    [text] = result.skipped
    assert text.startswith("Строка 3 (") and f"): {phrase}" in text, text


def test_good_file_has_nothing_skipped(main_df):
    assert load_csv(DATA / "transactions.csv").skipped == [] and len(main_df) == 1000


def test_all_problems_of_one_row_are_in_one_line():
    result = load(GOOD, "T2,вчера,A,A,много,card,Астана,100")
    assert result.skipped == ["Строка 3 (T2, A → A): не понятна дата «вчера»; сумма не число «много»; "
                              "отправитель и получатель совпадают (A)."]


def many(good, bad):
    """Сначала хорошие строки, потом плохие."""
    return load(*[GOOD.replace("T1", f"T{i}", 1) for i in range(good)],
                *[f"X{i},вчера,A,B,5000,card,Астана,100" for i in range(bad)])


@pytest.mark.parametrize("good, bad, ok", [
    (80, 20, True), (79, 21, False),   # больше пятой части плохих: файл не берём
    (1, 3, True), (1, 4, False),       # в коротком файле три строки прощаем
    (0, 1, False),                     # считать нечего
])
def test_too_many_bad_rows(good, bad, ok):
    result = many(good, bad)
    assert result.ok == ok
    if ok:
        assert len(result.df) == good and len(result.skipped) == bad
    else:
        assert result.df is None
        assert result.errors[0] == (f"Плохих строк слишком много: {bad} из {good + bad}. "
                                    "Исправьте файл и загрузите снова.")
        assert f"Строка {good + 2} (X0, A → B): не понятна дата" in result.errors[1]


def test_scores_do_not_depend_on_a_skipped_row(main_df):
    """Плохая строка посреди настоящего файла: остальные операции получают те же оценки."""
    lines = (DATA / "transactions.csv").read_text(encoding="utf-8").splitlines()
    lines.insert(501, "СЛОМАНО,вчера,ACC0001,ACC0002,много,card,Астана,100")
    result = load_csv("\n".join(lines).encode("utf-8"))
    assert result.skipped == ["Строка 502 (СЛОМАНО, ACC0001 → ACC0002): не понятна дата «вчера»; сумма не число «много»."]
    pd.testing.assert_frame_equal(result.df, main_df)


@pytest.mark.parametrize("broken", [
    'T2,2026-11-01 11:00:00,A,B,5000,card,"Астана,100',       # кавычку открыли и забыли
    'T2,2026-11-01 11:00:00,A,B,5000,card,Астана,"100',       # то же в последней колонке: ячеек ровно восемь
    '"T2,2026-11-01 11:00:00,A,B,5000,card,Астана,100',
])
def test_open_quote_spoils_only_its_own_row(broken):
    """Раньше весь файл ниже такой кавычки становился одной ячейкой, и операции могли пропасть."""
    rest = [GOOD.replace("T1", f"T{i}", 1) for i in range(3, 3000)]
    result = load(GOOD, broken, *rest)
    assert result.ok and result.skipped == ["Строка 3 (T2, A → B): не закрыта кавычка."]
    assert set(result.gaps) == {"A", "B"}
    assert len(result.df) == 1 + len(rest)


def test_line_break_inside_a_comment_is_fine():
    result = load(GOOD + ',"две\nстроки"', GOOD.replace("T1", "T2", 1) + ",x", "T3,вчера,A,B,1,c,Астана,1,x",
                  header=HEADER + ",комментарий")
    assert result.ok and len(result.df) == 2
    assert result.skipped == ["Строка 5 (T3, A → B): не понятна дата «вчера»."]   # номер строки как в самом файле


def test_accounts_of_a_skipped_row_are_marked(main_df, main_analysis):
    """Без T000748 цепочка D05 рвётся, и ACC0162 падает с 90 до 0. Сами мы этого не исправим, но сказать обязаны."""
    lines = (DATA / "transactions.csv").read_text(encoding="utf-8").replace("444100", "много", 1).splitlines()
    loaded = load_csv("\n".join(lines).encode("utf-8"))
    assert loaded.skipped == ["Строка 749 (T000748, ACC0162 → ACC0218): сумма не число «много»."]
    own = "Пропущена строка 749 с переводом этого счёта. Оценка может быть неточной."
    near = "Пропущена строка 749 рядом с переводами этого счёта. Оценка может быть неточной."
    assert loaded.gaps == {"ACC0012": near, "ACC0093": near, "ACC0148": near, "ACC0158": near, "ACC0162": own, "ACC0218": own}
    result = analyse(loaded.df, loaded.gaps)
    assert result.gaps == loaded.gaps and main_analysis.gaps == {}
    assert result.accounts.set_index("account").loc["ACC0162", "score"] == 0   # поэтому пометка и нужна
    pd.testing.assert_frame_equal(result.accounts, analyse(loaded.df).accounts)   # на оценки пометка не влияет


def test_copy_of_a_row_loses_nothing():
    """Точная копия строки пропущена зря ничего не потеряв, а вот другая операция с тем же номером потеряна."""
    assert load(GOOD, GOOD).gaps == {}
    assert set(load(GOOD, GOOD.replace("5000", "7000")).gaps) == {"A", "B"}


def test_gaps_of_many_rows():
    result = many(80, 15)
    assert result.gaps["A"].startswith("Пропущены строки 82, 83, ") and " и другие с переводом" in result.gaps["A"]


def test_skipped_row_does_not_take_the_number():
    """Первая T2 сломана и пропущена, поэтому вторая, верная, это не повтор."""
    result = load(GOOD, "T2,вчера,A,B,5000,card,Астана,100", GOOD.replace("T1", "T2", 1))
    assert result.df["transaction_id"].tolist() == ["T1", "T2"] and len(result.skipped) == 1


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
    assert result.errors == [f"Нет колонки {name}. В ней должно быть: {COLUMN_MEANING[name]}."]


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


def test_a_few_rows_in_another_time_zone_are_skipped():
    result = load(*[at(f"T{i}", "2026-11-01T00:25:07+05:00") for i in range(9)], at("T9", "2026-11-01T00:25:07Z"))
    assert result.ok and len(result.df) == 9
    assert result.skipped == ["Строка 11 (T9, A → B): другой часовой пояс (+00:00, а в файле +05:00)."]


@pytest.mark.parametrize("zone", ["Z", "+05:00", ""])
def test_one_time_zone_is_taken_as_written(zone):
    result = load(at("T1", "2026-11-01T00:25:07" + zone), at("T2", "2026-11-01T01:00:00" + zone))
    assert result.ok, result.errors
    assert result.df["timestamp"].tolist() == [pd.Timestamp("2026-11-01 00:25:07"), pd.Timestamp("2026-11-01 01:00")]


def test_missing_file():
    assert not load_csv(DATA / "нет_такого.csv").ok


def test_not_more_than_ten_examples():
    result = load(*[f"T{i},вчера,A,B,5000,card,Астана,100" for i in range(50)])
    assert len(result.errors) == 12 and "всего их 50" in result.errors[-1]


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
