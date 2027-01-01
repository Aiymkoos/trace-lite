"""Убирает личные данные из текста, прежде чем его увидит модель.

Телефон, почта, ИИН, карта и IBAN узнаются по виду. Имя по виду до конца не узнать: редкое имя с маленькой буквы
похоже на обычное слово. Поэтому прячем с запасом, но обещать, что найдём каждое имя, нельзя. Об этом написано
в README и рядом с полем вопроса.
Номера счетов и операций (ACC0148, T000743) остаются: в них цифры стоят сразу после букв.
"""
import re
import unicodedata

from ..words import without_invisible
from .questions import PERSON, SMALL_WORDS, WORD_STARTS

HIDDEN = "***"   # слова «имя» и «телефон» подсказали бы модели не ту тему

# ---------- То, что видно по форме ----------

GAP = r"[\s().\-–]{0,3}"   # «8 (777) 123-45-67»
DOCUMENT = r"тел(?:ефон\w*)?|звон\w*|whats\s?app|ва[тц]сап\w*|паспорт\w*|удостоверени\w*|иин|жсн"
SHAPES = re.compile("|".join(f"(?P<{kind}>{shape})" for kind, shape in {
    "почта": r"[\w.+%-]+\s?@\s?[\w-]+(?:\.[\w-]+)+",
    "ник": r"(?<!\w)@\w{3,}",
    "IBAN": r"\bKZ\s?\d{2}(?:\s?[A-Z0-9]){16}\b",
    "дата": r"(?<!\d)(?:\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2})(?!\d)",   # дату оставляем
    "карта": r"(?<!\w)\d{4}[\s*xх•·-]{4,}\d{4}(?!\w)",                               # 4400 **** **** 1234
    "документ": rf"\b(?:{DOCUMENT})\b\D{{0,15}}?\d(?:{GAP}\d){{4,}}",                # после слова «телефон» хватит 5 цифр
    "номер": rf"(?<!\w)\+?\d(?:{GAP}\d){{9,}}(?!\w)",
}.items()), re.IGNORECASE)


def kind_of_number(digits):
    return "телефон" if len(digits) < 12 else "ИИН" if len(digits) == 12 else "номер карты"


# ---------- Имена ----------

# Частые имена. Эти слова больше почти ничего не значат, поэтому ищем их и с маленькой буквы.
NAMES = """
абылай абай адил азамат азат аида айбек айгерим айгерім айгуль айгүл айдана айдос айжан айнур айнұр айсулу айша айым айшабибі
акерке ақерке аканат акмарал ақмарал алибек алина алихан әлихан алия әлия алмас алтынай амина амир әмір анар анара ануар
аружан асель әсел асем әсем асет асхат асылбек аян әлішер алишер багдат бауыржан бауржан бекзат берик берік ботагоз ботагөз
гаухар гульмира гүлмира гульназ гүлназ гульнара гүлнара дамир данияр динара диас динмухамед досжан ерасыл ерболат ербол ержан
ерлан ернар ернур ерсултан есет жанар жангүл жандос жанел жанерке жанна жансая жаслан жасұлан жасулан зарина зере ильяс
индира инкар қайрат кайрат камила камиля карлыгаш қарлығаш куаныш қуаныш құралай куралай лаура ляззат ләззат мадина мадияр
мади мәди марат мейрам меруерт мирас мұрат мурат мұхтар мухтар назерке назира назым нұрбол нурбол нургуль нұргүл нұржан
нуржан нурлан нұрлан нұрсұлтан нурсултан олжас перизат райымбек рамазан ренат рустам рүстем сабина сабыр самат санжар сания
сауле саян серик серік толеген төлеген тоқтар ұлжан ұлпан шынгыс шыңғыс эльмира
айару айсана акбота ақбота ансар арсен артур аягоз аяулым бейбарыс гани ғани дастан даулет дәулет елдар ельдар ермек ернат
жомарт зухра камшат куандык қуандық лейла медет молдир мөлдір нурай нұрай нурали нургали нұрғали нурасыл расул рауан рахат сакен
сәкен салима сымбат талгат талғат тамерлан томирис фариза фатима чингиз шолпан эльдар
александр алексей анастасия анатолий андрей анна антон артем богдан борис вадим валентин валентина валерий василий виктор
виталий владимир владислав вячеслав галина геннадий георгий григорий дарья денис диана дмитрий евгений евгения екатерина
елена елизавета иван игорь илья ирина кирилл константин ксения лариса леонид лилия людмила маргарита марина мария матвей
михаил наталия наталья никита николай оксана олег ольга павел павл петр полина руслан светлана семен сергей софия софья
станислав степан тамара татьяна тимур ульяна федор эдуард юлия юрий яна ярослав
""".split()
# Эти имена бывают и обычными словами: «канат», «даны», «вера». Верим им только с большой буквы.
CAPITAL_NAMES = """
айдар алма алтын али арай арман асыл ая бақыт бахыт батыр болат валя вера вова гена гүл дана дархан даша дәурен даурен дима
дос думан жанат женя жулдыз жұлдыз инна ислам канат қанат катя коля кристина лена лев любовь майя маша мерей
мира миша надежда настя оля паша петя рая роза роман света сәуле слава султан салтанат таня темір темир толқын толя улан ұлан
шынар виктория
""".split()
# Окончания: русские падежи и казахские септіктер.
CASES = (r"(?:[аяуюыиейь]|ом|ем|ой|ей|ью|ым|ую|ого|ому|[ндт][ыі]ң?|[ғгқк][ае]|[дтн][ае]н?|[мбп]ен)")


def any_form(names):
    """Имя в любом падеже: «Айгерим», «Ивану», «Марины», «Ерланның»."""
    whole = {name for name in names if name[-1] not in "аяйь"}
    cut = {name[:-1] for name in names if name[-1] in "аяйь"}   # «Анна» без окончания уже не имя
    return re.compile(f"(?:{'|'.join(whole)}){CASES}?|(?:{'|'.join(cut)}){CASES}")


KNOWN_NAME, CAPITAL_NAME = any_form(NAMES), any_form(CAPITAL_NAMES)
# «Иванович», «Армановна», «Серікұлы» и казахские имена, которых нет в списке: «Есенбек», «Балнұр».
NAME_LIKE = re.compile(
    rf"\w{{2,}}(?:[ое]вич|[ое]вн|ұлы|қызы|кызы|(?<!уз)бек|жан|гүл|гул|нұр|нур|хан|сұлтан|султан){CASES}?|"
    rf"\w{{4,}}бай{CASES}?|[a-z]{{3,}}(?:ov|ev|bek|zhan|uly|kyzy|ovich|ovna)a?")
SURNAME = re.compile(r"\w{2,}[ое]в(?:[ауеы]|ым|ом|ой|ых)?")                                # Иванов, Сериковой
RARE_SURNAME = re.compile(r"\w{2,}(?:[иы]н(?:[ауеы]|ым|ом|ой|ых)?|ск(?:ий|ая|ого|ой|ому|им|ую)|енко|улы|юк|ян)")
# Обычные слова, похожие на фамилию: «снова», «клиентов», «магазин».
NOT_SURNAME = re.compile(
    r"(?:снова|слов|основ|голов|готов|здоров|услов|перв|нов|каков|таков|один|магазин|причин|машин|половин|середин|наличн|"
    r"клиент|банк|процент|признак|контрагент|документ|доллар|месяц|партнер|город|факт|час|раз|случа|взнос|долг|платеж|"
    r"миллион|рубл|тенг|адрес|аккаунт|кошельк|способ|вопрос|ответ|отчет|лист|лимит|порог|посредник|сборщик|источник|"
    r"вариант|момент|период|мошен|преступ)\w*")

# С большой буквы в середине вопроса пишут имена, города и названия.
NOT_NAME = re.compile("(?:" + "|".join("""
астан алмат караганд қарағанд шымкент актоб ақтөбе атырау уральск орал костана қостанай павлодар тараз кызылорд қызылорд актау
ақтау семе усть каменогорск өскемен туркестан түркістан экибастуз темиртау талдыкорган кокшетау көкшетау петропавл жезказган
москв казахстан қазақстан росси kaspi каспи halyk халык халық jusan forte bcc сбер freedom visa mastercard bank trace lite
csv pdf atm web mobile api ai ии acc цепочк сборщик звен связно
""".split()) + r")\w*")
COMMAND = re.compile(r"\w+(?:[ьий]|те|л|ла|ли|ло)")   # «Проверь Иванова»: «проверь» не имя
CALLED = re.compile(r"зовут|им(?:я|ени|енем)|фамили\w*|фио|ип|аты|тегі|есімі")


def ordinary(word):
    """Слово, которое программа знает: «почему», «переводов», «клиентов»."""
    return word in SMALL_WORDS or any(known.match(word) for known in (WORD_STARTS, PERSON, NOT_SURNAME, NOT_NAME))


def find_names(text):
    """Отрезки текста [(начало, конец)], похожие на имена."""
    # Слова с цифрами (ACC0148) пропускаем. «Ё» и «е» в именах пишут как попало, поэтому считаем их одной буквой.
    words = [word for word in re.finditer(r"\w+", text) if not re.search(r"[\d_]", word[0])]
    plain = [word[0].lower().replace("ё", "е") for word in words]
    shouting = not any(letter.islower() for letter in text)   # всё большими буквами: размер буквы ничего не значит
    capital = [word[0][0].isupper() and not shouting for word in words]
    first = [re.search(r"(?:^|[.!?\n])[\s«\"(—–-]*$", text[:word.start()]) is not None for word in words]

    def alone(i):
        """Похоже ли слово на имя само по себе."""
        word = plain[i]
        if KNOWN_NAME.fullmatch(word) or NAME_LIKE.fullmatch(word) or capital[i] and CAPITAL_NAME.fullmatch(word):
            return True
        if capital[i] and not first[i]:
            return len(word) > 1 and word not in SMALL_WORDS and not NOT_NAME.fullmatch(word)
        return bool(SURNAME.fullmatch(word) or capital[i] and RARE_SURNAME.fullmatch(word)) and not ordinary(word)

    def beside_a_name(i):
        """Рядом с именем и само похоже на его часть: «марина пушкина», «Балжан Серикова», «Иванов И.»."""
        word = plain[i]
        neighbours = [k for k in (i - 1, i + 1) if 0 <= k < len(words) and touch(text, words[min(i, k)], words[max(i, k)])]
        if i - 1 in neighbours and CALLED.fullmatch(plain[i - 1]):   # «его зовут балжан»
            return len(word) > 2 and not ordinary(word)
        if not any(sure[k] for k in neighbours):
            return False
        if len(word) == 1:
            return capital[i] and text[words[i].end():].startswith(".")
        return not ordinary(word) and bool(RARE_SURNAME.fullmatch(word) or capital[i] and not COMMAND.fullmatch(word))

    sure = [alone(i) for i in range(len(words))]
    for i in [*range(len(words)), *reversed(range(len(words)))]:   # «Иванов И. И.» и «И. И. Иванов»
        sure[i] = sure[i] or beside_a_name(i)
    return [word.span() for word, name in zip(words, sure) if name]


def touch(text, left, right):
    """Между словами только пробел или точка."""
    return re.fullmatch(r"[\s.]{1,3}", text[left.end():right.start()]) is not None


# ---------- Готовые функции ----------

def hide_personal(text):
    """Возвращает текст без личных данных и список того, что скрыли: ["имя", "телефон"]."""
    text = without_invisible(unicodedata.normalize("NFKC", text))
    kinds = []

    def hide(match):
        kind = match.lastgroup
        if kind == "дата":
            return match[0]
        digits = re.sub(r"\D", "", match[0])
        if kind == "номер" or kind == "документ" and len(digits) >= 10:
            kind = kind_of_number(digits)
        kinds.append({"карта": "номер карты", "документ": "номер"}.get(kind, kind))
        return HIDDEN

    text = SHAPES.sub(hide, text)
    names = find_names(text)
    for start, end in reversed(names):
        text = text[:start] + HIDDEN + text[end:]
    mask = re.escape(HIDDEN)
    text = re.sub(rf"{mask}(?:[\s.]*{mask})+", HIDDEN, text)   # имя и фамилия: одна пометка
    return text, list(dict.fromkeys(["имя"] * bool(names) + kinds))


class Pseudonyms:
    """Временные номера вместо счетов, которые в файле названы телефоном, картой или именем человека.

    Модель видит ACCX1, а в её ответ возвращаем настоящий номер.
    """

    def __init__(self, accounts):
        personal = sorted((name for name in accounts if hide_personal(name)[1]), key=lambda name: (-len(name), name))
        self.short = {name: f"ACCX{number}" for number, name in enumerate(personal, start=1)}

    def hide(self, text):
        for name, short in self.short.items():
            text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", short, text)
        return text

    def show(self, text):
        real = {short: name for name, short in self.short.items()}
        return re.sub(r"\bACCX\d+\b", lambda found: real.get(found[0].upper(), found[0]), text, flags=re.IGNORECASE)
