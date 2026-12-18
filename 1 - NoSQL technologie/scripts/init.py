import csv
import logging
import os
import time
from datetime import datetime

from cassandra import ConsistencyLevel
from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster, ExecutionProfile, EXEC_PROFILE_DEFAULT
from cassandra.concurrent import execute_concurrent_with_args
from cassandra.policies import DCAwareRoundRobinPolicy

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)s  %(message)s")
log = logging.getLogger("init")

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
DATA_DIR = "/data"


def connect():
    profile = ExecutionProfile(
        load_balancing_policy=DCAwareRoundRobinPolicy(local_dc=DC),
        consistency_level=ConsistencyLevel.LOCAL_QUORUM,
        request_timeout=120,
    )
    failure = None
    for attempt in range(1, 31):
        for password in (SUPERUSER_PASSWORD, FACTORY_PASSWORD):
            cluster = Cluster(
                HOSTS,
                auth_provider=PlainTextAuthProvider(SUPERUSER, password),
                execution_profiles={EXEC_PROFILE_DEFAULT: profile},
                protocol_version=5,
                connect_timeout=30,
            )
            try:
                return cluster, cluster.connect(), password
            except Exception as error:
                failure = error
                cluster.shutdown()
        log.warning("pripojeni %s/30 selhalo: %s", attempt, failure)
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
    log.info("role %s (cteni+zapis) a %s (jen cteni) jsou pripravene", APP_USER, RO_USER)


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

    log.info("schema, SAI indexy, materialized view a funkce jsou pripravene")


def text(value):
    value = (value or "").strip()
    return value or None


def number(value, cast=float):
    value = (value or "").strip()
    try:
        return cast(float(value))
    except ValueError:
        return None


def moment(value):
    value = (value or "").strip()
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def already_imported(session, dataset):
    row = session.execute("SELECT row_count FROM import_state WHERE dataset = %s", (dataset,)).one()
    return row is not None


def mark_imported(session, dataset, row_count):
    session.execute(
        "INSERT INTO import_state (dataset, row_count, finished_at) VALUES (%s, %s, %s)",
        (dataset, row_count, datetime.now()),
    )


def run_import(session, dataset, file_name, statements, build_rows, chunk_size=5000):
    if already_imported(session, dataset):
        log.info("%s uz je naimportovany, preskakuji", dataset)
        return

    path = os.path.join(DATA_DIR, file_name)
    prepared = [session.prepare(cql) for cql in statements]
    buckets = [[] for _ in prepared]
    total = 0

    def flush():
        for statement, rows in zip(prepared, buckets):
            if rows:
                execute_concurrent_with_args(session, statement, rows, concurrency=64)
            rows.clear()

    with open(path, newline="", encoding="utf-8") as handle:
        for source in csv.DictReader(handle):
            rows = build_rows(source)
            if rows is None:
                continue
            for bucket, row in zip(buckets, rows):
                bucket.append(row)
            total += 1
            if total % chunk_size == 0:
                flush()
                log.info("%s: %s radku", dataset, total)

    flush()
    mark_imported(session, dataset, total)
    log.info("%s: hotovo, celkem %s radku", dataset, total)


def import_products(session):
    def build(source):
        product_id = text(source["product_id"])
        if product_id is None:
            return None
        return ([
            product_id,
            text(source["product_category_name"]) or "neznama_kategorie",
            number(source["product_weight_g"]),
            number(source["product_length_cm"]),
            number(source["product_height_cm"]),
            number(source["product_width_cm"]),
            number(source["product_photos_qty"], int),
        ],)

    run_import(
        session,
        "products",
        "olist_products_dataset.csv",
        ["""INSERT INTO products (product_id, category_name, weight_g, length_cm, height_cm, width_cm, photos_qty)
            VALUES (?, ?, ?, ?, ?, ?, ?)"""],
        build,
    )


def import_orders(session):
    def build(source):
        order_id = text(source["order_id"])
        purchase = moment(source["order_purchase_timestamp"])
        if order_id is None or purchase is None:
            return None
        status = text(source["order_status"]) or "unknown"
        customer_id = text(source["customer_id"])
        return (
            [
                order_id,
                customer_id,
                status,
                purchase,
                moment(source["order_approved_at"]),
                moment(source["order_delivered_customer_date"]),
                moment(source["order_estimated_delivery_date"]),
            ],
            [status, purchase, order_id, customer_id],
        )

    run_import(
        session,
        "orders",
        "olist_orders_dataset.csv",
        [
            """INSERT INTO orders (order_id, customer_id, status, purchase_timestamp,
                                   approved_at, delivered_customer_date, estimated_delivery_date)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            """INSERT INTO orders_by_status (status, purchase_timestamp, order_id, customer_id)
               VALUES (?, ?, ?, ?)""",
        ],
        build,
    )


def import_order_items(session):
    def build(source):
        order_id = text(source["order_id"])
        item_id = number(source["order_item_id"], int)
        if order_id is None or item_id is None:
            return None
        return ([
            order_id,
            item_id,
            text(source["product_id"]),
            text(source["seller_id"]),
            number(source["price"]),
            number(source["freight_value"]),
        ],)

    run_import(
        session,
        "order_items",
        "olist_order_items_dataset.csv",
        ["""INSERT INTO order_items (order_id, order_item_id, product_id, seller_id, price, freight_value)
            VALUES (?, ?, ?, ?, ?, ?)"""],
        build,
    )


def main():
    cluster, session, used_password = connect()
    try:
        setup_security(session, used_password)
        setup_schema(session)
        import_products(session)
        import_orders(session)
        import_order_items(session)
        log.info("inicializace dokoncena")
    finally:
        cluster.shutdown()


if __name__ == "__main__":
    main()
