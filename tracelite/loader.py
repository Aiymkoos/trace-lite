"""Чтение CSV. Плохой файл не роняет программу, а даёт список понятных фраз."""
import csv
import io
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

from . import config
from .words import without_invisible


@dataclass
class LoadResult:
    ok: bool
    errors: list = field(default_factory=list)
    df: pd.DataFrame = None
    summary: dict = field(default_factory=dict)


def load_csv(file):
    """Читает файл с переводами. file: путь, байты или открытый файл (как в Streamlit)."""
    header, rows, errors = read_table(file, config.REQUIRED_COLUMNS)
    if errors:
        return LoadResult(False, errors)
    errors = check_rows(rows, "transaction_id", parse_transaction)
    if errors:
        return LoadResult(False, errors)
    df = pd.DataFrame([values for _, values in rows], columns=header)
    return LoadResult(True, [], df, summarize(df))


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
    """Возвращает колонки, строки [(номер строки в файле, словарь)] и ошибки."""
    try:
        text = decode(read_bytes(file))
    except OSError:
        return [], [], ["Файл не открылся. Проверьте, что он существует и не занят другой программой."]
    if text is None:
        return [], [], ["Это не CSV. Сохраните таблицу в формате CSV (UTF-8) и загрузите снова."]
    if not text.strip():
        return [], [], ["Файл пустой."]
    try:
        return split_rows(text, required)
    except csv.Error:
        return [], [], ["Не получилось разобрать файл как CSV. Проверьте кавычки и разделители."]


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
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=separator)
    header, rows, errors = None, [], []
    for cells in reader:
        # Невидимый знак внутри номера сделал бы из одного счёта два разных.
        cells = [without_invisible(cell).strip() for cell in cells]
        if not any(cells):
            continue  # пустые строки в конце файла не ошибка
        if header is None:
            header = [normal_name(cell, required) for cell in cells]
            errors = check_header(header, required)
            if errors:
                return [], [], errors
        elif len(cells) != len(header):
            errors.append(f"Строка {reader.line_num}: значений {len(cells)}, а колонок {len(header)}.")
        else:
            values = dict(zip(header, cells))
            values.pop("", None)  # лишний разделитель в конце каждой строки
            values["_comma_decimals"] = separator != ","
            rows.append((reader.line_num, values))
    if errors:
        return [], [], shorten(errors)
    if not rows:
        return [], [], ["В файле есть заголовок, но нет ни одной операции."]
    return [name for name in header if name], rows, []


def normal_name(name, required):
    return name.lower() if name.lower() in required else name


def check_header(header, required):
    missing = [name for name in required if name not in header]
    if len(missing) == len(required):
        return ["Файл не похож на нужную таблицу CSV. Нужны колонки: " + ", ".join(required) + "."]
    errors = [f"Нет колонки {name}." for name in missing]
    named = [name for name in header if name]
    for name in dict.fromkeys(named):
        if named.count(name) > 1:
            errors.append(f"Колонка {name} встречается несколько раз, оставьте одну.")
    return errors


# ---------- Проверка значений ----------

def check_rows(rows, id_column, parse):
    """Переводит тексты в числа и даты прямо в rows. Возвращает фразы об ошибках."""
    errors, seen = [], {}
    for line, values in rows:
        problems = parse(values, values.pop("_comma_decimals"))
        key = values[id_column]
        if not key:
            problems.append(f"пустой {id_column}")
        elif key in seen:
            problems.append(f"{id_column} {key} уже был в строке {seen[key]}")
        else:
            seen[key] = line
        errors += [f"Строка {line}: {problem}." for problem in problems]
    return drop_time_zone(rows) + shorten(errors)


def drop_time_zone(rows):
    """Время с пометкой пояса («+05:00», «Z») берём как написано, если пояс во всём файле один.

    Разные пояса сравнивать нельзя: одинаковые часы на деле могут отличаться на пять часов.
    """
    zones = {}
    for line, values in rows:
        time = values["timestamp"]
        if time is not None:
            zones.setdefault(time.utcoffset(), f"строка {line}: {zone_name(time)}")
            values["timestamp"] = time.replace(tzinfo=None)
    if len(zones) < 2:
        return []
    examples = ", ".join(list(zones.values())[:3])
    return [f"Время записано в разных часовых поясах ({examples}). Приведите его к одному поясу."]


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
