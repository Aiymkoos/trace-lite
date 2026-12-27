import os
import subprocess
import sys

from conftest import ROOT, scores, table

from tracelite.api import account_groups, analyse


def groups_of(analysis):
    return dict(zip(analysis.accounts["account"], analysis.accounts["group_id"]))


def test_number_of_groups(main_analysis):
    groups = account_groups(main_analysis)
    assert [group["group_id"] for group in groups] == list(range(1, 14))
    sizes = [group["size"] for group in groups]
    assert sizes == sorted(sizes, reverse=True) and sizes[0] == 41


def test_most_schemes_stay_in_one_group(main_analysis):
    group = groups_of(main_analysis)
    big = [case for case in main_analysis.cases if case["kind"] not in ("Необычная сумма", "Два города")]
    whole = [case for case in big if len({str(group[a]) for a in case["accounts"]}) == 1]
    assert (len(whole), len(big)) == (14, 16)


def test_only_shops_and_their_buyers_have_no_group(main_analysis):
    """Без группы остаются магазины и те, кто платил только в магазинах."""
    tx, shops = main_analysis.tx, set(main_analysis.shops)
    between_people = tx[~tx["sender_account"].isin(shops) & ~tx["receiver_account"].isin(shops)]
    linked = set(between_people["sender_account"]) | set(between_people["receiver_account"])
    with_group = main_analysis.accounts.dropna(subset=["group_id"])["account"]
    assert set(with_group) == linked and not linked & shops


def test_groups_do_not_change_scores(main_df, main_analysis, monkeypatch):
    from tracelite.bonus import groups
    monkeypatch.setattr(groups, "find_groups", lambda tx, shops: [])
    assert scores(analyse(main_df)) == scores(main_analysis)


def test_groups_are_the_same_in_a_new_process(main_analysis):
    """Python каждый раз по-своему перемешивает множества, а группы должны остаться теми же."""
    code = ("from tracelite.api import analyse, load_csv;"
            "a = analyse(load_csv('data/transactions.csv').df).accounts;"
            "print(sorted(zip(a['account'], a['group_id'].astype(str))))")
    seed = "2" if os.environ.get("PYTHONHASHSEED") == "1" else "1"
    other = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, check=True, text=True,
                           env={**os.environ, "PYTHONHASHSEED": seed}).stdout
    a = main_analysis.accounts
    assert other.strip() == str(sorted(zip(a["account"], a["group_id"].astype(str))))


def test_file_without_links():
    assert len(account_groups(analyse(table([])))) == 25
    assert account_groups(analyse(table([]).head(0))) == []
