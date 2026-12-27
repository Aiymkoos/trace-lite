"""Скрипт, который считает числа точности для README. Все 60 наборов идут полминуты, тут хватает двух."""
import pytest
from check_random_sets import Background, measure


@pytest.fixture(scope="module")
def base():
    return Background()


def test_easy_sets_are_almost_all_found(base):
    found, planted, alarms = measure(base, 0, sets=2)
    assert found / planted > 0.98 and found / alarms > 0.95


def test_hard_sets_are_harder(base):
    easy, hard = measure(base, 0, sets=2), measure(base, 1, sets=2)
    assert hard[0] / hard[1] < easy[0] / easy[1]
    assert measure(base, 1, sets=2) == hard  # тот же номер набора даёт те же числа
