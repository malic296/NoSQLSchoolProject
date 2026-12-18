from pathlib import Path

import pandas as pd

DATA = Path(__file__).parent


def split(number, name, limit=None):
    rows = pd.read_csv(DATA / f"{name}.csv", nrows=limit)
    middle = len(rows) // 2
    for part, frame in enumerate((rows.iloc[:middle], rows.iloc[middle:]), start=1):
        frame.to_csv(DATA / f"kolekce{number}_{name}_part{part}.csv", index=False)


if __name__ == "__main__":
    split(1, "flights", 40_000)
    split(2, "airports")
    split(3, "airlines")
