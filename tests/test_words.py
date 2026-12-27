import pytest

from tracelite.words import count, money, number, times


@pytest.mark.parametrize("n, text", [
    (1, "1 счёт"), (2, "2 счета"), (5, "5 счетов"), (11, "11 счетов"),
    (21, "21 счёт"), (22, "22 счета"), (112, "112 счетов"), (0, "0 счетов")])
def test_endings(n, text):
    assert count(n, "счёт", "счета", "счетов") == text


def test_numbers():
    assert money(476_000) == "476 000 ₸" and number(1234.5) == "1 234,50"
    assert times(2.44) == "2,4 раза" and times(22.3) == "22 раза" and times(12) == "12 раз"
    assert times(5.0) == "5 раз"
