# Objednávky Olist · Apache Cassandra 5.0.9

[Spuštění](HOWTO.md) · [Analýza CSV](data/analyza_dat.ipynb) · [15 dotazů](queries.txt)

## Úvod

Na objednávkách brazilského tržiště Olist zkouším vyhledávání podle ID, stavu a ceny. Ověřuji i to, zda lze změnit košík při výpadku jednoho uzlu.

## Architektura

![Tři uzly Cassandry, import a datové svazky](architektura.svg)

### Specifika konfigurace

| Co | Nastavení a důvod |
|---|---|
| Cluster | Jeden `SchoolCluster` v `dc1`, `rack1` stačí pro lokální test. |
| Uzly | Tři rovnocenné uzly. První dva pomáhají najít ostatní, dotaz může přijmout kterýkoliv. |
| Rozdělení | Murmur3 spočítá z klíče oddílu token. Každý uzel má 16 tokenů, celkem 48 rozsahů pro rozložení zátěže. |
| Replikace | `NetworkTopologyStrategy`, `dc1: 3`. Každý oddíl leží na všech třech uzlech. I při výpadku jednoho zůstane většina. |
| Perzistence | Replika zapíše změnu do logu na disku a do `memtable` v RAM. Při `flush` uloží data do souborů SSTable. Po restartu přehraje log. |
| Indexy SAI | `orders`: stav a čas, `products`: kategorie, `order_items`: cena. Umožňují hledat bez ID. Pro častý přehled storen slouží `orders_by_status`. |

### Distribuce dat

Položky jedné objednávky mají společný `order_id`. Uvnitř oddílu je řadí `order_item_id`, takže dva kusy téhož produktu zůstanou oddělené.

Koordinátor pošle zápis třem replikám a čeká na dvě potvrzení. Při čtení porovná odpovědi dvou replik a použije aktuálnější hodnotu.

| Tabulka | Řádky na každém uzlu | MiB na uzlu | Oddíly | Velikost oddílu v B: min / průměr / max |
|---|---:|---:|---:|---:|
| `products` | 32 951 | 5 | 32 951 | 74 / 112 / 143 |
| `orders` | 99 441 | 19 | 99 441 | 118 / 135 / 135 |
| `order_items` | 112 650 | 21 | 98 666 | 142 / 159 / 2 105 |
| `orders_by_status` | 99 441 | 8 | 8 | 189 / 1 030 365 / 7 997 131 |

[Kontrola](scripts/check.py) počítá místní řádky v SSTable po čistém importu. Velikost na disku zahrnuje i indexy a může se lišit.

### Zabezpečení

`PasswordAuthenticator` ověřuje heslo, `CassandraAuthorizer` práva. Správce vytváří schéma, `olist_app` čte a zapisuje, `olist_readonly` pouze čte.

V [cassandra.yaml](config/cassandra.yaml) jsou povolené funkce v Javě a materializované pohledy. Funkce mohou zatížit server, proto je vytváří jen správce. Pohled `products_by_category` urychluje čtení podle kategorie za cenu další kopie dat.

## Případ užití

Cassandru jsem zvolil pro čtení položek jedné objednávky v daném pořadí a možnost volit počet potvrzení. V Redis bych pořadí řešil další strukturou, MongoDB by se hodilo spíš pro celou objednávku v jednom dokumentu.

## Výhody a nevýhody

Detail objednávky čtu z jediného oddílu. Při změně stavu ale musím aktualizovat `orders` i `orders_by_status`.

## CAP teorém a PACELC

Pro čtení i zápis používám `LOCAL_QUORUM` (2 ze 3). Při rozdělení sítě 2 + 1 pokračují dva uzly, osamocený požadavek odmítne. Volba odpovídá **PC/EC**: u košíku má přednost aktuální množství.

| Úroveň | Potřebné odpovědi | Čas stejného čtení v dotazu 2 |
|---|---:|---:|
| `ONE` | 1, může vrátit starší hodnotu | 2 008 µs |
| `LOCAL_QUORUM` | 2, čtení a zápis sdílejí alespoň jednu repliku | 3 394 µs |
| `ALL` | 3, výpadek jednoho stačí k chybě | 6 492 µs |

## Další specifika

Vše běží na jednom počítači. Proto neřeším druhé datové centrum, TLS ani výpadek celého stroje.

## Docker Compose

Všechny služby používají oficiální `cassandra:5.0.9`. Obsahuje server, `nodetool` i Python driver pro `cqlsh`.

| Služba | Start a účel | Paměť |
|---|---|---|
| `cassandra-1` | První uzel, CQL na `127.0.0.1:9042` | 2 GiB, halda 1 GiB |
| `cassandra-2`, `cassandra-3` | Každý čeká na předchozí `service_healthy`, dostupné jen uvnitř Dockeru | stejně na každý uzel |
| `cassandra-init` | Po třech `service_healthy` spustí [init.py](scripts/init.py) a skončí | 512 MiB |

```sh
# Připravenost CQL
nodetool info | grep -q 'Native Transport active: true'
```

Kontrola každých 10 s, timeout 10 s, 30 pokusů, úvodní lhůta 90 s. Na výchozí síti Compose se uzly oslovují jmény služeb (7000 mezi uzly, 9042 pro CQL).

Každý uzel má vlastní svazek `cassandra_1_data` až `cassandra_3_data` v `/var/lib/cassandra`. Data přežijí `docker compose down`.

<details>
<summary>Proměnné prostředí a inicializace</summary>

| [Nastavení v .env](.env.example) | Význam |
|---|---|
| `CASSANDRA_VERSION`, `CASSANDRA_PORT` | Verze obrazu a port na počítači |
| `CASSANDRA_CLUSTER_NAME`, `CASSANDRA_DC`, `CASSANDRA_RACK` | Název a umístění clusteru |
| `CASSANDRA_KEYSPACE`, `CASSANDRA_REPLICATION_FACTOR` | Prostor tabulek a počet kopií |
| `CASSANDRA_MEM_LIMIT`, `CASSANDRA_HEAP_SIZE`, `CASSANDRA_HEAP_NEWSIZE` | Limit, halda a mladá generace JVM |
| `CASSANDRA_SUPERUSER`, `CASSANDRA_INITIAL_PASSWORD`, `CASSANDRA_SUPERUSER_PASSWORD` | Správce, počáteční a nové heslo |
| `APP_USER`, `APP_PASSWORD`, `RO_USER`, `RO_PASSWORD` | Přihlášení pro zápis a pro čtení |
| `CONFIG_PATH`, `SCRIPTS_PATH`, `DATA_PATH` | Připojení konfigurace, skriptů a CSV jen ke čtení |

Při startu se konfigurace zkopíruje do `/etc/cassandra`, aby obraz mohl doplnit adresy. `init.py` změní tovární heslo, nastaví replikaci, role, tabulky, indexy, pohled a funkce.

`IF NOT EXISTS` zachová hotové objekty. Dokončené tabulky se evidují v `import_state`; při přerušení se řádky přepíšou pod stejným klíčem.

</details>

## Dataset

[Olist na Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), CC BY-NC-SA 4.0. Tři CSV v UTF-8, [verze knihoven](data/requirements.txt).

| Soubor | Řádků × sloupců | Co ukládám |
|---|---:|---|
| `olist_orders_dataset.csv` | 99 441 × 8 | ID a stav `text`, časy `timestamp` |
| `olist_order_items_dataset.csv` | 112 650 × 7 | ID `text`, pořadí `int`, cena a doprava v BRL `double` |
| `olist_products_dataset.csv` | 32 951 × 9 | Kategorie `text`, rozměry a váha `double`, počet fotek `int` |

Všechny položky mají objednávku i produkt, 775 objednávek nemá položku. Chybějící kategorii 610 produktů nahrazuji `neznama_kategorie` kvůli klíči pohledu. Dvě neznámé váhy nechávám prázdné.

## Dotazy

Rozkliknutím otázky zobrazíte příkazy a výstup. Docker spouštějte v terminálu, CQL v jedné relaci `cqlsh`.

```sh
docker compose exec cassandra-1 sh -c 'exec cqlsh -u "$CASSANDRA_SUPERUSER" -p "$CASSANDRA_SUPERUSER_PASSWORD"'
```

```sql
CONSISTENCY LOCAL_QUORUM;
```

<details>
<summary>1. Jak token určuje umístění objednávky?</summary>

`token(order_id)` spočítá token z ID objednávky, `nodetool ring` ukáže jeho rozsah. Při třech kopiích na třech uzlech má každý uzel 100 % dat.

```sh
docker compose exec cassandra-1 nodetool ring school_project
```

```sql
SELECT token(order_id) AS token_hodnota, order_id, status
FROM school_project.orders LIMIT 5;
```

Výřez: 1 ze 48 rozsahů a 1 z 5 objednávek.

```text
Address          Rack        Status State   Load            Owns                Token
172.20.0.2       rack1       Up     Normal  43.77 MiB       100.00%             -9178888271123600805
token_hodnota        | order_id                         | status
 -9222783253557307334 | 1e5ce0718c723a6d1a6b486ab15ac17e | delivered
```

</details>

<details>
<summary>2. Jak se mění odezva detailu objednávky s konzistencí?</summary>

`TRACING ON` měří stejný dotaz při čekání na jednu, dvě a tři repliky. Stav byl vždy `delivered`, čas v tomto měření rostl z 2,01 na 3,39 a 6,49 ms.

```sql
TRACING ON;
CONSISTENCY ONE;
SELECT order_id, status FROM school_project.orders
WHERE order_id = '1e5ce0718c723a6d1a6b486ab15ac17e';
CONSISTENCY LOCAL_QUORUM;
SELECT order_id, status FROM school_project.orders
WHERE order_id = '1e5ce0718c723a6d1a6b486ab15ac17e';
CONSISTENCY ALL;
SELECT order_id, status FROM school_project.orders
WHERE order_id = '1e5ce0718c723a6d1a6b486ab15ac17e';
TRACING OFF;
CONSISTENCY LOCAL_QUORUM;
```

Tři čtení, čas v µs (`source_elapsed`).

```text
Consistency level set to ONE.
 1e5ce0718c723a6d1a6b486ab15ac17e | delivered
Request complete | 2026-12-18 19:23:20.079008 | 172.20.0.2 |           2008 | 172.20.0.2
Consistency level set to LOCAL_QUORUM.
 1e5ce0718c723a6d1a6b486ab15ac17e | delivered
Request complete | 2026-12-18 19:23:20.088394 | 172.20.0.2 |           3394 | 172.20.0.2
Consistency level set to ALL.
 1e5ce0718c723a6d1a6b486ab15ac17e | delivered
Request complete | 2026-12-18 19:23:20.104492 | 172.20.0.2 |           6492 | 172.20.0.2
```

</details>

<details>
<summary>3. Co se stane s košíkem při výpadku druhého uzlu?</summary>

`UN` značí dostupný uzel, `DN` nedostupný. Při výpadku `ALL` selže, ale `LOCAL_QUORUM` změní množství z 1 na 3. Po návratu se změny mohou doručit ze zbývajících uzlů; po delším výpadku pomůže `nodetool repair`.

**Před výpadkem** – Docker v druhém terminálu.

```sh
docker compose exec cassandra-1 nodetool status school_project
```

```text
UN  172.20.0.3  51.82 MiB  16      100.0%
UN  172.20.0.2  51.86 MiB  16      100.0%
UN  172.20.0.4  37.28 MiB  16      100.0%
```

```sql
CONSISTENCY LOCAL_QUORUM;
INSERT INTO school_project.cart_sessions (customer_id, product_id, quantity)
VALUES ('vypadek', '30fe9c818bb5746a839886f256329d5e', 1);
SELECT customer_id, product_id, quantity FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
```

```text
customer_id | product_id                       | quantity
     vypadek | 30fe9c818bb5746a839886f256329d5e |        1
```

**Během výpadku** – pokračujte po zobrazení `DN`.

```sh
docker compose stop cassandra-2
docker compose exec cassandra-1 nodetool status school_project
```

```text
DN  172.20.0.3  51.82 MiB  16      100.0%
UN  172.20.0.2  51.86 MiB  16      100.0%
UN  172.20.0.4  51.87 MiB  16      100.0%
```

```sql
CONSISTENCY ALL;
SELECT customer_id, product_id, quantity FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
```

```text
Cannot achieve consistency level ALL
```

```sql
CONSISTENCY LOCAL_QUORUM;
UPDATE school_project.cart_sessions SET quantity = 3
WHERE customer_id = 'vypadek' AND product_id = '30fe9c818bb5746a839886f256329d5e';
SELECT customer_id, product_id, quantity FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
```

```text
customer_id | product_id                       | quantity
     vypadek | 30fe9c818bb5746a839886f256329d5e |        3
```

**Po návratu** – ověřte tři `UN` a dostupnost CQL.

```sh
docker compose start cassandra-2
docker compose exec cassandra-1 nodetool status school_project
```

```text
UN  172.20.0.3  52.15 MiB  16      100.0%
UN  172.20.0.2  51.86 MiB  16      100.0%
UN  172.20.0.4  51.87 MiB  16      100.0%
```

```sql
CONSISTENCY ALL;
SELECT customer_id, product_id, quantity FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
DELETE FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
CONSISTENCY LOCAL_QUORUM;
```

```text
customer_id | product_id                       | quantity
     vypadek | 30fe9c818bb5746a839886f256329d5e |        3
```

</details>

<details>
<summary>4. Které objednávky od října 2018 jsou stornované a který model je najde rychleji?</summary>

SAI hledá stav a čas napříč oddíly, `orders_by_status` čte jeden oddíl seřazený podle času. Oba dotazy našly stejná čtyři storna, v této trase za 570 a 5 ms.

```sql
TRACING ON;
SELECT order_id, purchase_timestamp FROM school_project.orders
WHERE status = 'canceled' AND purchase_timestamp >= '2018-10-01T00:00:00Z';
SELECT order_id, purchase_timestamp FROM school_project.orders_by_status
WHERE status = 'canceled' AND purchase_timestamp >= '2018-10-01T00:00:00Z';
TRACING OFF;
```

Výřez: první ze čtyř řádků a čas každého dotazu v µs.

```text
order_id                         | purchase_timestamp
 a2ac6dad85cf8af5b0afb510a240fe8c | 2018-10-03 18:55:29.000000+0000
Request complete | 2026-12-18 19:23:21.240535 | 172.20.0.2 |         569535 | 172.20.0.2
 order_id                         | purchase_timestamp
 10a045cdf6a5650c21e9cfeb60384c16 | 2018-10-17 17:30:18.000000+0000
Request complete | 2026-12-18 19:23:21.481127 | 172.20.0.2 |           5127 | 172.20.0.2
```

</details>

<details>
<summary>5. Kolik objednávek zůstalo v raných stavech a z jakého období jsou?</summary>

`IN` vybere tři stavy a `GROUP BY` pro každý spočítá objednávky a krajní časy nákupu. Z nich převažuje `processing` s 301 objednávkami.

```sql
SELECT status, count(*) AS pocet, min(purchase_timestamp) AS prvni,
       max(purchase_timestamp) AS posledni
FROM school_project.orders_by_status
WHERE status IN ('approved', 'created', 'processing')
GROUP BY status;
```

```text
status     | pocet | prvni                           | posledni
------------+-------+---------------------------------+---------------------------------
   approved |     2 | 2017-02-06 20:18:17.000000+0000 | 2017-04-25 01:25:34.000000+0000
    created |     5 | 2017-11-06 13:12:34.000000+0000 | 2018-02-09 17:21:04.000000+0000
 processing |   301 | 2016-10-05 22:44:13.000000+0000 | 2018-07-23 18:03:03.000000+0000

(3 rows)
```

</details>

<details>
<summary>6. Která ze dvou kategorií má více produktů a těžší maximum?</summary>

V pohledu je klíčem kategorie, takže `count` a `max` stačí provést ve dvou oddílech. `beleza_saude` má více produktů (2 444) i vyšší maximum (30 kg).

```sql
SELECT category_name, count(*) AS produkty, max(weight_g) AS maximum_g
FROM school_project.products_by_category
WHERE category_name IN ('perfumaria', 'beleza_saude')
GROUP BY category_name;
```

```text
category_name | produkty | maximum_g
---------------+----------+-----------
  beleza_saude |     2444 |     30000
    perfumaria |      868 |     16050

(2 rows)
```

</details>

<details>
<summary>7. Kolik korun by stála doprava a zboží první objednávky?</summary>

Funkce `brl_to_czk` násobí cenu i dopravu ukázkovým kurzem 5,35 Kč/BRL. U objednávky z dotazu 1 vyjde zboží na 2 567,47 Kč a doprava na 524,41 Kč.

```sql
SELECT order_item_id, freight_value, school_project.brl_to_czk(freight_value) AS doprava_czk,
       school_project.brl_to_czk(price) AS zbozi_czk
FROM school_project.order_items
WHERE order_id = '1e5ce0718c723a6d1a6b486ab15ac17e';
```

```text
order_item_id | freight_value | doprava_czk | zbozi_czk
---------------+---------------+-------------+-----------
             1 |         98.02 |     524.407 |  2567.465

(1 rows)
```

</details>

<details>
<summary>8. Jaká je průměrná hmotnost parfumerie a u kolika výrobků ji známe?</summary>

Vlastní agregace `avg_price` dělí součet počtem neprázdných hodnot. `count(weight_g)` se rovná `count(*)`: všech 868 výrobků má známou váhu, průměr je 529,26 g.

```sql
SELECT school_project.avg_price(weight_g) AS prumer_g, count(weight_g) AS zvazeno,
       count(*) AS celkem
FROM school_project.products_by_category WHERE category_name = 'perfumaria';
```

```text
prumer_g  | zvazeno | celkem
-----------+---------+--------
 529.25691 |     868 |    868

(1 rows)
```

</details>

<details>
<summary>9. Co obsahuje konec vícepoložkové objednávky po třetí položce?</summary>

Po výběru objednávky čtu pozice nad 3 v opačném pořadí (`DESC`). Na pozicích 6, 5 a 4 je stejný produkt, proto samotné ID produktu nestačí k rozlišení položek.

```sql
SELECT order_item_id, product_id, price, freight_value
FROM school_project.order_items
WHERE order_id = 'a4f79d60f934a1fdc35b009f9415a8b3' AND order_item_id > 3
ORDER BY order_item_id DESC;
```

```text
order_item_id | product_id                       | price | freight_value
---------------+----------------------------------+-------+---------------
             6 | 8eae309a711208a0e5e41e110cddb1ee |  20.5 |         22.93
             5 | 8eae309a711208a0e5e41e110cddb1ee |  20.5 |         22.93
             4 | 8eae309a711208a0e5e41e110cddb1ee |  20.5 |         22.93

(3 rows)
```

</details>

<details>
<summary>10. Které položky překračují 6 000 BRL a jaké jsou jejich ceny v Kč?</summary>

SAI vybere položky podle ceny bez znalosti objednávky a funkce převede cenu na Kč. Hranici překročily tři položky, nejdražší stojí 36 032,25 Kč.

```sql
SELECT order_id, price, school_project.brl_to_czk(price) AS cena_czk
FROM school_project.order_items WHERE price > 6000.0;
```

```text
order_id                         | price | cena_czk
----------------------------------+-------+----------
 f5136e38d1a14a4dbd87dff67da82701 |  6499 | 34769.65
 fefacc66af859508bf1a7934eab1e97f |  6729 | 36000.15
 0812eb902a67711a1cb742b3cdaa65ae |  6735 | 36032.25

(3 rows)
```

</details>

<details>
<summary>11. Které výrobky z parfumerie váží přes 3 kg?</summary>

SAI vybere kategorii a `ALLOW FILTERING` dovolí zkontrolovat hmotnost bez indexu. `LIMIT 4` ukáže čtyři shody bez řazení podle váhy.

```sql
SELECT product_id, category_name, weight_g FROM school_project.products
WHERE category_name = 'perfumaria' AND weight_g > 3000 LIMIT 4 ALLOW FILTERING;
```

```text
product_id                       | category_name | weight_g
----------------------------------+---------------+----------
 2800a94a39d630f1713089675b8350a9 |    perfumaria |     5750
 d6c69817b519edddbf1b289631b7160e |    perfumaria |     4800
 6a6ac21bea0794ba578bd5614699dcf3 |    perfumaria |     7650
 50847e645fcb3d38dee50e39e4c68c22 |    perfumaria |    16050

(4 rows)
```

</details>

<details>
<summary>12. Kolik storen připadá na horní úsek tokenového kruhu?</summary>

`token` omezí rozsah klíčů, index vybere storna a agregace vrátí počet a nejstarší nákup. Do tohoto rozsahu spadá 48 z 625 storen.

```sql
SELECT status, count(*) AS storna, min(purchase_timestamp) AS prvni_storno
FROM school_project.orders
WHERE token(order_id) > 8000000000000000000 AND status = 'canceled';
```

```text
status   | storna | prvni_storno
----------+--------+---------------------------------
 canceled |     48 | 2016-10-08 07:02:33.000000+0000

(1 rows)
```

</details>

<details>
<summary>13. Jak zabránit dvěma klientům ve změně stejné původní hodnoty?</summary>

`IF quantity = 1` provede změnu pouze při shodě původní hodnoty. První zápis uspěje, druhý najde množství 2 a vrátí `False`.

```sql
INSERT INTO school_project.cart_sessions (customer_id, product_id, quantity)
VALUES ('rezervace', '30fe9c818bb5746a839886f256329d5e', 1);
UPDATE school_project.cart_sessions SET quantity = 2
WHERE customer_id = 'rezervace' AND product_id = '30fe9c818bb5746a839886f256329d5e' IF quantity = 1;
UPDATE school_project.cart_sessions SET quantity = 2
WHERE customer_id = 'rezervace' AND product_id = '30fe9c818bb5746a839886f256329d5e' IF quantity = 1;
DELETE FROM school_project.cart_sessions WHERE customer_id = 'rezervace';
```

```text
[applied]
-----------
      True

 [applied] | quantity
-----------+----------
     False |        2
```

</details>

<details>
<summary>14. Jak dlouho ještě zůstane dočasná položka v košíku?</summary>

`USING TTL 120` nastaví životnost na dvě minuty. `TTL(quantity)` ukazuje pokles ze 120 na 119 sekund, po vypršení položka zmizí.

Druhé čtení spusťte s krátkým odstupem.

```sql
INSERT INTO school_project.cart_sessions (customer_id, product_id, quantity, added_at)
VALUES ('demo-zakaznik', '43267ceb81c34b7d49decd624671ccfa', 2, toTimestamp(now()))
USING TTL 120;
SELECT product_id, quantity, TTL(quantity) AS zbyva_sekund
FROM school_project.cart_sessions WHERE customer_id = 'demo-zakaznik';
SELECT product_id, quantity, TTL(quantity) AS zbyva_sekund
FROM school_project.cart_sessions WHERE customer_id = 'demo-zakaznik';
```

```text
product_id                       | quantity | zbyva_sekund
----------------------------------+----------+--------------
 43267ceb81c34b7d49decd624671ccfa |        2 |          120

(1 rows)

product_id                       | quantity | zbyva_sekund
----------------------------------+----------+--------------
 43267ceb81c34b7d49decd624671ccfa |        2 |          119

(1 rows)
```

</details>

<details>
<summary>15. Jak velkou část ceny objednávky tvoří doprava?</summary>

`GROUP BY order_id` spojí součty ceny a dopravy za šest položek. Doprava 56,04 BRL tvoří 23,75 % z celkových 235,98 BRL.

```sql
SELECT order_id, count(*) AS polozek, sum(price) AS cena_celkem,
       sum(freight_value) AS doprava_celkem
FROM school_project.order_items WHERE order_id = '58e7140d9d368a70076dc999a7a7bf85'
GROUP BY order_id;
```

```text
order_id                         | polozek | cena_celkem | doprava_celkem
----------------------------------+---------+-------------+----------------
 58e7140d9d368a70076dc999a7a7bf85 |       6 |      179.94 |          56.04

(1 rows)
```

</details>

## Závěr

Při výpadku jednoho uzlu šlo dál upravit košík. Tabulka podle stavu našla čtyři storna rychleji než SAI, ale 96 478 doručených objednávek je v jediném oddílu. Při růstu bych ho rozdělil po měsících.

## Prohlášení o použití AI

Asistent v IDE (model nezaznamenán) mi pomohl s návrhem Compose, importu a dotazů. OpenCode s OpenAI GPT-6.3 Astra upravil skripty, konfiguraci, analýzu, schéma a text a pomohl s testy. Bylo nutné opravit dvojí započítání souborů SAI a odstranit stahování driveru z PyPI při startu.

## Zdroje a nástroje

- [Apache Cassandra 5.0](https://cassandra.apache.org/doc/5.0/) a [Python driver](https://github.com/apache/cassandra-python-driver)
- Asistent v IDE (model nezaznamenán)
- [cqlsh – načtení driveru](https://github.com/apache/cassandra/blob/cassandra-5.0.9/bin/cqlsh.py)
- [Docker Compose](https://docs.docker.com/compose/how-tos/startup-order/) a [obraz Cassandra](https://hub.docker.com/_/cassandra)
- [Git](https://git-scm.com/), [Jupyter](https://jupyter.org/), [Matplotlib](https://matplotlib.org/), [NumPy](https://numpy.org/)
- [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
- [OpenAI GPT-6.3 Astra](https://openai.com/), [OpenCode](https://opencode.ai/)
- [pandas](https://pandas.pydata.org/), [Python](https://docs.python.org/3/), [Seaborn](https://seaborn.pydata.org/)
