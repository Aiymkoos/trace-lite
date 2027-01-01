"""Чтение CSV. Плохая строка пропускается с номером и причиной, а плохой файл даёт список понятных фраз."""
import csv
import io
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from itertools import islice
from pathlib import Path

import pandas as pd

from . import config
from .gaps import Transfer, find_gaps, numbers
from .words import without_invisible


SIDES = ["sender_account", "receiver_account"]


@dataclass
class LoadResult:
    ok: bool
    errors: list = field(default_factory=list)
    df: pd.DataFrame = None
    summary: dict = field(default_factory=dict)
    skipped: list = field(default_factory=list)  # «Строка 17 (T16, A1 → A2): сумма не число «много».»
    gaps: dict = field(default_factory=dict)     # счёт -> почему из-за пропущенных строк его оценка может быть неточной
    warning: str = ""                            # у пропущенной строки не указан счёт: неточной может быть любая оценка


@dataclass
class BadRow:
    values: dict   # что удалось прочитать: колонка -> текст
    problems: list
    copy: bool = False  # точная копия другой строки: без неё ничего не потеряно
    moved: bool = False  # не хватает запятой или кавычки, и ячейки могли сдвинуться


def load_csv(file):
    """Читает файл с переводами. file: путь, байты или открытый файл (как в Streamlit)."""
    return load_table(file, config.REQUIRED_COLUMNS, "transaction_id", parse_transaction, summarize)


def load_table(file, required, id_column, parse, summary):
    """Общая загрузка для переводов и крипто. Плохие строки пропускаем, если их немного."""
    header, rows, bad, errors = read_table(file, required)
    if errors:
        return LoadResult(False, errors)
    total = len(rows) + len(bad)
    rows, errors = check_rows(rows, bad, id_column, parse)
    accounts = {row[side] for row in rows for side in SIDES if side in row}
    skipped = [f"Строка {line}{what_was_there(bad[line], id_column, accounts)}: {'; '.join(bad[line].problems)}."
               for line in sorted(bad)]
    if not errors and too_many(len(skipped), total):
        errors = [f"Плохих строк слишком много: {len(skipped)} из {total}. Исправьте файл и загрузите снова."]
    if errors:
        return LoadResult(False, errors + shorten(skipped))
    df = pd.DataFrame(rows, columns=header)
    lost = {line: row for line, row in sorted(bad.items()) if not row.copy} if set(SIDES) <= set(header) else {}
    return LoadResult(True, [], df, summary(df), skipped, gaps_after(df, lost, accounts), no_account(lost, accounts))


def what_was_there(row, id_column, accounts):
    """« (T000748, ACC0162 → ACC0218)»: по номерам понятно, что именно не посчитано."""
    sides = " → ".join(side for side in find_sides(row, accounts) if side)
    known = [text for text in (row.values.get(id_column), sides) if text]
    return f" ({', '.join(known)})" if known else ""


def find_sides(row, accounts):
    """Отправитель и получатель испорченной строки, пусто вместо того, что не узнать. Без одной запятой ячейки сдвинуты,
    поэтому ищем рядом два номера одного вида: «ACC0162» и «ACC0218». В своих колонках верим только знакомым счетам."""
    own = tuple(row.values.get(side) or "" for side in SIDES)
    if not row.moved:
        return own
    cells = [value for value in row.values.values() if value]
    for left, right in zip(cells, cells[1:]):
        if (left in accounts or right in accounts) and re.sub(r"\d", "0", left) == re.sub(r"\d", "0", right):
            return left, right
    return tuple(side if side in accounts else "" for side in own)


def gaps_after(df, lost, accounts):
    """Счета, которых коснулись пропущенные строки. Оценку не угадываем, а честно пишем, что она может быть неточной."""
    if not lost:
        return {}
    times = df["timestamp"].to_numpy("datetime64[us]").tolist()   # обычные даты сравниваются быстрее, чем pandas
    taken = [Transfer(*row) for row in zip(df[SIDES[0]], df[SIDES[1]], times, df["amount"])]
    return find_gaps(taken, [lost_transfer(line, row, accounts) for line, row in lost.items()])


def no_account(lost, accounts):
    """«В строке 387 не указан отправитель…»: кого пометить, неизвестно, поэтому предупреждаем обо всех счетах сразу."""
    lines = defaultdict(list)   # каких сторон нет -> номера строк
    for line, row in lost.items():
        missing = tuple(not side for side in find_sides(row, accounts))
        if any(missing):
            lines[missing].append(line)
    if not lines:
        return ""
    words = {(True, False): "не указан отправитель", (False, True): "не указан получатель",
             (True, True): "не понятны отправитель и получатель"}
    listed = ", ".join(f"{'в строке' if len(found) == 1 else 'в строках'} {numbers(found)} {words[missing]}"
                       for missing, found in lines.items())
    whose = "Чей это перевод" if sum(map(len, lines.values())) == 1 else "Чьи это переводы"
    return f"{listed[0].upper()}{listed[1:]}. {whose}, неизвестно, поэтому неточной может быть оценка любого счёта."


def lost_transfer(line, row, accounts):
    """Что известно о пропущенном переводе. Время и сумма, которых не прочитать, остаются пустыми."""
    values = row.values
    # Неизвестный счёт у каждой строки свой: два пустых места не значат, что это один и тот же человек.
    sender, receiver = (side or f"строка {line}, {name}" for side, name in zip(find_sides(row, accounts), SIDES))
    time, amount = values.get("timestamp"), values.get("amount")
    time = parse_time(time) if isinstance(time, str) else time
    amount = parse_number(amount, False) if isinstance(amount, str) else amount
    return Transfer(sender, receiver, time and time.replace(tzinfo=None),
                    None if amount is None or amount_problems(amount) else amount, line)


def too_many(bad, total):
    """Без пятой части строк цепочки рвутся, и оценкам верить нельзя. В коротком файле три строки прощаем."""
    return bad == total or bad > max(config.MAX_BAD_SHARE * total, config.BAD_ROWS_ALLOWED)


def summarize(df):
    accounts = set(df["sender_account"]) | set(df["receiver_account"])
    return {
        "transactions": len(df),
        "accounts": len(accounts),
        "total": df["amount"].sum().item(),
        "start": df["timestamp"].min(),
        "end": df["timestamp"].max(),
    }


# ---------- Файл -> строки таблицы ----------

def read_table(file, required):
    """Возвращает колонки, строки [(номер строки в файле, словарь)], плохие строки {номер: BadRow}
    и ошибки, из-за которых файл не прочитать совсем."""
    try:
        text = decode(read_bytes(file))
    except OSError:
        return [], [], {}, ["Файл не открылся. Проверьте, что он существует и не занят другой программой."]
    if text is None:
        return [], [], {}, ["Это не CSV. Сохраните таблицу в формате CSV (UTF-8) и загрузите снова."]
    if not text.strip():
        return [], [], {}, ["Файл пустой."]
    return split_rows(text, required)


def read_bytes(file):
    if isinstance(file, (bytes, bytearray)):
        return bytes(file)
    if isinstance(file, (str, Path)):
        return Path(file).read_bytes()
    if hasattr(file, "seek"):
        file.seek(0)  # Streamlit отдаёт один и тот же файл повторно, читаем с начала
    data = file.read()
    return data.encode("utf-8") if isinstance(data, str) else data


def decode(data):
    """Байты -> текст. Нулевые байты есть у картинок, Excel и архивов, но не у CSV."""
    if b"\x00" in data:
        return None
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def split_rows(text, required):
    first_line = text.lstrip().splitlines()[0]
    separator = max(",;\t", key=first_line.count)  # Excel пишет «;», а из таблицы копируют с табуляцией
    header, rows, bad = None, [], {}
    for line, cells, whole in read_records(text, separator):
        if not whole:
            bad[line] = BadRow(named_cells(header, cells), ["не закрыта кавычка"], moved=True)
            continue
        # Невидимый знак внутри номера сделал бы из одного счёта два разных.
        cells = [without_invisible(cell).strip() for cell in cells]
        if not any(cells):
            continue  # пустые строки в конце файла не ошибка
        if header is None:
            header = [normal_name(cell, required) for cell in cells]
            errors = check_header(header, required)
            if errors:
                return [], [], {}, errors
        elif len(cells) != len(header):
            bad[line] = BadRow(named_cells(header, cells), [f"значений {len(cells)}, а колонок {len(header)}"],
                               moved=True)
        else:
            values = dict(zip(header, cells))
            values.pop("", None)  # лишний разделитель в конце каждой строки
            values["_comma_decimals"] = separator != ","
            rows.append((line, values))
    if header is None:
        return [], [], {}, ["Не получилось разобрать файл как CSV. Проверьте кавычки и разделители."]
    if not rows and not bad:
        return [], [], {}, ["В файле есть заголовок, но нет ни одной операции."]
    return [name for name in header if name], rows, bad, []


def named_cells(header, cells):
    """Испорченная строка: до места ошибки ячейки обычно стоят на своих местах."""
    return dict(zip(header or [], (without_invisible(cell).strip() for cell in cells)))


def read_records(text, separator):
    """По очереди отдаёт (номер строки, ячейки, целая ли строка). Не целая, если в ней не закрыта кавычка.

    Из-за такой кавычки csv считает весь файл ниже одной ячейкой, и операции пропали бы молча.
    Поэтому портим только эту строку и читаем дальше со следующей.
    """
    lines = io.StringIO(text, newline="").readlines()
    start, columns = 0, None
    while start < len(lines):
        reader = csv.reader(islice(lines, start, None), delimiter=separator)
        first = start
        try:
            for cells in reader:
                end = start + reader.line_num
                if columns and swallowed(lines[first + 1:end], separator, columns):
                    raise csv.Error
                columns = columns or len(cells)
                yield first + 1, cells, True
                first = end
            return
        except csv.Error:
            yield first + 1, lines[first].replace('"', "").split(separator), False
            start = first + 1


def swallowed(lines, separator, columns):
    """Внутри одной ячейки оказались целые строки таблицы. Обычный перенос строки в тексте сюда не попадает."""
    return any(line.count(separator) >= columns - 1 for line in lines)


def normal_name(name, required):
    return name.lower() if name.lower() in required else name


def check_header(header, required):
    missing = [name for name in required if name not in header]
    if len(missing) == len(required):
        return ["Файл не похож на нужную таблицу CSV. Нужны колонки: " + ", ".join(required) + "."]
    errors = [f"Нет колонки {name}. В ней должно быть: {config.COLUMN_MEANING[name]}." for name in missing]
    named = [name for name in header if name]
    for name in dict.fromkeys(named):
        if named.count(name) > 1:
            errors.append(f"Колонка {name} встречается несколько раз, оставьте одну.")
    return errors


# ---------- Проверка значений ----------

def check_rows(rows, bad, id_column, parse):
    """Переводит тексты в числа и даты. Возвращает хорошие строки и ошибки файла, а причины плохих пишет в bad."""
    good, seen = [], {}
    for line, values in rows:
        problems = parse(values, values.pop("_comma_decimals"))
        key = values[id_column]
        if not key:
            problems.append(f"пустой {id_column}")
        elif key in seen:
            problems.append(f"{id_column} {key} уже был в строке {seen[key][0]}")
        elif not problems:
            seen[key] = line, values  # номер занимает только строка, которую взяли
        if problems:
            bad[line] = BadRow(values, problems, copy=key in seen and seen[key][1] == values)
        else:
            good.append((line, values))
    return drop_time_zone(good, bad)


def drop_time_zone(rows, bad):
    """Время с пометкой пояса («+05:00», «Z») берём как написано, если пояс во всём файле один.

    Разные пояса сравнивать нельзя: одинаковые часы на деле могут отличаться на пять часов. Если другой пояс
    всего у нескольких строк, пропускаем их. Если таких много, непонятно, какой пояс верный.
    """
    zones = Counter(values["timestamp"].utcoffset() for _, values in rows)
    main = max(zones, key=zones.get, default=None)
    if len(rows) - zones[main] > config.MAX_BAD_SHARE * len(rows):
        examples = {values["timestamp"].utcoffset(): f"строка {line}: {zone_name(values['timestamp'])}"
                    for line, values in reversed(rows)}
        listed = ", ".join(sorted(examples.values(), key=lambda text: int(text.split()[1][:-1]))[:3])
        return [], [f"Время записано в разных часовых поясах ({listed}). Приведите его к одному поясу."]
    usual = next((zone_name(v["timestamp"]) for _, v in rows if v["timestamp"].utcoffset() == main), "")
    good = []
    for line, values in rows:
        time = values["timestamp"]
        if time.utcoffset() == main:
            good.append(values | {"timestamp": time.replace(tzinfo=None)})
        else:
            bad[line] = BadRow(values | {"timestamp": None}, [f"другой часовой пояс ({zone_name(time)}, а в файле {usual})"])
    return good, []


def zone_name(time):
    return "без пояса" if time.tzinfo is None else time.isoformat()[-6:]


def shorten(errors):
    limit = config.MAX_ERROR_EXAMPLES
    if len(errors) <= limit:
        return errors
    return errors[:limit] + [f"Показаны первые {limit} ошибок, всего их {len(errors)}."]


def parse_transaction(values, comma_decimals):
    problems = []
    parse_field(values, "timestamp", parse_time, "не понятна дата", problems)
    parse_field(values, "amount", lambda text: parse_number(text, comma_decimals),
                "сумма не число", problems)
    parse_field(values, "sender_account_age_days", lambda text: parse_number(text, comma_decimals),
                "возраст счёта не число", problems)
    amount, age = values["amount"], values["sender_account_age_days"]
    if amount is not None:
        problems += amount_problems(amount)
    if age is not None and age < 0:
        problems.append(f"возраст счёта меньше нуля ({age})")
    sender, receiver = values["sender_account"], values["receiver_account"]
    if not sender:
        problems.append("пустой счёт отправителя")
    if not receiver:
        problems.append("пустой счёт получателя")
    if sender and sender == receiver:
        problems.append(f"отправитель и получатель совпадают ({sender})")
    return problems


def amount_problems(amount):
    if amount == 0:
        return ["сумма равна нулю"]
    if amount < 0:
        return [f"сумма отрицательная ({amount})"]
    if amount > config.MAX_AMOUNT:
        return [f"сумма слишком большая ({amount})"]
    return []


def parse_field(values, name, parse, phrase, problems):
    text = values[name]
    values[name] = parse(text)
    if values[name] is None:
        problems.append(f"{phrase} «{text[:40]}»" if text else f"{phrase} (пустое значение)")


def parse_time(text):
    """Дата вместе со временем: без времени нельзя искать ночные переводы и цепочки."""
    if ":" not in text:
        return None
    time = None
    try:
        time = datetime.fromisoformat(text.replace("Z", "+00:00"))  # Python 3.10 не понимает букву Z
    except ValueError:
        for form in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):  # так пишет русский Excel
            try:
                time = datetime.strptime(text, form)
                break
            except ValueError:
                continue
    if time is None or not config.MIN_YEAR <= time.year <= config.MAX_YEAR:
        return None
    return time


def parse_number(text, comma_decimals):
    text = text.replace(" ", "").replace("\u00a0", "")
    if comma_decimals:  # русский Excel: разделитель «;», дробная часть через запятую
        text = text.replace(",", ".")
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return int(value) if value.is_integer() else value
