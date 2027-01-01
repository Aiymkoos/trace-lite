import pandas as pd
import pytest
from conftest import DATA, as_file, table, tx

from tracelite.api import add_wallets, analyse, case_frames, case_pdf, link_wallets, load_crypto


@pytest.fixture(scope="module")
def links(main_analysis):
    loaded = load_crypto(DATA / "crypto_demo.csv")
    assert loaded.ok, loaded.errors
    return link_wallets(main_analysis, loaded.df)


def chain_and_wallets(*wallets):
    """Цепочка, после которой 180 000 ₸ остались на счёте D в 11:00, и переводы на кошельки."""
    analysis = analyse(table([
        tx("C1", "10 10:00", "A", "B", 200_000), tx("C2", "10 10:30", "B", "C", 190_000),
        tx("C3", "10 11:00", "C", "D", 180_000)]))
    rows = [(f"W{i}", pd.Timestamp(f"2026-11-10 {time}"), wallet, amount)
            for i, (time, wallet, amount) in enumerate(wallets)]
    return analysis, pd.DataFrame(rows, columns=["crypto_tx_id", "timestamp", "wallet", "amount_kzt"])


def test_five_links_of_five(links):
    assert len(links) == 5 and not any(link["ambiguous"] for link in links)
    assert len({link["account"] for link in links}) == 5
    assert all(link["text"].startswith("Вероятная связь") for link in links)


@pytest.mark.parametrize("time, amount, found", [
    ("14:00", 170_000, 1),       # ровно три часа
    ("14:01", 170_000, 0),       # позже трёх часов
    ("11:00", 170_000, 0),       # не позже самой схемы
    ("12:00", 162_000, 1),       # ровно 90%
    ("12:00", 161_000, 0),
    ("12:00", 180_000, 1),       # ровно 100%
    ("12:00", 181_000, 0),
])
def test_borders(time, amount, found):
    assert len(link_wallets(*chain_and_wallets((time, "WLT1", amount)))) == found


def test_two_wallets_are_both_shown_as_ambiguous():
    links = link_wallets(*chain_and_wallets(("11:20", "WLT1", 170_000), ("11:40", "WLT2", 175_000)))
    assert [link["wallet"] for link in links] == ["WLT1", "WLT2"]
    assert all(link["ambiguous"] and "проверьте вручную" in link["text"] for link in links)


def test_same_wallet_twice_is_not_ambiguous():
    links = link_wallets(*chain_and_wallets(("11:20", "WLT1", 170_000), ("11:40", "WLT1", 175_000)))
    assert len(links) == 2 and not any(link["ambiguous"] for link in links)


def test_wallets_on_the_graph(main_analysis, links):
    link = links[0]
    play = case_frames(main_analysis, link["case_id"])
    mine = [other for other in links if other["case_id"] == link["case_id"]]
    result = add_wallets(play, mine)
    assert len(play["nodes"]) + 1 == len(result["nodes"]) and result["frames"] == play["frames"]
    assert result["nodes"][-1]["role"] == "кошелёк"
    assert (result["edges"][-1]["source"], result["edges"][-1]["target"]) == (link["account"], link["wallet"])


def test_two_wallets_do_not_overlap():
    analysis, crypto = chain_and_wallets(("11:20", "WLT1", 170_000), ("11:40", "WLT2", 175_000))
    case_id = analysis.cases[0]["id"]
    nodes = add_wallets(case_frames(analysis, case_id), link_wallets(analysis, crypto))["nodes"]
    assert len({(node["x"], node["y"]) for node in nodes}) == len(nodes) == 6


def test_dossier_with_everything(main_analysis, links):
    from tracelite.api import explain
    from tracelite.bonus.assistant import ModelError

    def broken(messages):
        raise ModelError("нет модели")

    case_id = links[0]["case_id"]
    short = case_pdf(main_analysis, case_id)
    full = case_pdf(main_analysis, case_id, links, explain(main_analysis, links[0]["account"], broken))
    assert full.startswith(b"%PDF") and len(full) > len(short)


@pytest.mark.parametrize("change, phrase", [
    ({"amount_kzt": "много"}, "Строка 2 (W1): сумма не число «много»"),
    ({"amount_kzt": -1}, "Строка 2 (W1): сумма отрицательная"),
    ({"timestamp": "вчера"}, "Строка 2 (W1): не понятна дата"),
    ({"wallet": ""}, "Строка 2 (W1): пустой кошелёк"),
])
def test_bad_values(change, phrase):
    row = {"crypto_tx_id": "W1", "timestamp": "2026-11-10 12:00:00", "wallet": "WLT1", "amount_kzt": 5} | change
    result = load_crypto(as_file(pd.DataFrame([row])))
    assert not result.ok and phrase in result.errors[1], result.errors   # строка одна, и та плохая


def test_bad_wallet_row_is_skipped():
    rows = [{"crypto_tx_id": f"W{i}", "timestamp": "2026-11-10 12:00:00", "wallet": "WLT1", "amount_kzt": 5}
            for i in range(3)]
    result = load_crypto(as_file(pd.DataFrame([*rows, rows[0] | {"crypto_tx_id": "W9", "wallet": ""}])))
    assert result.ok and len(result.df) == 3 and result.skipped == ["Строка 5 (W9): пустой кошелёк."]


def test_wrong_file():
    assert "crypto_tx_id" in load_crypto(DATA / "transactions.csv").errors[0]
    assert load_crypto(b"").errors == ["Файл пустой."]
