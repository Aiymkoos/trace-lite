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
from ..words import MONTHS, money, number, times

ALPHABET = "а-яёәғқңөұүһі"  # русские и казахские буквы

# Ищем корни, чтобы поймать все формы слова. «Вор» только целым словом: есть «договор» и «говорит».
BLAME = re.compile(
    r"мошен|преступ|винов|блокир|блокн|замор[ао]ж|замороз|арест|украл|украд|краж|крад[её]|похи[тщ]|хищен|отмы[вт]|"
    r"обнал|дроп|афер|жулик|соучаст|сообщни|полиц|обман|кримин|ограб|законн|уголовн|наказ|закры[тв]|"
    r"\bвор(?:а|у|ом|ы|ов|ам|ами|ах)?\b|воров[аск]|ұрла|алаяқ|қылмыс|кінәл|"
    r"злоумышл|наруш\w*\s+(?:\w+\s+)?закон|\bв\s+суд\b|"
    # Оправдывать и судить о человеке тоже нельзя: модель писала «можно доверять владельцу», «счёт безопасен»
    # и «оценка 100 указывает на легитимность операции».
    r"легитимн|опасн|опасен|довер[яи]|\bверить\b|честн|\bчист(?:а|ый|ая|ое|ые)?\b|"
    r"плох\w+\s+человек|\bспециально\b|нарочно|намеренно|умышленн",
    re.IGNORECASE)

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

# Год после месяца: «24 ноября 2026». Но в «24 ноября 2000 ₸» это сумма, а не год.
DATE_WORDS = re.compile(rf"(\d{{1,2}})\s+({'|'.join(MONTHS)})(?:\s+(20\d{{2}})\b(?!\s*(?:{UNITS['₸']})))?", re.IGNORECASE)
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
# «Подозрительный перевод» и «без признаков риска» сверяем с уровнем так же, как «высокий риск».
ALARM = re.compile(r"(признак\w*\s+риска|подозрительн\w*|тревожн\w*|необычн\w*)", re.IGNORECASE)
NOT = re.compile(r"\b(?:нет|не|без|ни|отсутств\w+)\b", re.IGNORECASE)
CLAUSE = re.compile(r"[,;:—–]")
EVERY = re.compile(r"\b(?:об[ае]|обоих|обеих|все|всех|кажд\w+)\b(?:\s+(?:\w+\s+){0,2}?(сч[её]т))?", re.IGNORECASE)
NO_ANSWER = re.compile(r"(?:Нет данных [^.!?\n]*[.!?]\s*)?В данных нет ответа[^.!?\n]*[.!?]?", re.IGNORECASE)

# Счета в предложении заранее помечаем: «<ACC0148> отправил 464900 ₸ на <ACC0162>».
MARK, ON = r"<([^<>]+)>", r"\bна\s+(?:сч[её]т\s+)?"
SENT = r"(?:отправ\w+|перев[её]л\w*|перечисл\w+)"
TRANSFER = re.compile(rf"{MARK}\s+{SENT}((?:(?!\bна\s+(?:этот\s+)?сч[её]т\b(?!\s*<))[^<])*?){ON}{MARK}", re.IGNORECASE)
SENDER = re.compile(rf"\b(?:от|со?\s+сч[её]та)\s+{MARK}|{MARK}\s+{SENT}", re.IGNORECASE)
RECEIVER = re.compile(rf"(?<!внимание ){ON}{MARK}|{MARK}\s+получил(?!\w*\s+(?:\w+\s+)?оценк)",
                      re.IGNORECASE)
# «Перевели» и «получили» сюда не входят: во множественном числе говорят о других счетах.
MOVED = re.compile(r"\b(?:(получил[ао]?|собрал[ао]?|приш(?:[её]л|л[аои])|поступил[аои]?)|"
                   r"отправил[ао]?|перев[её]л[ао]?|перечислил[ао]?|вывел[ао]?|уш(?:[её]л|л[аои]))\b"
                   rf"(?:[^\d.,:;<>]|{MARK})*\d[\d.,]*\s*\S*", re.IGNORECASE)
ROLES = "магазин|посредник|сборщик|источник"
ROLE = re.compile(rf"{MARK}\W+(?:(?:это|был[аи]?|является|здесь)\W+)?({ROLES})", re.IGNORECASE)
# О чём говорили перед оценкой: о самом счёте, о его роли или об операции и другом счёте (#).
SUBJECT = re.compile(r"((?:\bу|риск\w*|оценк\w*)\s+сч[её]та\b(?!\s*#)|\bсч[её]т\s+имеет)|"
                     rf"({ROLES})|(?:операци|перевод|#)", re.IGNORECASE)

# Слова для check_comparisons.
LARGEST = re.compile(r"\bсам\w+\s+(?:больш|крупн)|крупнейш|наибольш", re.IGNORECASE)
IN_CASE = re.compile(r"цепочк|круг|сери|схем|\bдел[аеоу]\b", re.IGNORECASE)
ORDER = {"перв": "первый", "втор": "второй", "трет": "третий", "четверт": "четвёртый", "пят": "пятый", "шест": "шестой",
         "седьм": "седьмой", "восьм": "восьмой", "девят": "девятый", "последн": "последний"}
SCHEME_WORDS = {"цепочка": re.compile(r"\bцепочк", re.IGNORECASE),
                "круг": re.compile(r"(?<!участник )(?<!участника )\b(?:круг(?!л)|кольц)", re.IGNORECASE)}  # роль не считаем
# Место: «второй шаг», «последней в цепочке», «первый перевод». «Последний получатель в цепочке» это о счёте, не сюда.
# «Проверить первой операцию T000806» тоже не подходит: это совет, с чего начать.
PLACE = re.compile(rf"\b({'|'.join(ORDER)})\w*\s+(шаг|звен|в\s+(?:эт\w+\s+)?(?:цепочк|круг|сери|схем|дел))|"
                   r"\b(перв|последн)(?:\w+\s+перевод|(?:ая|яя)\s+операци|(?:ой|ей)\s+операцией)", re.IGNORECASE)
# Номер назвали в прошлом предложении: «Оценка этой операции 100, и она является первым звеном цепочки».
ABOUT_IT = re.compile(r"\bэт(?:а|ой)\s+операци|\bэт(?:от|ого)\s+перевод|"
                      r"\b(?:она|это|(он))\W+(?:(?:является|был[аои]?|стал[аои]?|также|тоже)\W+)*$", re.IGNORECASE)
ENDS = {"перв": c.SOURCE, "последн": c.RECEIVER}  # чья роль в начале и в конце цепочки
ADVICE = re.compile(r"провер|нач[аи]", re.IGNORECASE)
# Слова для check_cause и check_usual.
CAUSE = re.compile(r"из-за|обусловл|потому|так\s+как|основан|поскольку|причин", re.IGNORECASE)
FEW = r"\bмал\w*\s+(?:\w+\s+){0,2}(?:операци|перевод|истори)\w*"
SIGNS = [re.compile(sign, re.IGNORECASE) for sign in (
    r"\bраз\w*\s+(?:выше|больше)|(?:больш|крупн|высок)\w*\s+сумм", rf"{FEW}|истории.*мало", r"\d+\s+дн[яе]", r"чуть\s+ниже",
    r"\bв\s+\d+\s+дел(?:е|ах)\b", r"\bперв\w+\s+отправител|\bисточник")]  # за это счёт мог и не получить баллов
MANY_CASES = re.compile(r"\bв\s+\d+\s+дел(?:е|ах)\b", re.IGNORECASE)
GROUNDS = re.compile(r"перевод|цепочк|круг|сбор|собра|сумм|отправил|получил|вывел|город|ноч|\bдн[яей]", re.IGNORECASE)  # за что дают баллы
USUAL = re.compile(r"\bв\s+(\d+(?:,\d+)?)\s+раз\w*\s+(?:выше|больше)\s+обычн\w*(?:\s+сумм\w*)?\s+"
                   r"(?:в\s+(?:\w+\s+)?файле|для\s+((?:\w+\s+){0,2}(?:сч[её]та|отправителя|владельца)))", re.IGNORECASE)
FEW_A_DAY = re.compile(rf"{FEW}\s+в\s+день(?!\s+перевод)", re.IGNORECASE)
AVERAGE = re.compile(r"\bсредн(?:ее|юю|ей|яя|его|ем|ую)\s+(?:сумм|перевод|значени)|\bв\s+среднем\b", re.IGNORECASE)
# Слова для check_series.
SERIES = re.compile(r"\b(отправил|перев[её]л|получил)\w*\s+(\d+)\s+перевод\w*\s+чуть\s+ниже\s+(\d+)"
                    r"(?:\s*₸)?(?:,?\s+(?:всего|на\s+(?:общую\s+)?сумму)\s+(?:на\s+)?(\d+))?", re.IGNORECASE)
# «5 переводов ночью с суммой чуть ниже» это о всех пяти, а «5 переводов ночью и сумма чуть ниже» о самой операции.
NEAR = re.compile(r"\b(\d+)\s+перевод\w*(?:(?!\sи\s+(?:\w+\s+){0,3}сумма\b)[^,.;:])*?\bчуть\s+ниже\s+"
                  r"(?:круглой\s+границы\s+)?(\d+)", re.IGNORECASE)
GAVE = re.compile(r"\bвывел|\bвывод|\bотправил|\bотправля|\bперев[её]л|\bпереводи", re.IGNORECASE)
FROM_RECEIVER = re.compile(r"\bполучил[^.;]*\bот\s+(?:\w+\s+)?получател", re.IGNORECASE)
RECEIVER_COLLECTED = re.compile(r"\bполучатель\b(?:\s+\w+){0,4}\s+собрал", re.IGNORECASE)
INSTRUCTION = re.compile(r"\bстрок\w+\s+[«\"]", re.IGNORECASE)
PAUSE = re.compile(r"\bчерез(?:\s+\d+\s+(?:минут|час|д(?:ень|ня|ней)\b)\w*)+", re.IGNORECASE)
SPEED = re.compile(r"\bза(?:\s+\d+\s+(?:минут|час|д(?:ень|ня|ней)\b)\w*)+|\d+\s*%", re.IGNORECASE)
SHARE = re.compile(r"\d+% полученного")
MOST = re.compile(r"\bбольше\s+все(?:х|го)\b", re.IGNORECASE)
FROM_MANY = re.compile(r"\b(?:получ|приш|поступ)[^.,;]*?\bот\s+(\d+)\s+(?:разн\w+\s+)?счет", re.IGNORECASE)
SAME = re.compile(r"одинаков", re.IGNORECASE)
SAME_FROM = 0.9  # суммы «почти одинаковые», если меньшая не ниже 90% большей
GOT_SHARE = re.compile(r"\bполучил\w*\s+(?:\w+\s+)?\d+\s*%", re.IGNORECASE)
GOT = re.compile(r"входящ|\bполучил|\bприш[ёел]", re.IGNORECASE)
SENT_ON = re.compile(r"отправ|вывел|вывод|\bуш[ёел]|перев[её]л|исходящ", re.IGNORECASE)
SEVERAL = re.compile(r"\b(?:[2-9]|\d{2,})\s+(?:[^\W\d]+\s+){0,3}перевод", re.IGNORECASE)


@dataclass
class Operation:
    sender: str
    receiver: str
    amount: float
    time: str   # «12:14»
    date: str   # «24.11»
    accounts: set  # отправитель, получатель и все счета того же дела
    reasons: str   # причины тоже относятся к операции: «чуть ниже 50 000 ₸», «вернулись на ACC0188»
    pauses: set    # сколько прошло после прошлого шага дела: «через 27 минут»
    own_places: set  # {"перв"} или {"последн"}, если это первый или последний из всех переводов счёта
    places: set    # место в деле, как в ORDER: {"втор"}, а у последнего из пяти шагов {"пят", "последн"}
    sent_on: bool  # в этом деле отправитель сначала сам получил деньги, то есть переслал их дальше
    line: str      # готовая строка для экрана: что было на самом деле


@dataclass
class Facts:
    """Всё, что модели разрешено знать: текст для неё самой и те же факты в удобном для проверки виде."""
    text: str
    account: str
    reasons: str      # за что счёт получил свою оценку, без строк, за которые баллов нет
    operations: dict  # номер -> Operation
    accounts: set     # все счета из фактов
    risks: dict       # счёт, операция или дело -> (оценка, уровень)
    roles: dict       # счёт -> его роли: общая и в каждом деле
    received: set     # суммы, которые приходили на счёт: по одной, по делам и всего
    sent: set         # суммы, которые уходили со счёта
    top_senders: dict    # кто перевёл счёту больше всех: счёт -> сумма
    top_receivers: dict  # кому счёт отправил больше всего
    sender_counts: set   # от скольких счетов пришли деньги: всего и в каждом деле


def check_answer(text, facts):
    """Список проблем. Пустой список значит, что ответ можно показать."""
    foreign = set(re.findall("[әғқңөұүһі]", text.lower())) - set(facts.text.lower())  # в фактах может быть «Өскемен»
    if foreign or not re.search(f"[{ALPHABET}]", text, re.IGNORECASE):
        return ["нужен ответ по-русски"]
    problems = []
    if len(text) > c.AI_MAX_LETTERS:
        problems.append(f"ответ длиннее {c.AI_MAX_LETTERS} знаков")
    if BLAME.search(text):
        problems.append("нельзя никого обвинять, оправдывать и советовать наказание")
    if not find_names(text, facts.operations) and not NO_ANSWER.fullmatch(text.strip()):
        problems.append("не названа ни одна операция из фактов")
    if "?" in text:
        problems.append("вместо ответа вопрос")
    if NO_ANSWER.search(text) and not NO_ANSWER.fullmatch(text.strip()):
        problems.append("сразу и ответ, и «в данных нет ответа»")
    simple = simplify_numbers(text)
    if NUMBER_WORDS.search(simple):
        problems.append("число написано словами, его нельзя проверить")
    extra = find_extra(text, facts.text)
    if extra:
        problems.append("в фактах нет: " + ", ".join(extra))
    # «Первая операция в цепочке», хотя дело счёта «Под порог»: такой схемы у него нет.
    problems += [f"не пиши «{name}»: такой схемы у счёта нет" for name, words in SCHEME_WORDS.items()
                 if words.search(text) and not words.search(facts.text)]
    mentioned = find_names(simple, facts.risks)
    before = []  # о чём говорили в прошлых предложениях: «Операция T000744 крупная. Её оценка 100»
    ids = []     # какие операции называли последними
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", simple):
        before = find_names(sentence, facts.risks) or before
        ids = find_names(sentence, facts.operations) or ids
        problems += check_risk(sentence, before, facts, mentioned) + check_meaning(sentence, facts)
        problems += check_place(sentence.replace("ё", "е"), ids, facts)
        problems += check_cause(sentence, facts) + check_usual(sentence, ids, facts)
        problems += check_series(sentence, facts)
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
    for token in re.findall(r"\d{1,2}:\d{2}|\d+[.,]\d+|\w+", without_dates(text, keep_year=True)):
        if re.fullmatch(r"\d+([.,]\d+)?", token):
            numbers.add(to_number(token))
        elif re.search(r"\d", token) or not re.fullmatch(f"[{ALPHABET}_]+", token, re.IGNORECASE):
            names.add(token)
    return names, numbers


def read_dates(text):
    """«24 ноября», «24.11.2026» и «2026-11-24» это один и тот же день «24.11»."""
    months = [month.lower() for month in MONTHS]
    found = {f"{int(d)}.{months.index(m.lower()) + 1:02d}" for d, m, _ in DATE_WORDS.findall(text)}
    found |= {f"{int(d)}.{m}" for d, m, _ in DATE_DIGITS.findall(text)}
    return found | {f"{int(d)}.{m}" for _, m, d in DATE_ISO.findall(text)}


def without_dates(text, keep_year=False):
    """Дни и месяцы проверяются как даты, а год как обычное число. Среди сумм года быть не должно."""
    text = DATE_WORDS.sub(r" \3 " if keep_year else " ", text)
    text = DATE_DIGITS.sub(r" \3 " if keep_year else " ", text)
    return DATE_ISO.sub(r" \1 " if keep_year else " ", text)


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

def check_risk(sentence, named, facts, mentioned):
    """Оценка и уровень должны быть у того, о ком речь: named, а если никто не назван, у самого счёта."""
    if not named or re.search(r"\bсч[её]т", sentence, re.IGNORECASE):
        named = [*named, facts.account]
    rest = any_of({facts.account}).sub(" ", sentence)
    rest = any_of(facts.risks).sub(" # ", any_of(facts.operations).sub(" операции ", rest))
    problems = []
    every = EVERY.search(sentence)  # «оба перевода с высоким риском»: значит, у каждого, кто назван в ответе
    group = [x for x in mentioned if every and x in (facts.accounts if every[1] else facts.operations)]
    for match in [*SCORE.finditer(rest), *LEVEL.finditer(rest), *ALARM.finditer(rest)]:
        about_account = is_about_account(rest[:match.end()], facts)
        risks = [facts.risks[name] for name in ([facts.account] if about_account else named)]
        said = next(filter(None, match.groups())).lower()
        if said.isdigit():
            if int(said) not in [score for score, _ in risks]:
                problems.append(f"оценка {said} неверная")
            continue
        enough = any
        if group and not about_account:
            risks, enough = [facts.risks[x] for x in group], all
        clause = CLAUSE.split(rest[:match.start()])[-1] + CLAUSE.split(rest[match.start():])[0]
        denied = bool(NOT.search(clause))  # «признаков риска нет», «не связан с высоким риском»
        alarm = ALARM.fullmatch(match[0])
        if not enough((level != c.LEVEL_LOW if alarm else level.startswith(said)) != denied for _, level in risks):
            problems.append(f"неверный уровень риска «{match[0].strip()}{' нет' if denied else ''}»")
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
    problems += check_sums(moves, ids, facts) + check_comparisons(marked, ids, facts)
    if not ids:
        return problems + check_direction(marked, ids, facts)
    sums = read_sums(any_of([*facts.accounts, *facts.operations]).sub(" ", sentence))
    by_sum = [i for i, t in facts.operations.items()
              if {(t.receiver, "получал", t.amount), (t.sender, "отправлял", t.amount)} & moves]
    # Итог нескольких переводов («всего получил 285 000 ₸») ни к одной операции не относится.
    sums -= {x for who, _, x in moves if who == facts.account} - {facts.operations[i].amount for i in by_sum}
    if MOST.search(sentence):
        sums -= {*facts.top_senders.values(), *facts.top_receivers.values()}
    if SEVERAL.search(sentence):  # «5 переводов (T000689–T000693) на сумму 502 300 ₸»
        sums -= known_totals(facts)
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
        sums = read_sums(middle) - (known_totals(facts) if SEVERAL.search(middle) else set())
        if not any((t.sender, t.receiver) == (sender, receiver) and sums <= {t.amount} for t in known):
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


def known_totals(facts):
    """Суммы из фактов, которых нет ни у одной операции: это итоги нескольких переводов."""
    return {x for x, unit in read_all(facts.text)[3] if unit == "₸"} - {t.amount for t in facts.operations.values()}


def check_comparisons(marked, ids, facts):
    """Сравнения, которые модель любит добавлять от себя. Всё это примеры из настоящих ответов."""
    named, me, problems = [facts.operations[i] for i in ids], facts.account, []
    # «T000808 это самый большой перевод в цепочке»: среди всех операций, а без слова «цепочка» среди таких же.
    if named and LARGEST.search(marked):
        outgoing = named[0].sender == me
        rivals = [t.amount for t in facts.operations.values()
                  if IN_CASE.search(marked) or (t.sender if outgoing else t.receiver) == me]
        if max(t.amount for t in named) < max(rivals, default=0):
            problems.append("самый большой перевод другой")
    # «Больше всех перевёл ACC0108», «больше всего отправил на ACC0060».
    if MOST.search(marked):
        receivers = {a or b for a, b in RECEIVER.findall(marked)} - {me}
        others = set(re.findall(MARK, marked)) - {me} - receivers
        me_first = re.search(rf"<{me}>\s+{SENT}\s+больше\s+всех", marked, re.IGNORECASE)  # а спрашивали, кто ему
        if me_first or receivers - set(facts.top_receivers) or others - set(facts.top_senders):
            problems.append("больше всех перевёл или получил другой счёт")
    # «Получил 273 600 ₸ от 11 счетов», хотя их собрал с 11 счетов другой счёт, а сюда пришёл один перевод.
    for match in FROM_MANY.finditer(marked):
        before = re.findall(MARK, marked[:match.start()])
        if (not before or before[-1] == me) and int(match[1]) not in facts.sender_counts:
            problems.append(f"деньги пришли не от {match[1]} счетов, а от {max(facts.sender_counts)}")
    # «16 переводов почти на одинаковые суммы» и «каждый чуть ниже 200 000 ₸», хотя там от 141 000 до 412 000 ₸.
    compared = [t for t in (named if len(named) > 2 else facts.operations.values()) if me in (t.sender, t.receiver)]
    sums = [t.amount for t in compared]
    if SAME.search(marked) and sums and min(sums) < SAME_FROM * max(sums):
        problems.append("суммы переводов не одинаковые")
    if EVERY.search(marked) and "чуть ниже" in marked and not all("чуть ниже" in t.reasons for t in compared):
        problems.append("чуть ниже круглой границы не все суммы")
    # «Через 13 минут он отправил дальше (T000748)», хотя 13 минут прошло перед другим шагом.
    known = {x for t in named for pause in t.pauses for x in read_measures(pause)}
    speed = {x for t in named for x in read_measures(t.reasons)}  # «за 27 минут дальше ушло 96% денег»
    known |= speed if "дальше" in marked else set()
    for pause in PAUSE.findall(marked):
        if named and not read_measures(pause) <= known:
            problems.append(f"{pause.strip()}: у {', '.join(ids)} другое время после прошлого шага")
    # «За 27 минут дальше ушло 96% (T000749)», хотя это сказано про T000744.
    speed |= read_measures(facts.reasons) | {x for share in SHARE.findall(facts.text) for x in read_measures(share)}
    for said in SPEED.findall(marked):
        if named and not read_measures(said) <= speed:
            problems.append(f"{said.strip()}: в фактах это не про {', '.join(ids)}")
    # «Деньги ушли дальше через минуту (T000213)», хотя это другой перевод чужой ночной серии.
    if named and "дальше" in marked and not any(
            t.sent_on for t in facts.operations.values() if t in named or t.sender == me):
        problems.append(f"{', '.join(ids)}: это не те же деньги, дальше их не отправляли")
    # «T000806 это входящий перевод, 97% полученного»: проценты в фактах только про деньги, отправленные дальше.
    came = GOT.search(marked) or named and all(t.receiver == me for t in named)
    if "%" in marked and (GOT_SHARE.search(marked) or came and not SENT_ON.search(marked)):
        problems.append("не пиши про проценты: это доля денег, которые ушли дальше, а не пришли")
    return problems


def check_place(sentence, ids, facts):
    """«T000744 это первый перевод в цепочке», хотя он второй. Без слова «цепочка» считаем все переводы счёта."""
    problems, here = [], find_names(sentence, facts.operations)
    for match in PLACE.finditer(sentence):
        word, in_case = (match[1] or match[3]).lower(), match[2] or IN_CASE.search(sentence)
        places = set().union(*(facts.operations[i].places if in_case else facts.operations[i].own_places for i in ids))
        if not here:  # номера в предложении нет: проверяем, только если речь о той же операции
            about = in_case and ABOUT_IT.search(sentence[:match.start()])
            if not about or about[1] and ENDS.get(word) in facts.roles[facts.account]:  # «он» может быть и счётом
                continue
        if ids and (in_case or not ADVICE.search(sentence)) and word not in places:
            problems.append(f"{', '.join(ids)}: это не {ORDER[word]} {'шаг дела' if in_case else 'перевод счёта'}")
    return problems


def check_cause(sentence, facts):
    """«Оценка 90 из-за суммы в 44 раза выше обычной», хотя счёт получил её за место в цепочке, а сумма это про операцию."""
    score = rf"(?:оценк|оцен[её]н)\w*\D{{0,40}}?\b{facts.risks[facts.account][0]}\b|\bосновн\w+\s+причин"
    cause = CAUSE.search(sentence)
    if not cause or not re.search(score, sentence, re.IGNORECASE):
        return []
    before = sentence[:cause.start()]
    if "операци" in before.lower() or find_names(before, facts.operations):
        return []  # это про оценку операции
    wrong = [sign for sign in SIGNS if sign.search(sentence, cause.start()) and not sign.search(facts.reasons)]
    if wrong:
        return [f"причина оценки счёта другая: {facts.reasons}"]
    # «Оценка 85, потому что есть сразу в 2 делах, за это +5»: остальные 80 баллов не объяснены.
    only_cases = MANY_CASES.search(sentence, cause.start()) and not GROUNDS.search(sentence, cause.start())
    return [f"названа только прибавка за дела, а главная причина другая: {facts.reasons}"] if only_cases else []


def check_usual(sentence, ids, facts):
    """Сумму сравнивают либо со всем файлом, либо с другими переводами отправителя. Путать их нельзя."""
    problems = []
    for ratio, who in USUAL.findall(sentence):
        same = {i: base for i, t in facts.operations.items() for x, base in USUAL.findall(t.reasons) if x == ratio}
        known = [i for i in ids if i in same] or same
        fits = [i for i in known if bool(same[i]) == bool(who) and (
            not who or "отправител" in who.lower() or facts.operations[i].sender == facts.account)]
        if known and not fits:
            right = "для отправителя" if any(same[i] for i in known) else "в этом файле"
            problems.append(f"сумма в {times(to_number(ratio))} выше обычной {right}")
    if FEW_A_DAY.search(sentence):
        problems.append("в фактах нет «мало операций в день», там мало истории у отправителя")
    if AVERAGE.search(sentence):  # среднее в файле в 5 раз больше обычной суммы
        problems.append("в фактах сумма сравнивается с обычной, а не со средней")
    return problems


def check_series(sentence, facts):
    """«Отправил 5 переводов чуть ниже 100 000», хотя счёт их получил. И от кого пришли деньги."""
    problems = []
    own = {read_series(found) for found in SERIES.finditer(simplify_numbers(facts.reasons))}
    for found in SERIES.finditer(sentence):
        sent, how_many, limit, total = read_series(found)
        about = find_names(sentence[:found.start()], facts.accounts) or [facts.account]
        if about[-1] != facts.account or not own:
            continue  # это о другом счёте
        if not any((sent, how_many, limit) == real[:3] and total in (None, real[3]) for real in own):
            problems.append(f"серия переводов описана неверно: {facts.reasons}")
        elif not sent:
            senders = {t.sender for t in facts.operations.values()
                       if t.receiver == facts.account and limit * 0.9 <= t.amount < limit}
            name = any_of(facts.accounts).pattern
            listed = re.search(rf"\bот\s+(?:сч[её]т\w+\s+)?((?:{name}(?:\s*,\s*|\s+и\s+)?)+)", sentence[found.end():])
            if listed and set(find_names(listed[1], facts.accounts)) - senders:
                problems.append(f"эти переводы пришли только от {', '.join(sorted(senders))}")
    # «5 переводов ночью с суммой чуть ниже 100 000», хотя такая сумма только у одного из них.
    near = {found.groups() for found in NEAR.finditer(simplify_numbers(facts.text))}
    if any(found.groups() not in near for found in NEAR.finditer(sentence)):
        problems.append("чуть ниже круглой границы не все эти переводы")
    # «Получатель собрал и сразу выводит деньги», хотя вывел их сборщик, а с этого счёта ничего не уходило.
    cause = CAUSE.search(sentence)
    if cause and not any(facts.sent) and "сборщик" not in sentence.lower() and "оценк" in sentence.lower():
        said = sentence[cause.start():]
        if GAVE.search(said) and not set(find_names(said, facts.accounts)) - {facts.account}:
            problems.append("с этого счёта деньги не уходили")
    if FROM_RECEIVER.search(sentence):
        problems.append("деньги приходят от отправителя, а не от получателя")
    if RECEIVER_COLLECTED.search(sentence):
        problems.append("деньги собрал сборщик, а не получатель")
    if INSTRUCTION.search(sentence):
        problems.append("человек не видит фактов, не ссылайся на их строки")
    return problems


def read_series(found):
    """(отправил ли, сколько переводов, под какой границей, на какую сумму)"""
    return (not found[1].lower().startswith("получ"), int(found[2]), to_number(found[3]),
            to_number(found[4]) if found[4] else None)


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
