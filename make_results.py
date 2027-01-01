"""Пишет results.csv той же функцией, что и экран, поэтому оценки всегда совпадают.

Запуск: python make_results.py [файл с переводами] [куда записать]
"""
import sys
from pathlib import Path

from tracelite.api import analyse, load_csv
from tracelite.config import HIGH_FROM

HERE = Path(__file__).parent


def main(source=HERE / "data" / "transactions.csv", target=HERE / "results.csv"):
    loaded = load_csv(source)
    if not loaded.ok:
        sys.exit("Файл не подошёл:\n" + "\n".join(loaded.errors))
    if loaded.skipped:
        print("Пропущены строки с ошибками:", *loaded.skipped, sep="\n")
        if loaded.gaps:
            print("Оценка этих счетов может быть неточной, рядом пропущена строка:", ", ".join(sorted(loaded.gaps)))
        if loaded.warning:
            print(loaded.warning)
    tx = analyse(loaded.df).tx
    tx[["transaction_id", "risk_score"]].to_csv(target, index=False, encoding="utf-8", lineterminator="\n")
    high = (tx["risk_score"] >= HIGH_FROM).sum()
    print(f"Готово: {target}. Операций {len(tx)}, с высоким риском {high}.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:3])
