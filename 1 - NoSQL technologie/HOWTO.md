# Spuštění Cassandry

Linux x86_64, Docker Compose, alespoň 8 GB RAM pro Docker. Odhad se stažením obrazu 5–10 minut, po `down` 2–4 minuty, nad běžícími uzly několik sekund.

```sh
git clone https://github.com/malic296/NoSQLSchoolProject.git
cd "NoSQLSchoolProject/1 - NoSQL technologie"
cp .env.example .env       # Jen poprvé
docker compose up -d
```

V PowerShellu místo `cp` použijte `Copy-Item .env.example .env`. Lokální Python ani PyPI nejsou potřeba.

## Kontrola

```sh
docker compose logs -f cassandra-init   # Inicializace dokončena.
docker compose ps -a                    # 3× healthy, init Exited (0)
docker compose exec cassandra-1 python3 /scripts/check.py
docker compose exec cassandra-2 python3 /scripts/check.py
docker compose exec cassandra-3 python3 /scripts/check.py
```

Na každém uzlu očekávejte tři `UN`, 16 tokenů na uzel a tyto místní počty:

| products | orders | order_items | orders_by_status |
|---:|---:|---:|---:|
| 32 951 | 99 441 | 112 650 | 99 441 |

Při dalším `docker compose up -d` se počty nezmění. [Připojení a dotazy](queries.txt).

## Kontrola práv

```sh
docker compose exec cassandra-1 cqlsh -u olist_readonly
```

Zadejte `RO_PASSWORD` z `.env`. Pro `olist_app` s `APP_PASSWORD` projdou oba příkazy.

```sql
SELECT * FROM school_project.products LIMIT 1;                 -- Čtení povoleno
DELETE FROM school_project.cart_sessions WHERE customer_id = 'test-prav'; -- Unauthorized
```

## Čistý start

```sh
docker compose down -v   # Smaže i data
docker compose up -d
```
