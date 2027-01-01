"""Личные данные не должны доходить до модели. Все имена, телефоны и номера здесь выдуманы."""
import json
import re
import time
from pathlib import Path

import pytest

from tracelite.api import READY_QUESTIONS, analyse, ask, explain
from tracelite.bonus.assistant import ModelError
from tracelite.bonus.personal import HIDDEN, Pseudonyms, hide_personal
from tracelite.bonus.topics import TOPICS

ACCOUNT = "ACC0162"


@pytest.mark.parametrize("text, secrets, kind", [
    ("Почему Айгерим Серикова получила столько денег?", ["Айгерим", "Серикова"], "имя"),
    ("Иванов Иван Иванович куда перевёл?", ["Иван"], "имя"),
    ("Расскажи про Иванова И.И.", ["Иванова", "И.И"], "имя"),
    ("почему иванов перевёл столько", ["иванов"], "имя"),
    ("ПОЧЕМУ ИВАНОВ ПЕРЕВЁЛ ДЕНЬГИ", ["ИВАНОВ"], "имя"),
    ("куда айгерим отправила деньги", ["айгерим"], "имя"),
    ("его зовут балжан, что он делал", ["балжан"], "имя"),
    ("Балжан Серікұлы кому аударды?", ["Балжан", "Серікұлы"], "имя"),
    ("Ерланның ақшасы қайда кетті?", ["Ерлан"], "имя"),
    ("что с сериком ахметовым", ["сериком", "ахметовым"], "имя"),
    ("Звонила Алёна Артёмовна", ["Алёна", "Артёмовна"], "имя"),
    ("Ivan Petrov sent money?", ["Ivan", "Petrov"], "имя"),
    ("+7 (777) 123-45-67 это чей?", ["777", "45-67"], "телефон"),
    ("Человек с номером 87771234567 кто?", ["87771234567"], "телефон"),
    ("８７７７１２３４５６７ кто это", ["777", "７７７"], "телефон"),
    ("8777\u00ad1234567 кто это", ["1234567"], "телефон"),
    ("телефон 54-32-10", ["54-32"], "номер"),
    ("почта ivan.petrov@mail.ru", ["ivan", "mail.ru"], "почта"),
    ("пиши в @aigerim_s", ["aigerim"], "ник"),
    ("иин 990101300123 проверь", ["990101300123"], "ИИН"),
    ("990101 300123 кто это", ["300123"], "ИИН"),
    ("карта 4400 4301 1234 5678", ["4400", "5678"], "номер карты"),
    ("4400-4301-1234-5678 куда", ["4301"], "номер карты"),
    ("карта 4400 **** **** 5678", ["4400", "5678"], "номер карты"),
    ("KZ86125KZT5004100100 это счёт", ["KZ86", "4100100"], "IBAN"),
    # Дальше то, что нашла жёсткая проверка: раньше всё это доходило до модели.
    ("8/777/123/45/67", ["777"], "телефон"), ("8_777_123_45_67", ["777"], "телефон"),
    ("8*777*123*45*67", ["777"], "телефон"), ("7 777 123-45-67 кто", ["777"], "телефон"),
    ("номер7082372594", ["708"], "телефон"), ("ACC7082372594", ["708"], "телефон"),
    ("4400,4301,2345,6789", ["4400", "6789"], "номер карты"), ("990 101 300 123 кто", ["101"], "ИИН"),
    ("aiym собака gmail точка com", ["aiym", "gmail"], "почта"), ("aiym at gmail dot com", ["aiym", "gmail"], "почта"),
    ("восемь семьсот семьдесят семь сто двадцать три сорок пять", ["семьсот", "сорок"], "номер словами"),
    ("сегіз жеті жеті жеті бір екі үш", ["жеті"], "номер словами"),
    ("что делал нурдаулет", ["нурдаулет"], "имя"), ("Тлеуберді қайда?", ["Тлеуберді"], "имя"),
    ("Ким кто такой?", ["Ким"], "имя"), ("Это Ли?", ["Ли"], "имя"), ("Aigerim sent money", ["Aigerim"], "имя"),
    ("куда yerlan отправил", ["yerlan"], "имя"), ("гражданина нурдаулета", ["нурдаулет"], "имя"),
    ("спроси у кузнецова", ["кузнецова"], "имя"), ("сапаргалиевой где", ["сапаргалиев"], "имя"),
    ("жұмағалиев", ["жұма"], "имя"), ("счёт ибрагимова", ["ибрагим"], "имя"), ("Семенов где?", ["Семенов"], "имя"),
    ("что с новиковым", ["новиков"], "имя"), ("кольцова кто", ["кольцов"], "имя"),
    ("8 777 123 четыре пять шесть семь", ["777", "пять"], "номер"),
    ("восемь семь семь семь 123 45 67", ["семь", "45"], "номер"),
])
def test_personal_data_is_hidden(text, secrets, kind):
    safe, kinds = hide_personal(text)
    assert not [secret for secret in secrets if secret.lower() in safe.lower()], safe
    assert HIDDEN in safe and kind in kinds


@pytest.mark.parametrize("text", [
    "Куда перевёл ACC0148 24.11.2026 12:14?", "Что с T000743 на 476 000 ₸ за 24.11.2026?",
    "сумма 12 345 678 ₸ откуда", "D05 что за дело", "Почему Астана и Шымкент за 20 минут?", "Это Kaspi?",
    "Почему у acc0162 оценка 90 из 100?", "Мақсаты не?", "сколько всего переводов у клиентов банка",
    "ПОЧЕМУ ТАКАЯ ОЦЕНКА?", "Снова ночью?", "Сколько выводов было?", "Доходов много?", "налогов и кредитов нет?",
    "А он Отправил деньги кому?", "сумма 1 000 000 000 откуда", "464 900, 444 100, 426 000 куда ушли",
    "за 24.11 464 900 было", "с 12:14 по 13:13 24.11.2026", "Он два раза перевёл?", "200 000 два раза",
    "сколько финансовых операций у него", "какие торговые счета", "много ли теневых доходов", "что с Посредником в деле",
    "сколько у него друзей и родственников", "нет ли налоговых долгов", "А Источник кто?", "снова тот же банкомат",
    "сколько заводов и складов среди клиентов",
])
def test_ordinary_text_is_not_touched(text):
    assert hide_personal(text) == (text, [])


@pytest.mark.parametrize("text", ["что делала загира", "где john smith", "Мақсат қайда аударды?"])
def test_names_that_are_still_missed(text):
    """Честное ограничение из README. Если имя начнёт находиться, примеры там надо поменять."""
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    assert text in " ".join(readme.split()) and hide_personal(text) == (text, [])


def test_questions_we_already_know_are_not_touched():
    """Примеры тем, готовые вопросы и все записанные вопросы к модели должны дойти до неё без изменений."""
    records = json.loads((Path(__file__).parent / "real_answers.json").read_text(encoding="utf-8"))
    questions = {*READY_QUESTIONS, *(row["question"] for row in records if row["question"])}
    questions |= {text for about, _ in TOPICS.values() for text in re.findall("«([^»]+)»", about)}
    assert len(questions) > 60
    assert not {text: hide_personal(text) for text in questions if hide_personal(text)[1]}


class Model:
    """Вместо настоящей модели: запоминает всё, что ей прислали."""

    def __init__(self, reply):
        self.reply, self.seen = reply, ""

    def __call__(self, messages):
        self.seen += "\n".join(message["content"] for message in messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_model_gets_the_question_without_personal_data(main_analysis):
    model = Model("другое")
    answer = ask(main_analysis, ACCOUNT, "Чем живёт Айгерим Серикова, 8 777 123 45 67?", model)
    assert "Чем живёт ***" in model.seen
    assert not [secret for secret in ("Айгерим", "Серикова", "777", "45 67") if secret in model.seen]
    assert answer.note == "Тема вопроса: другое. До отправки в ИИ скрыто: имя, телефон."


def test_note_is_there_when_the_model_is_off(main_analysis):
    answer = ask(main_analysis, ACCOUNT, "Чем живёт Айгерим?", Model(ModelError("ИИ не запущен.")))
    assert answer.note == "ИИ не запущен. До отправки в ИИ скрыто: имя."


def test_phone_cut_by_the_length_limit_does_not_leak(main_analysis):
    """Вопрос обрезается до 500 знаков. Если резать раньше, чем прятать, от телефона останется «8777123»."""
    model = Model("другое")
    ask(main_analysis, ACCOUNT, "погода " * 70 + "и 87771234567", model)
    assert "погода" in model.seen and "8777" not in model.seen


def test_account_named_like_a_person_or_a_phone(main_df):
    """В чужом файле счёт может быть назван телефоном или именем. Модель видит ACCX1, человек видит свой счёт."""
    new = {"ACC0162": "87771234567", "ACC0218": "Иванов Иван"}
    df = main_df.assign(**{side: main_df[side].replace(new) for side in ("sender_account", "receiver_account")})
    model = Model("Счёт ACCX1 проверьте первым.")
    answer = explain(analyse(df), "87771234567", model)
    assert "ACCX" in model.seen
    assert "87771234567" not in model.seen and "Иванов" not in model.seen
    assert "ACCX" not in answer.text + answer.note


@pytest.mark.parametrize("piece", ["погода ", "1 ", "а", "Иванов ", "8777 ", "один ", "a@"])
def test_long_question_is_quick(piece):
    """Раньше 20 000 знаков проверялись 8 секунд: для каждого слова текст читали с начала."""
    started = time.perf_counter()
    hide_personal((piece * 20_000)[:20_000])
    assert time.perf_counter() - started < 1


def test_number_on_the_border_of_a_long_question_is_not_cut():
    for shift in range(15):
        safe, _ = hide_personal("погода " * 712 + "я" * shift + " 87771234567 кто")
        assert "877" not in safe


def test_pseudonyms_come_back():
    secret = Pseudonyms(["ACC0001", "87771234567", "Иванов Иван"])
    hidden = secret.hide("87771234567 отправил на Иванов Иван и ACC0001")
    assert hidden == "ACCX1 отправил на ACCX2 и ACC0001" or hidden == "ACCX2 отправил на ACCX1 и ACC0001"
    assert secret.show(hidden.lower().replace("acc0001", "ACC0001")) == "87771234567 отправил на Иванов Иван и ACC0001"
