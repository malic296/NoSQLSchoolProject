import csv
import os
import socket
import subprocess
from collections import Counter
from pathlib import Path

KEYSPACE = os.environ["CASSANDRA_KEYSPACE"]
USER = os.environ["CASSANDRA_SUPERUSER"]
PASSWORD = os.environ["CASSANDRA_SUPERUSER_PASSWORD"]
NODES = ["cassandra-1", "cassandra-2", "cassandra-3"]
TABLES = ["products", "orders", "order_items", "orders_by_status"]


def section(title):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def run(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"CHYBA: {(result.stderr or result.stdout).strip()}")
    return result.stdout.strip()


def nodetool(*args):
    return run(["nodetool", *args])


def cqlsh(host, query):
    output = run([
        "cqlsh", host, "-u", USER, "-p", PASSWORD,
        "--request-timeout=180", "--no-color", "-e", query,
    ])
    return "\n".join(
        line for line in output.splitlines()
        if "Warning:" not in line and "Recommendation:" not in line
    ).strip()


def parse_table(output):
    rows = []
    for line in output.splitlines():
        if "|" not in line or set(line.strip()) <= set("-+"):
            continue
        rows.append([cell.strip() for cell in line.split("|")])
    return rows[1:] if rows else []


def cluster_state():
    section("1) STAV CLUSTERU, ZATIZENI A VLASTNICTVI TOKENU")
    print(nodetool("status", KEYSPACE))

    section("2) INFORMACE O CLUSTERU A REPLIKACI KEYSPACU")
    print(nodetool("describecluster"))


def token_distribution():
    section("3) ROZLOZENI VNODE TOKENU NA UZLECH")
    tokens = {}
    for line in nodetool("ring", KEYSPACE).splitlines():
        parts = line.split()
        if len(parts) >= 8 and parts[2] in ("Up", "Down"):
            tokens[parts[0]] = tokens.get(parts[0], 0) + 1
    for address, count in sorted(tokens.items()):
        print(f"{address:<20} {count:>4} tokenu")
    print(f"\ncelkem {sum(tokens.values())} tokenu na {len(tokens)} uzlech")


def row_counts():
    section(f"4) POCET ZAZNAMU V CELEM CLUSTERU (keyspace {KEYSPACE})")
    queries = " ".join(f"SELECT count(*) FROM {KEYSPACE}.{table};" for table in TABLES)
    print("Koordinátor".ljust(18), *(f"{table:>17}" for table in TABLES))
    for node in NODES:
        output = cqlsh(node, "CONSISTENCY ONE; " + queries)
        counts = [line.strip() for line in output.splitlines() if line.strip().isdigit()]
        if len(counts) != len(TABLES):
            raise SystemExit(output)
        print(node.ljust(18), *(f"{count:>17}" for count in counts))


def per_node_size():
    section("5) VELIKOST DAT NA JEDNOTLIVYCH UZLECH (system_views.disk_usage, v MiB)")
    header = f"{'tabulka':<22}" + "".join(f"{node:>16}" for node in NODES)
    print(header)
    sizes = {}
    for node in NODES:
        for row in parse_table(cqlsh(node, f"SELECT table_name, mebibytes FROM system_views.disk_usage WHERE keyspace_name = '{KEYSPACE}'")):
            if len(row) >= 2:
                sizes[(row[0], node)] = row[1]
    for table in TABLES:
        line = f"{table:<22}"
        for node in NODES:
            line += f"{sizes.get((table, node), '?'):>16}"
        print(line)


def per_node_partitions():
    local = socket.gethostname()
    section(f"6) FYZICKÉ ŘÁDKY A VELIKOST ODDÍLŮ NA UZLU {local}")
    print("Tabulka                 řádky    oddíly     min B   průměr B      max B")
    root = Path("/var/lib/cassandra/data") / KEYSPACE
    files = [str(p) for table in TABLES for p in root.glob(f"{table}-*/*-Data.db")]
    if not files:
        raise SystemExit("Nenalezeny žádné SSTable. Zkontrolujte import.")
    sizes = {table: Counter() for table in TABLES}
    counts = dict.fromkeys(TABLES, 0)
    command = ["/opt/cassandra/tools/bin/sstablepartitions", "-m", "-t", "0", *files]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        for row in csv.DictReader(process.stdout):
            table = row["table"]
            sizes[table][row["keyBinary"]] += int(row["size"])
            counts[table] += int(row["rowCount"])
        if process.wait():
            raise SystemExit("Čtení SSTable selhalo.")
    for table in TABLES:
        values = sizes[table].values()
        if not values:
            raise SystemExit(f"Chybí SSTable pro {table}.")
        print(f"{table:<20} {counts[table]:8} {len(values):9} {min(values):9} "
              f"{sum(values)/len(values):10.1f} {max(values):10}")


def security():
    section("7) ZABEZPECENI: ROLE A OPRAVNENI")
    print(cqlsh(NODES[0], "LIST ROLES"))
    print()
    print(cqlsh(NODES[0], f"LIST ALL PERMISSIONS ON KEYSPACE {KEYSPACE}"))


if __name__ == "__main__":
    nodetool("flush", KEYSPACE)
    cluster_state()
    token_distribution()
    row_counts()
    per_node_size()
    per_node_partitions()
    security()
    print()
