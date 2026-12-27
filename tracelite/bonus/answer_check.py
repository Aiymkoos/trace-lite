"""Проверка ответа ИИ-следователя: всё, что можно сверить с фактами, сверяем кодом.

Порядок проверки:
1. Весь ответ: русский ли он, не длинный ли, нет ли обвинений и того, чего нет в фактах (find_extra).
2. Каждое предложение: та ли оценка (check_risk), кто кому перевёл (check_direction), сколько пришло
   и ушло (check_sums) и относится ли остальное к названной операции (check_operations).
Смысл свободной фразы так не проверить, поэтому рядом с ответом показываем строки из Operation.line.
"""
import re
from dataclasses import dataclass
from functools import lru_cache

from .. import config as c
from ..words import MONTHS, money, number

ALPHABET = "а-яёәғқңөұүһі"  # русские и казахские буквы

# Ищем корни, чтобы поймать все формы слова. «Вор» только целым словом: есть «договор» и «говорит».
BLAME = re.compile(
    r"мошен|преступ|винов|блокир|блокн|замор[ао]ж|замороз|арест|украл|украд|краж|крад[её]|похи[тщ]|хищен|отмы[вт]|"
    r"обнал|дроп|афер|жулик|соучаст|сообщни|полиц|обман|кримин|ограб|незаконн|уголовн|наказ|закры[тв]|"
    r"\bвор(?:а|у|ом|ы|ов|ам|ами|ах)?\b|воров[аск]|ұрла|алаяқ|қылмыс|кінәл|"
    r"злоумышл|наруш\w*\s+(?:\w+\s+)?закон|\bв\s+суд\b", re.IGNORECASE)

BIG_WORDS = {"тыс": 1_000, "тысяч": 1_000, "млн": 1_000_000, "миллион": 1_000_000,
             "млрд": 1_000_000_000, "миллиард": 1_000_000_000}
BIG_NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)\s*(тысяч|тыс|миллион|млн|миллиард|млрд)\w*(?:\.(?=\s*(?:₸|т)))?",
                        re.IGNORECASE)
SMALL_WORDS = [(re.compile(rf"\b{word}\b", re.IGNORECASE), str(digit)) for word, digit in [
    (r"дв(?:а|е|ух|умя?)", 2), (r"тр(?:и|[её]х|[её]м|емя)", 3), (r"четыр(?:е|[её]х|[её]м|ьмя)", 4),
    (r"пят[ьи]", 5), (r"шест[ьи]", 6), (r"сем[ьи]", 7), (r"вос(?:емь|ьми)", 8), (r"девят[ьи]", 9)]]
NUMBER_WORDS = re.compile("|".join(BIG_WORDS) + r"|\bст[оа]\b|двест|трист|четырест|\w+сот\b|десят|дцат|сорок|девяност",
                          re.IGNORECASE)

# Единица -> как она бывает написана сразу после числа.
UNITS = {
    "₸": r"₸|тенге\b|тг\b", "%": r"%|процент", "минут": r"минут|мин\b", "часов": r"час|ч\b", "дней": r"дн[яей]|день",
    "переводов": r"перевод|операци", "счетов": r"сч[её]т", "дел": r"дел(?:а|о|е|ах)?\b",
    "посредников": r"посредник", "раз": r"раза?\b",
}
MEASURE = re.compile(r"(?<![\w.,:])(\d+(?:[.,]\d+)?)(?![\w:])(?:[\s\-]*(?:"
                     + "|".join(f"({forms})" for forms in UNITS.values()) + "))?", re.IGNORECASE)
SUM_FROM = 10_000  # такое число и без знака ₸ может быть только суммой
MONEY_VERB = re.compile(r"(?:ушл|приш|получ|отправ)\w*\s+$", re.IGNORECASE)  # «пришло 100» это тоже сумма

DATE_WORDS = re.compile(rf"(\d{{1,2}})\s+({'|'.join(MONTHS)})", re.IGNORECASE)
DATE_DIGITS = re.compile(r"\b(\d{1,2})\.(\d{2})\.(\d{4})\b")
DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
TIME = re.compile(r"\b\d{1,2}:\d{2}\b")

# Между словом «оценка» и числом допускаем только служебные слова, иначе поймаем чужое число.
SCORE = re.compile(
    r"оценк\w*(?:\W+(?:риск\w*|сч[её]т\w*|операци\w*|перевод\w*|дел\w*|равн\w*|составля\w*|у|не[ёе]|него|это|в|на))*"
    r"\W+(\d+)|риск\w*\W{1,3}(\d+)\s*%|(\d+)\s*(?:из|/)\s*100\b", re.IGNORECASE)
LEVEL = re.compile(
    r"(низк|средн|высок)\w*\s+(?:уров\w+\s+)?(?:риск|оценк)(?:\w*\s+у\s+сч[её]та\b)?|"
    r"(?:риск|оценк)\w*(?:\s+\w+){0,3}?\W+(низк|средн|высок)", re.IGNORECASE)
NO_ANSWER = re.compile(r"В данных нет ответа[^.!?\n]*[.!?]?", re.IGNORECASE)

# Счета в предложении заранее помечаем: «<ACC0148> отправил 464900 ₸ на <ACC0162>».
MARK, ON = r"<([^<>]+)>", r"\bна\s+(?:сч[её]т\s+)?"
SENT = r"(?:отправ\w+|перев[её]л\w*|перечисл\w+)"
TRANSFER = re.compile(rf"{MARK}\s+{SENT}([^<]*?){ON}{MARK}", re.IGNORECASE)
SENDER = re.compile(rf"\b(?:от|со?\s+сч[её]та)\s+{MARK}|{MARK}\s+{SENT}", re.IGNORECASE)
RECEIVER = re.compile(rf"(?<!внимание ){ON}{MARK}|{MARK}\s+получил", re.IGNORECASE)
# «Перевели» и «получили» сюда не входят: во множественном числе говорят о других счетах.
MOVED = re.compile(r"\b(?:(получил[ао]?|собрал[ао]?|приш(?:[её]л|л[аои])|поступил[аои]?)|"
                   r"отправил[ао]?|перев[её]л[ао]?|перечислил[ао]?|вывел[ао]?|уш(?:[её]л|л[аои]))\b"
                   rf"(?:[^\d.,:;<>]|{MARK})*\d[\d.,]*\s*\S*", re.IGNORECASE)
ROLES = "магазин|посредник|сборщик|источник"
ROLE = re.compile(rf"{MARK}\W+(?:(?:это|был[аи]?|является|здесь)\W+)?({ROLES})", re.IGNORECASE)
# О чём говорили перед оценкой: о самом счёте, о его роли или об операции и другом счёте (#).
SUBJECT = re.compile(r"((?:\bу|риск\w*|оценк\w*)\s+сч[её]та\b(?!\s*#)|\bсч[её]т\s+имеет)|"
                     rf"({ROLES})|(?:операци|перевод|#)", re.IGNORECASE)


@dataclass
class Operation:
    sender: str
    receiver: str
    amount: float
    time: str   # «12:14»
    date: str   # «24.11»
    accounts: set  # отправитель, получатель и все счета того же дела
    reasons: str   # причины тоже относятся к операции: «чуть ниже 50 000 ₸», «вернулись на ACC0188»
    line: str      # готовая строка для экрана: что было на самом деле


@dataclass
class Facts:
    """Всё, что модели разрешено знать: текст для неё самой и те же факты в удобном для проверки виде."""
    text: str
    account: str
    operations: dict  # номер -> Operation
    accounts: set     # все счета из фактов
    risks: dict       # счёт, операция или дело -> (оценка, уровень)
    roles: dict       # счёт -> его роли: общая и в каждом деле
    received: set     # суммы, которые приходили на счёт: по одной, по делам и всего
    sent: set         # суммы, которые уходили со счёта


def check_answer(text, facts):
    """Список проблем. Пустой список значит, что ответ можно показать."""
    if not re.search(f"[{ALPHABET}]", text, re.IGNORECASE):
        return ["нужен ответ по-русски"]
    problems = []
    if len(text) > c.AI_MAX_LETTERS:
        problems.append(f"ответ длиннее {c.AI_MAX_LETTERS} знаков")
    if BLAME.search(text):
        problems.append("нельзя никого обвинять и советовать наказание")
    if not find_names(text, facts.operations) and not NO_ANSWER.fullmatch(text.strip()):
        problems.append("не названа ни одна операция из фактов")
    simple = simplify_numbers(text)
    if NUMBER_WORDS.search(simple):
        problems.append("число написано словами, его нельзя проверить")
    extra = find_extra(text, facts.text)
    if extra:
        problems.append("в фактах нет: " + ", ".join(extra))
    before = []  # о чём говорили в прошлых предложениях: «Операция T000744 крупная. Её оценка 100»
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", simple):
        before = find_names(sentence, facts.risks) or before
        problems += check_risk(sentence, before, facts) + check_meaning(sentence, facts)
    return list(dict.fromkeys(problems))


# ---------- Весь ответ: нет ли того, чего нет в фактах ----------

def find_extra(text, facts_text):
    names, numbers, dates, measures = read_all(text)
    known_names, known_numbers, known_dates, known_measures = read_all(facts_text)
    extra = sorted(names - known_names) + [number(x) for x in sorted(numbers - known_numbers)]
    extra += sorted(dates - known_dates)
    # Число 90 в фактах есть, но это оценка. Поэтому «90 ₸» сверяем вместе с единицей.
    for amount, unit in sorted(measures - known_measures):
        if amount in known_numbers:
            extra.append(money(amount) if unit == "₸" else f"{number(amount)} {unit}")
    return extra


@lru_cache(maxsize=8)  # факты одни и те же для обеих попыток модели, второй раз их не разбираем
def read_all(text):
    simple = simplify_numbers(text)
    return *read_tokens(simple), read_dates(simple), read_measures(simple)


def read_tokens(text):
    """Делит текст на имена (номера операций, счета, время, любые латинские слова) и числа.

    Факты и ответ читаем одной и той же функцией, поэтому сравнивать их честно.
    """
    names, numbers = set(), set()
    for token in re.findall(r"\d{1,2}:\d{2}|\d+[.,]\d+|\w+", without_dates(text)):
        if re.fullmatch(r"\d+([.,]\d+)?", token):
            numbers.add(to_number(token))
        elif re.search(r"\d", token) or not re.fullmatch(f"[{ALPHABET}_]+", token, re.IGNORECASE):
            names.add(token)
    return names, numbers


def read_dates(text):
    """«24 ноября», «24.11.2026» и «2026-11-24» это один и тот же день «24.11»."""
    months = [month.lower() for month in MONTHS]
    found = {f"{int(d)}.{months.index(m.lower()) + 1:02d}" for d, m in DATE_WORDS.findall(text)}
    found |= {f"{int(d)}.{m}" for d, m, _ in DATE_DIGITS.findall(text)}
    return found | {f"{int(d)}.{m}" for _, m, d in DATE_ISO.findall(text)}


def without_dates(text):
    """Дни и месяцы уже проверены как даты. Год оставляем: он сверяется как обычное число."""
    text = DATE_WORDS.sub(" ", text)
    return DATE_ISO.sub(r" \1 ", DATE_DIGITS.sub(r" \3 ", text))


def read_measures(text):
    """Числа вместе с единицей: {(27.0, "минут"), (464900.0, "₸")}."""
    found = set()
    text = re.sub(r"\bшаг\w*\s+\d+", " ", without_dates(text), flags=re.IGNORECASE)  # «шаг 3 дела» это не три дела
    for match in MEASURE.finditer(text):
        value = to_number(match[1])
        if match.lastindex > 1:  # сработала скобка одной из единиц, они идут по порядку
            found.add((value, list(UNITS)[match.lastindex - 2]))
        elif value >= SUM_FROM or MONEY_VERB.search(text, max(0, match.start() - 20), match.start()):
            found.add((value, "₸"))
    return found


def read_sums(text):
    return {x for x, unit in read_measures(text) if unit == "₸"}


def simplify_numbers(text):
    """«476 000», «476,000», «476 тыс.» и «476000» это одно число: приводим к последнему виду."""
    text = re.sub(r"^[\s*#_-]*\d[.)][*_]*\s", "", text, flags=re.MULTILINE)  # номера пунктов списка
    text = re.sub(r"(?<=\d)[ \u00a0\u202f.,'](?=\d{3}(?!\d))", "", text)
    text = re.sub(r"\bKZT\b", "₸", text)
    for word, digit in SMALL_WORDS:  # «в семи делах» -> «в 7 делах»
        text = word.sub(digit, text)
    return BIG_NUMBER.sub(lambda m: f" {to_number(m[1]) * BIG_WORDS[m[2].lower()]:.15g} ", text)


def to_number(text):
    return float(text.replace(",", "."))


# ---------- Одно предложение: относится ли сказанное к тому, что названо ----------

def check_risk(sentence, named, facts):
    """Оценка и уровень должны быть у того, о ком речь: named, а если никто не назван, у самого счёта."""
    if not named or re.search(r"\bсч[её]т", sentence, re.IGNORECASE):
        named = [*named, facts.account]
    rest = any_of({facts.account}).sub(" ", sentence)
    rest = any_of(facts.risks).sub(" # ", any_of(facts.operations).sub(" операции ", rest))
    problems = []
    for match in [*SCORE.finditer(rest), *LEVEL.finditer(rest)]:
        about_account = is_about_account(rest[:match.end()], facts)
        risks = [facts.risks[name] for name in ([facts.account] if about_account else named)]
        said = next(filter(None, match.groups())).lower()
        if said.isdigit() and int(said) not in [score for score, _ in risks]:
            problems.append(f"оценка {said} неверная")
        if not said.isdigit() and not any(level.startswith(said) for _, level in risks):
            problems.append(f"неверный уровень риска «{match[0].strip()}»")
    return problems


def is_about_account(text, facts):
    """Последним перед оценкой назван сам счёт: «у счёта» или его роль, например «магазин»."""
    subjects = SUBJECT.findall(text)
    return bool(subjects) and bool(subjects[-1][0] or subjects[-1][1].lower() in facts.roles[facts.account])


def check_meaning(sentence, facts):
    """Роли, стороны и суммы. Если назван номер операции, остальное должно быть от неё."""
    marked = any_of(facts.accounts).sub(r"<\g<0>>", sentence)
    ids = find_names(sentence, facts.operations)
    moves = read_moves(marked, facts)
    problems = [f"у {account} другая роль, не {role}" for account, role in ROLE.findall(marked)
                if role.lower() not in facts.roles.get(account, ())]
    problems += check_sums(moves, ids, facts)
    if not ids:
        return problems + check_direction(marked, ids, facts)
    sums = read_sums(any_of([*facts.accounts, *facts.operations]).sub(" ", sentence))
    by_sum = [i for i, t in facts.operations.items()
              if {(t.receiver, "получал", t.amount), (t.sender, "отправлял", t.amount)} & moves]
    # Итог нескольких переводов («всего получил 285 000 ₸») ни к одной операции не относится.
    sums -= {x for who, _, x in moves if who == facts.account} - {facts.operations[i].amount for i in by_sum}
    # «Получил 464 900 ₸ и отправил 444 100 ₸ (T000748)»: первая сумма называет свою операцию, T000744.
    # Но сумма самой T000748 тоже должна быть, иначе «отправил 464 900 ₸ (T000748)» сошло бы за правду.
    if sums & {facts.operations[i].amount for i in ids}:
        ids += [i for i in by_sum if i not in ids]
    return problems + check_direction(marked, ids, facts) + check_operations(sentence, sums, ids, facts)


def check_direction(marked, ids, facts):
    """Кто отправил и кто получил. Без номера операции сверяем со всеми переводами из фактов."""
    known = [facts.operations[i] for i in ids] or list(facts.operations.values())
    problems = []
    for sender, middle, receiver in TRANSFER.findall(marked):
        if not any((t.sender, t.receiver) == (sender, receiver) and read_sums(middle) <= {t.amount} for t in known):
            problems.append(f"в фактах нет такого перевода от {sender} на {receiver}")
    senders = {a or b for a, b in SENDER.findall(marked)} - {t.sender for t in known}
    receivers = {a or b for a, b in RECEIVER.findall(marked)} - {t.receiver for t in known}
    receivers -= set(find_names(" ".join(t.reasons for t in known), facts.accounts))
    if ids and (senders or receivers):
        problems.append(f"перепутаны отправитель и получатель в {', '.join(ids)}")
    return problems


def read_moves(marked, facts):
    """Кто сколько получил или отправил: {("ACC0162", "получал", 464900.0)}. Если счёт не назван, речь о выбранном."""
    text = TIME.sub(" ", without_dates(any_of(facts.operations).sub(" ", marked)))
    moves = set()
    for match in MOVED.finditer(text):
        before = re.findall(rf"(?<!от )(?<!сч[её]та ){MARK}", text[:match.start()])
        who = before[-1] if before else facts.account
        moves |= {(who, "получал" if match[1] else "отправлял", x) for x in read_sums(re.sub(MARK, " ", match[0]))}
    return moves


def check_sums(moves, ids, facts):
    """Сумма после «получил» должна приходить на счёт, а после «отправил» уходить с него."""
    known = {"получал": facts.received, "отправлял": facts.sent}
    named = [facts.operations[i] for i in ids]
    foreign = {t.amount for t in named if facts.account not in (t.sender, t.receiver)}
    return [f"счёт не {verb} {money(x)}" for who, verb, x in sorted(moves)
            if who == facts.account and x not in known[verb] | foreign]


def check_operations(sentence, sums, ids, facts):
    """Счета, суммы, время и дата в предложении с номером операции."""
    named = [facts.operations[i] for i in ids]
    rest = any_of(facts.operations).sub(" ", sentence)
    wrong = set(find_names(rest, facts.accounts)) - {a for t in named for a in t.accounts}
    wrong |= set(TIME.findall(rest)) - {t.time for t in named}
    wrong |= read_dates(rest) - {t.date for t in named}
    in_reasons = {x for t in named for x in read_sums(simplify_numbers(t.reasons))}
    wrong |= {money(x) for x in sums - {t.amount for t in named} - in_reasons}
    return [f"не относится к {', '.join(ids)}: {', '.join(sorted(wrong))}"] if wrong else []


def find_names(text, names):
    """Какие из names встречаются в тексте целым словом, по порядку."""
    return list(dict.fromkeys(any_of(names).findall(text)))


def any_of(names):
    """Шаблон «любое из этих имён целым словом»."""
    return names_pattern(frozenset(names))


@lru_cache(maxsize=32)  # собирать шаблон долго, а имена в одном ответе всё время те же
def names_pattern(names):
    longest_first = sorted(names, key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, longest_first)) + r")(?!\w)")
