"""Числа на файле организаторов. Если тест упал, сначала ищем причину, а не правим число."""
from collections import Counter

import pandas as pd
from conftest import DATA, ROOT

from tracelite.api import load_csv


def test_summary():
    summary = load_csv(DATA / "transactions.csv").summary
    assert (summary["transactions"], summary["accounts"], summary["total"]) == (1000, 205, 52_570_190)


def test_all_scores_match_reference(main_analysis):
    expected = pd.read_csv(ROOT / "tests" / "expected_scores.csv", encoding="utf-8")
    actual = main_analysis.tx[["transaction_id", "risk_score"]].reset_index(drop=True)
    pd.testing.assert_frame_equal(actual, expected, check_dtype=False)


def test_levels(main_analysis):
    assert Counter(main_analysis.tx["risk_level"]) == {"высокий": 102, "средний": 3, "низкий": 895}
    assert Counter(main_analysis.accounts["level"]) == {"высокий": 56, "средний": 28, "низкий": 121}
    medium = main_analysis.tx[main_analysis.tx["risk_level"] == "средний"]
    assert dict(zip(medium["transaction_id"], medium["risk_score"])) == {
        "T000277": 45, "T000357": 45, "T000868": 45}


def test_cases(main_analysis):
    cases = main_analysis.cases
    assert len(cases) == 27 and len(main_analysis.shops) == 14
    assert Counter(case["kind"] for case in cases) == {
        "Цепочка": 6, "Круг": 2, "Сборщик": 2, "Под порог": 3,
        "Ночная серия": 3, "Два города": 4, "Необычная сумма": 7}
    operations = Counter()
    for case in cases:
        operations[case["kind"]] += len(case["tx_ids"])
    assert operations == {
        "Цепочка": 29, "Круг": 7, "Сборщик": 24, "Под порог": 16,
        "Ночная серия": 15, "Два города": 4, "Необычная сумма": 7}


def test_cases_order_and_steps(main_analysis):
    cases = main_analysis.cases
    order = [(-case["score"], -case["total"]) for case in cases]
    assert order == sorted(order)
    assert len({case["id"] for case in cases}) == 27
    for case in cases:
        times = [step["time"] for step in case["steps"]]
        assert times == sorted(times)
        assert (case["started_at"], case["finished_at"]) == (times[0], times[-1])
        assert set(case["roles"]) == set(case["accounts"])


def test_title_from_the_plan(main_analysis):
    titles = [case["title"] for case in main_analysis.cases]
    assert "Цепочка от 24 ноября: 476 000 ₸ через 4 посредников" in titles


def test_case_ids_in_tx_agree_with_cases(main_analysis):
    from_cases = {(tx_id, case["id"]) for case in main_analysis.cases for tx_id in case["tx_ids"]}
    tx = main_analysis.tx
    from_tx = {(i, case_id) for i, ids in zip(tx["transaction_id"], tx["case_ids"]) for case_id in ids}
    assert from_cases == from_tx


def test_traps_stay_calm(main_df, main_analysis):
    """Зарплата, подарок и покупки похожи на схемы, но выше 69 не поднимаются."""
    tx = main_analysis.tx
    salary = tx[tx["sender_account"].isin(["ACC0033", "ACC0056", "ACC0094"])]
    gift = tx[(tx["receiver_account"] == "ACC0058") & (tx["amount"] == 5000)]
    purchases = tx[tx["transaction_id"].isin(["T000277", "T000357", "T000868"])]
    assert (len(salary), len(gift), len(purchases)) == (48, 13, 3)
    assert max(t["risk_score"].max() for t in (salary, gift, purchases)) <= 69


def test_safe_notes_explain_exactly_the_traps(main_analysis):
    found = Counter()
    for note in main_analysis.safe_notes:
        found[note["kind"]] += len(note["tx_ids"])
    assert found == {"Зарплата": 48, "Сбор на подарок": 13, "Крупная покупка": 3}


def test_connectors(main_analysis):
    connectors = main_analysis.connectors
    assert len(connectors) == 14
    assert connectors[0]["account"] == "ACC0188" and connectors[0]["count"] == 3
    assert len(connectors[0]["case_ids"]) == 3


def test_results_file(tmp_path, main_analysis):
    import make_results
    target = tmp_path / "results.csv"
    make_results.main(target=target)
    fresh = target.read_bytes()
    assert fresh == (ROOT / "results.csv").read_bytes(), "results.csv устарел: запустите make_results.py"
    saved = pd.read_csv(target, encoding="utf-8")
    assert list(saved.columns) == ["transaction_id", "risk_score"] and len(saved) == 1000
    assert saved["risk_score"].tolist() == main_analysis.tx["risk_score"].tolist()
