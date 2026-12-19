import csv
import os
import sys
import time
from datetime import datetime
from itertools import islice

# cqlsh.py přidá do sys.path přibalený driver a jeho závislosti.
sys.path.insert(0, "/opt/cassandra/bin")
import cqlsh

from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster, NoHostAvailable
from cassandra.concurrent import execute_concurrent_with_args

HOSTS = os.environ["CASSANDRA_HOSTS"].split(",")
DC = os.environ["CASSANDRA_DC"]
KEYSPACE = os.environ["CASSANDRA_KEYSPACE"]
RF = int(os.environ["CASSANDRA_REPLICATION_FACTOR"])
SUPERUSER = os.environ["CASSANDRA_SUPERUSER"]
SUPERUSER_PASSWORD = os.environ["CASSANDRA_SUPERUSER_PASSWORD"]
APP_USER = os.environ["APP_USER"]
APP_PASSWORD = os.environ["APP_PASSWORD"]
RO_USER = os.environ["RO_USER"]
RO_PASSWORD = os.environ["RO_PASSWORD"]

FACTORY_PASSWORD = os.environ["CASSANDRA_INITIAL_PASSWORD"]
REPLICATION = f"{{'class': 'NetworkTopologyStrategy', '{DC}': {RF}}}"


def connect():
    # CQL už může běžet, i když ještě není založený první správce.
    for attempt in range(1, 31):
        for password in (SUPERUSER_PASSWORD, FACTORY_PASSWORD):
            cluster = Cluster(
                HOSTS,
                auth_provider=PlainTextAuthProvider(SUPERUSER, password),
                protocol_version=5,
            )
            try:
                session = cluster.connect()
                session.default_consistency_level = ConsistencyLevel.LOCAL_QUORUM
                session.default_timeout = 120
                return cluster, session, password
            except NoHostAvailable as error:
                failure = error
                cluster.shutdown()
        print(f"Připojení {attempt}/30 selhalo: {failure}")
        time.sleep(5)
    raise SystemExit(f"nelze se pripojit ke clusteru: {failure}")


def setup_security(session, used_password):
    session.execute(f"CREATE KEYSPACE IF NOT EXISTS {KEYSPACE} WITH replication = {REPLICATION}")
    for name in ("system_auth", "system_distributed", "system_traces", KEYSPACE):
        row = session.execute(
            "SELECT replication FROM system_schema.keyspaces WHERE keyspace_name = %s", (name,)
        ).one()
        if row.replication.get(DC) != str(RF):
            session.execute(f"ALTER KEYSPACE {name} WITH replication = {REPLICATION}")

    if used_password == FACTORY_PASSWORD:
        session.execute(f"ALTER ROLE {SUPERUSER} WITH PASSWORD = %s", (SUPERUSER_PASSWORD,))

    for role, password in ((APP_USER, APP_PASSWORD), (RO_USER, RO_PASSWORD)):
        session.execute(f"CREATE ROLE IF NOT EXISTS {role} WITH LOGIN = true AND PASSWORD = %s", (password,))

    session.execute(f"GRANT SELECT ON KEYSPACE {KEYSPACE} TO {APP_USER}")
    session.execute(f"GRANT MODIFY ON KEYSPACE {KEYSPACE} TO {APP_USER}")
    session.execute(f"GRANT SELECT ON KEYSPACE {KEYSPACE} TO {RO_USER}")


def setup_schema(session):
    session.set_keyspace(KEYSPACE)

    session.execute("""
        CREATE TABLE IF NOT EXISTS products (
            product_id text PRIMARY KEY,
            category_name text,
            weight_g double,
            length_cm double,
            height_cm double,
            width_cm double,
            photos_qty int
        )
    """)

    session.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            order_id text PRIMARY KEY,
            customer_id text,
            status text,
            purchase_timestamp timestamp,
            approved_at timestamp,
            delivered_customer_date timestamp,
            estimated_delivery_date timestamp
        )
    """)

    session.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            order_id text,
            order_item_id int,
            product_id text,
            seller_id text,
            price double,
            freight_value double,
            PRIMARY KEY (order_id, order_item_id)
        ) WITH CLUSTERING ORDER BY (order_item_id ASC)
    """)

    session.execute("""
        CREATE TABLE IF NOT EXISTS orders_by_status (
            status text,
            purchase_timestamp timestamp,
            order_id text,
            customer_id text,
            PRIMARY KEY (status, purchase_timestamp, order_id)
        ) WITH CLUSTERING ORDER BY (purchase_timestamp DESC, order_id ASC)
    """)

    session.execute("""
        CREATE TABLE IF NOT EXISTS cart_sessions (
            customer_id text,
            product_id text,
            quantity int,
            added_at timestamp,
            PRIMARY KEY (customer_id, product_id)
        )
    """)

    session.execute("""
        CREATE TABLE IF NOT EXISTS import_state (
            dataset text PRIMARY KEY,
            row_count int,
            finished_at timestamp
        )
    """)

    for name, table, column in (
        ("orders_status_sai", "orders", "status"),
        ("orders_purchase_sai", "orders", "purchase_timestamp"),
        ("order_items_price_sai", "order_items", "price"),
        ("products_category_sai", "products", "category_name"),
    ):
        session.execute(
            f"CREATE CUSTOM INDEX IF NOT EXISTS {name} ON {table} ({column}) USING 'StorageAttachedIndex'"
        )

    session.execute("""
        CREATE MATERIALIZED VIEW IF NOT EXISTS products_by_category AS
        SELECT category_name, product_id, weight_g, photos_qty
        FROM products
        WHERE category_name IS NOT NULL AND product_id IS NOT NULL
        PRIMARY KEY (category_name, product_id)
    """)

    session.execute("""
        CREATE FUNCTION IF NOT EXISTS brl_to_czk(amount double)
        CALLED ON NULL INPUT RETURNS double LANGUAGE java
        AS 'return amount == null ? null : Double.valueOf(amount.doubleValue() * 5.35);'
    """)

    session.execute("""
        CREATE FUNCTION IF NOT EXISTS avg_state(state tuple<int, double>, value double)
        CALLED ON NULL INPUT RETURNS tuple<int, double> LANGUAGE java
        AS 'if (value == null) return state;
            state.setInt(0, state.getInt(0) + 1);
            state.setDouble(1, state.getDouble(1) + value.doubleValue());
            return state;'
    """)

    session.execute("""
        CREATE FUNCTION IF NOT EXISTS avg_final(state tuple<int, double>)
        CALLED ON NULL INPUT RETURNS double LANGUAGE java
        AS 'if (state.getInt(0) == 0) return Double.valueOf(0.0);
            return Double.valueOf(state.getDouble(1) / state.getInt(0));'
    """)

    session.execute("""
        CREATE AGGREGATE IF NOT EXISTS avg_price(double)
        SFUNC avg_state STYPE tuple<int, double> FINALFUNC avg_final INITCOND (0, 0.0)
    """)

    for role in (APP_USER, RO_USER):
        session.execute(f"GRANT EXECUTE ON ALL FUNCTIONS IN KEYSPACE {KEYSPACE} TO {role}")

    print("Schéma a oprávnění jsou připravené.")


def optional(value, convert):
    return convert(value) if value else None


def product(row):
    return (
        row["product_id"], row["product_category_name"] or "neznama_kategorie",
        optional(row["product_weight_g"], float), optional(row["product_length_cm"], float),
        optional(row["product_height_cm"], float), optional(row["product_width_cm"], float),
        optional(row["product_photos_qty"], int),
    )


def order(row):
    return (
        row["order_id"], row["customer_id"], row["order_status"],
        datetime.fromisoformat(row["order_purchase_timestamp"]),
        optional(row["order_approved_at"], datetime.fromisoformat),
        optional(row["order_delivered_customer_date"], datetime.fromisoformat),
        optional(row["order_estimated_delivery_date"], datetime.fromisoformat),
    )


def order_by_status(row):
    return (row["order_status"], datetime.fromisoformat(row["order_purchase_timestamp"]),
            row["order_id"], row["customer_id"])


def item(row):
    return (row["order_id"], int(row["order_item_id"]), row["product_id"],
            row["seller_id"], float(row["price"]), float(row["freight_value"]))


def import_table(session, table, filename, insert, convert):
    done = session.execute("SELECT row_count FROM import_state WHERE dataset = %s", (table,)).one()
    if done:
        print(f"{table}: už načteno ({done.row_count})")
        return

    statement = session.prepare(insert)
    total = 0
    with open(f"/data/{filename}", newline="", encoding="utf-8") as file:
        rows = csv.DictReader(file)
        while chunk := list(islice(rows, 5000)):
            values = [convert(row) for row in chunk]
            execute_concurrent_with_args(session, statement, values, concurrency=64)
            total += len(values)
            print(f"{table}: {total}")

    # Při přerušení před tímto zápisem se zopakují INSERTy se stejnými klíči.
    session.execute(
        "INSERT INTO import_state (dataset, row_count, finished_at) VALUES (%s, %s, %s)",
        (table, total, datetime.now()),
    )


def main():
    cluster, session, used_password = connect()
    try:
        setup_security(session, used_password)
        setup_schema(session)
        import_table(session, "products", "olist_products_dataset.csv", """
            INSERT INTO products (product_id, category_name, weight_g, length_cm, height_cm, width_cm, photos_qty)
            VALUES (?, ?, ?, ?, ?, ?, ?)""", product)
        import_table(session, "orders", "olist_orders_dataset.csv", """
            INSERT INTO orders (order_id, customer_id, status, purchase_timestamp,
                                approved_at, delivered_customer_date, estimated_delivery_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)""", order)
        import_table(session, "orders_by_status", "olist_orders_dataset.csv", """
            INSERT INTO orders_by_status (status, purchase_timestamp, order_id, customer_id)
            VALUES (?, ?, ?, ?)""", order_by_status)
        import_table(session, "order_items", "olist_order_items_dataset.csv", """
            INSERT INTO order_items (order_id, order_item_id, product_id, seller_id, price, freight_value)
            VALUES (?, ?, ?, ?, ?, ?)""", item)
        print("Inicializace dokončena.")
    finally:
        cluster.shutdown()


if __name__ == "__main__":
    main()
