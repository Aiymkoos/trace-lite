"""То, на что рассчитывает экран: форма ответа, устойчивость и понятные тексты."""
import math
import pickle

import pandas as pd
import pytest
from conftest import kinds, scores, table, tx

from tracelite.api import analyse, case_frames, neighbours

FORBIDDEN = ("виновен", "мошенник", "заблокировать")


def all_texts(analysis):
    texts = [text for column in (analysis.tx, analysis.accounts) for texts in column["reasons"] for text in texts]
    texts += [case["title"] for case in analysis.cases]
    texts += [step["text"] for case in analysis.cases for step in case["steps"]]
    texts += [connector["text"] for connector in analysis.connectors]
    return texts + [note[key] for note in analysis.safe_notes for key in ("title", "text")]


def test_reasons_everywhere(main_analysis):
    for frame in (main_analysis.tx, main_analysis.accounts):
        assert frame["reasons"].map(len).between(1, 3).all()
        assert all(text.strip() for texts in frame["reasons"] for text in texts)


def test_no_forbidden_words(main_analysis):
    joined = " ".join(all_texts(main_analysis)).lower()
    assert not [word for word in FORBIDDEN if word in joined]


def test_columns(main_df, main_analysis):
    assert list(main_analysis.tx.columns) == [*main_df.columns, "risk_score", "risk_level", "reasons", "case_ids"]
    assert list(main_analysis.accounts.columns) == [
        "account", "score", "extra", "level", "role", "reasons", "n_in", "n_out", "sum_in", "sum_out", "group_id"]
    assert main_analysis.tx["risk_score"].between(0, 100).all()


def test_input_is_not_changed_and_order_does_not_matter(main_df, main_analysis):
    before = main_df.copy(deep=True)
    shuffled = main_df.sample(frac=1, random_state=7)
    result = analyse(shuffled)
    pd.testing.assert_frame_equal(main_df, before)
    assert result.tx["transaction_id"].tolist() == shuffled["transaction_id"].tolist()
    assert scores(result) == scores(main_analysis)
    assert result.cases == main_analysis.cases
    pd.testing.assert_frame_equal(result.accounts, main_analysis.accounts)


def test_same_time_does_not_depend_on_row_order():
    rows = table([tx(f"N{i}", "10 02:00", "S", f"R{i}", 12_000) for i in range(4)])
    assert scores(analyse(rows)) == scores(analyse(rows.iloc[::-1]))


def test_label_does_not_reach_the_rules(main_df, main_analysis):
    for label in (0, 1):
        assert scores(analyse(main_df.assign(label=label))) == scores(main_analysis)


def test_second_file_does_not_mix_with_the_first(main_df, main_analysis):
    other = analyse(table([]))
    assert other.cases == [] and len(other.tx) == 25
    assert scores(analyse(main_df)) == scores(main_analysis)


def test_one_transaction():
    result = analyse(pd.DataFrame([tx("T1", "10 12:00", "A", "B", 5_000)]))
    assert len(result.tx) == 1 and len(result.accounts) == 2 and result.cases == []
    assert result.tx["reasons"][0] == [
        "Признаков риска нет: сумма обычная для этого файла, своей истории у счёта мало"]
    assert len(neighbours(result, "A")["nodes"]) == 2


def test_file_without_suspicious_transactions():
    result = analyse(table([]))
    assert kinds(result) == [] and result.connectors == [] and result.safe_notes == []
    assert (result.tx["risk_level"] == "низкий").all()


def test_result_can_be_cached_by_streamlit(main_analysis):
    copy = pickle.loads(pickle.dumps(main_analysis))
    assert copy.cases == main_analysis.cases


# ---------- Граф ----------

def test_neighbours_shape(main_analysis):
    graph = neighbours(main_analysis, "ACC0162", depth=1)
    ids = [node["id"] for node in graph["nodes"]]
    assert ids[0] == "ACC0162" and len(ids) == len(set(ids)) and graph["hidden"] == 0
    assert set(graph["nodes"][0]) == {"id", "score", "level", "role", "is_shop", "x", "y", "label_at"}
    assert set(graph["edges"][0]) == {"source", "target", "amount", "count", "max_score", "tx_ids"}
    assert all(edge["source"] in ids and edge["target"] in ids for edge in graph["edges"])


@pytest.fixture(scope="module")
def graphs(main_analysis):
    """Графы всех 205 счетов на один и на два шага."""
    return {(a, depth): neighbours(main_analysis, a, depth)
            for a in main_analysis.accounts["account"] for depth in (1, 2)}


def test_money_goes_from_left_to_right(graphs):
    """Слева те, кто переводил счёту, справа те, кому переводил он, и картинка читается как цепочка."""
    x = {node["id"]: node["x"] for node in graphs["ACC0162", 2]["nodes"]}
    assert x["ACC0158"] < x["ACC0148"] < x["ACC0162"] == 0 < x["ACC0218"] < x["ACC0012"]
    for (account, depth), graph in graphs.items():
        if depth == 2:
            continue  # стороны одни и те же
        senders = {edge["source"] for edge in graph["edges"] if edge["target"] == account}
        receivers = {edge["target"] for edge in graph["edges"] if edge["source"] == account}
        for node in graph["nodes"][1:]:
            if node["id"] in senders - receivers:
                assert node["x"] < 0, (account, node["id"])
            elif node["id"] in receivers - senders:
                assert node["x"] > 0, (account, node["id"])


def test_neighbours_do_not_overlap(graphs):
    """Кружок на экране 22 точки, а весь рисунок около 500. Соседние кружки не должны касаться."""
    for name, graph in graphs.items():
        places = [(node["x"], node["y"]) for node in graph["nodes"]]
        size = 2 * max(math.hypot(x, y) for x, y in places)
        closest = min(math.dist(a, b) for i, a in enumerate(places) for b in places[:i])
        assert 500 * closest / size > 22, (name, closest)


def test_labels_do_not_cover_arrows(main_analysis):
    """У нижних счетов цепочки подпись снизу: стрелки к ним приходят сверху."""
    play = case_frames(main_analysis, "D05")
    label_at = {node["id"]: node["label_at"] for node in play["nodes"]}
    assert label_at == {"ACC0158": "bottom center", "ACC0148": "top center", "ACC0162": "bottom center",
                        "ACC0218": "top center", "ACC0012": "bottom center", "ACC0093": "top center"}
    graph = neighbours(main_analysis, "ACC0162")
    assert [node["label_at"] for node in graph["nodes"]] == ["bottom right", "middle left", "middle right"]


def test_neighbours_are_the_same_every_time(main_analysis):
    assert neighbours(main_analysis, "ACC0188", 2) == neighbours(main_analysis, "ACC0188", 2)


def test_shops_are_not_expanded(main_analysis):
    """Каждый сосед второго круга связан с выбранным счётом не через магазин."""
    shops = set(main_analysis.shops)
    for account in main_analysis.accounts["account"][:60]:
        graph = neighbours(main_analysis, account, 2, max_nodes=10_000)
        links = [(edge["source"], edge["target"]) for edge in graph["edges"]]
        first = {b if a == account else a for a, b in links if account in (a, b)}
        for node in graph["nodes"]:
            if node["id"] != account and node["id"] not in first:
                through = {b if a == node["id"] else a for a, b in links if node["id"] in (a, b)}
                assert through & first - shops


def test_node_limit_keeps_the_riskiest(main_analysis):
    everything = neighbours(main_analysis, "ACC0188", 2, max_nodes=10_000)
    limited = neighbours(main_analysis, "ACC0188", 2, max_nodes=10)
    assert len(limited["nodes"]) <= 10
    assert limited["hidden"] == len(everything["nodes"]) - len(limited["nodes"]) > 0
    top = max(node["score"] for node in everything["nodes"][1:])
    assert max(node["score"] for node in limited["nodes"][1:]) == top


def test_unknown_account_and_case(main_analysis):
    assert neighbours(main_analysis, "НЕТ") == {"nodes": [], "edges": [], "hidden": 0}
    assert case_frames(main_analysis, "НЕТ") == {"nodes": [], "edges": [], "frames": []}


def test_frames_for_every_case(main_analysis):
    for case in main_analysis.cases:
        play = case_frames(main_analysis, case["id"])
        frames = play["frames"]
        assert [frame["tx_id"] for frame in frames] == case["tx_ids"]
        assert set(frames[-1]["active_nodes"]) == set(case["accounts"])
        assert {tuple(edge) for edge in frames[-1]["active_edges"]} == {
            (edge["source"], edge["target"]) for edge in play["edges"]}
        places = [(node["x"], node["y"]) for node in play["nodes"]]
        assert len(places) == len(set(places)), "два счёта нарисованы в одной точке"


def test_frame_text(main_analysis):
    case = next(case for case in main_analysis.cases if "476 000" in case["title"])
    texts = [frame["text"] for frame in case_frames(main_analysis, case["id"])["frames"]]
    assert any(text.endswith("ACC0148 отправил 464 900 ₸ на ACC0162") for text in texts), texts
