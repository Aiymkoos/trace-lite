"""Граф «Связи счёта» считает соседей в браузере. Проверяем, что он совпадает с графом на Python."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tracelite.config import GRAPH_MAX_NODES
from ui import backend

HERE = Path(__file__).parent


@pytest.mark.skipif(not shutil.which("node"), reason="Нужен Node.js")
def test_links_match_python(tmp_path):
    dataset = backend.load((HERE.parent / "data" / "transactions.csv").read_bytes())
    result, page = dataset.result, dataset.snapshot()
    expect = []
    for account in result.accounts.account:
        for depth in (1, 2):
            net = backend.api.neighbours(result, account, depth)
            expect.append({
                "account": account, "depth": depth, "hidden": net["hidden"],
                "nodes": sorted(n["id"] for n in net["nodes"]),
                "edges": sorted(f"{e['source']},{e['target']},{e['count']}" for e in net["edges"]),
                "places": {n["id"]: [n["x"], n["y"]] for n in net["nodes"]},
            })
    file = tmp_path / "links.json"
    file.write_text(json.dumps({
        "operations": page["operations"], "accounts": page["accounts"], "shops": page["shops"],
        "limit": GRAPH_MAX_NODES, "expect": expect,
        "groups": {g["group_id"]: sorted(g["accounts"]) for g in backend.api.account_groups(result)},
    }, default=str), encoding="utf-8")
    done = subprocess.run(["node", str(HERE / "links_check.cjs"), str(file)], capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert len(expect) == 410 and json.loads(done.stdout) == []
