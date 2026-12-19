"""Spouští se uvnitř kontrolovaného uzlu po dokončení importu."""

import csv
import os
import subprocess
from collections import Counter
from pathlib import Path

KEYSPACE = os.environ["CASSANDRA_KEYSPACE"]
TABLES = ["products", "orders", "order_items", "orders_by_status"]


def local_partitions():
    # Flush uloží i nejnovější data z paměti. Čteme jen datové soubory, bez indexů SAI.
    subprocess.run(["nodetool", "flush", KEYSPACE], check=True)
    root = Path("/var/lib/cassandra/data") / KEYSPACE
    files = [path for table in TABLES for path in root.glob(f"{table}-*/*-Data.db")]
    if not files:
        raise SystemExit("Chybí SSTable. Ověřte dokončení importu.")

    sizes = {table: Counter() for table in TABLES}
    counts = Counter()
    command = ["/opt/cassandra/tools/bin/sstablepartitions", "-m", "-t", "0", *files]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        for row in csv.DictReader(process.stdout):
            table = row["table"]
            counts[table] += int(row["rowCount"])
            sizes[table][row["keyBinary"]] += int(row["size"])
        if process.wait():
            raise SystemExit("Čtení SSTable selhalo.")

    print("Místní SSTable         řádky    oddíly     min B   průměr B      max B")
    for table in TABLES:
        values = sizes[table].values()
        if not values:
            raise SystemExit(f"Chybí SSTable pro {table}.")
        print(f"{table:<20} {counts[table]:8} {len(values):9} {min(values):9} "
              f"{sum(values)/len(values):10.1f} {max(values):10}")


if __name__ == "__main__":
    subprocess.run(["nodetool", "status", KEYSPACE], check=True)
    local_partitions()
    subprocess.run([
        "cqlsh", "-u", os.environ["CASSANDRA_SUPERUSER"],
        "-p", os.environ["CASSANDRA_SUPERUSER_PASSWORD"], "-e",
        f"SELECT table_name, mebibytes FROM system_views.disk_usage WHERE keyspace_name = '{KEYSPACE}';",
    ], check=True)
