import os
import socket
import subprocess

KEYSPACE = os.environ.get("CASSANDRA_KEYSPACE", "school_project")
USER = os.environ.get("CASSANDRA_SUPERUSER", "cassandra")
PASSWORD = os.environ.get("CASSANDRA_SUPERUSER_PASSWORD", "cassandra")
NODES = ["cassandra-1", "cassandra-2", "cassandra-3"]
TABLES = ["products", "orders", "order_items", "orders_by_status"]


def section(title):
    print(f"\n{'=' * 72}\n{title}\n{'=' * 72}")


def run(command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        return f"CHYBA: {(result.stderr or result.stdout).strip()}"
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
    for table in TABLES:
        output = cqlsh(NODES[0], f"SELECT count(*) FROM {KEYSPACE}.{table}")
        numbers = [line.strip() for line in output.splitlines() if line.strip().isdigit()]
        print(f"{table:<22} {numbers[0] if numbers else output:>12}")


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
    section(f"6) POCET PARTITIONS NA TOMTO UZLU ({local}, nodetool tablestats)")
    for table in TABLES:
        stats = nodetool("tablestats", f"{KEYSPACE}.{table}")
        count = next(
            (line.split(":")[1].strip() for line in stats.splitlines()
             if "Number of partitions (estimate)" in line),
            "?",
        )
        print(f"{table:<22} {count:>12}")
    print(
        "\nnodetool mluvi pres JMX, ktere je dostupne jen lokalne, proto skript vypisuje"
        "\npartitions tohoto uzlu. Pri RF=3 a 3 uzlech drzi kazdy uzel vsechna data,"
        "\ntakze cisla na ostatnich uzlech jsou stejna (viz sloupec Owns v sekci 1)."
    )


def security():
    section("7) ZABEZPECENI: ROLE A OPRAVNENI")
    print(cqlsh(NODES[0], "LIST ROLES"))
    print()
    print(cqlsh(NODES[0], f"LIST ALL PERMISSIONS ON KEYSPACE {KEYSPACE}"))


if __name__ == "__main__":
    cluster_state()
    token_distribution()
    row_counts()
    per_node_size()
    per_node_partitions()
    security()
    print()
