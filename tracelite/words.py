"""Как писать числа, суммы и даты словами, чтобы окончания были правильными."""
import unicodedata

MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
          "августа", "сентября", "октября", "ноября", "декабря"]


def plural(n, one, few, many):
    """1 счёт, 2 счета, 5 счетов: выбирает слово для числа n."""
    if 11 <= n % 100 <= 14:
        return many
    if n % 10 == 1:
        return one
    if 2 <= n % 10 <= 4:
        return few
    return many


def count(n, one, few, many):
    return f"{number(n)} {plural(n, one, few, many)}"


def number(x):
    """12345.5 -> «12 345,50», целые числа без копеек."""
    if float(x).is_integer():
        return f"{int(x):,}".replace(",", " ")
    return f"{x:,.2f}".replace(",", " ").replace(".", ",")


def money(x):
    return f"{number(x)} ₸"


def times(ratio):
    """Во сколько раз: «2,4 раза», «12 раз», «22 раза»."""
    if ratio < 10 and round(ratio, 1) != round(ratio):
        return f"{ratio:.1f} раза".replace(".", ",")
    return count(round(ratio), "раз", "раза", "раз")


def transfers(n):
    return count(n, "перевод", "перевода", "переводов")


def of_transfers(n):
    """Для фраз «из 21 перевода», «из 5 переводов»."""
    return count(n, "перевода", "переводов", "переводов")


def of_accounts(n):
    """Для фраз «с 21 счёта», «с 11 счетов»."""
    return count(n, "счёта", "счетов", "счетов")


def minutes(n):
    """Для фраз «за 1 минуту», «за 2 минуты», «за 15 минут»."""
    return count(n, "минуту", "минуты", "минут")


def minutes_between(before, now):
    """Сколько минут прошло. Считаем по часам и минутам, которые видны на экране, без секунд."""
    return int((now.floor("min") - before.floor("min")).total_seconds() // 60)


def span(n):
    """Сколько прошло: «27 минут», «3 часа 5 минут», «2 дня»."""
    hours, rest = divmod(n, 60)
    if hours < 2:
        return minutes(n)
    if hours < 48:
        return f"{count(hours, 'час', 'часа', 'часов')} {minutes(rest)}"
    return count(hours // 24, "день", "дня", "дней")


def passed_on_text(spent, share):
    """Что стало с полученными деньгами: «за 27 минут дальше ушло 96% денег»."""
    when = f"за {span(spent)}" if spent else "в ту же минуту"
    return f"{when} дальше ушло {round(100 * share)}% денег"


def day(time):
    return f"{time.day} {MONTHS[time.month - 1]}"


def clock(time):
    return f"{time:%H:%M}"


def without_invisible(text):
    """Убирает знаки, которых не видно на экране: метку BOM, мягкий перенос и похожие. Абзацы остаются."""
    if text.isprintable():
        return text  # почти всегда так, и это в разы быстрее
    return "".join(x for x in text if x in "\n\t" or unicodedata.category(x) not in ("Cf", "Cc"))


def capital(text):
    return text[:1].upper() + text[1:]
