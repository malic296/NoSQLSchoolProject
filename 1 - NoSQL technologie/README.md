# Apache Cassandra 5.0.9 – objednávky Olist

## Úvod

Jak rychle najít položky jedné objednávky, jak vyhledat storna bez znalosti ID a co zůstane dostupné při výpadku? Na datech brazilského tržiště Olist porovnávám klíče tabulek, indexy SAI a replikaci. Součástí je [nasazení](HOWTO.md), [analýza CSV](data/analyza_dat.ipynb) a [15 příkladů](queries.txt). Pro lokální demonstraci stačí jeden počítač. Druhé datové centrum, TLS a trvalý monitoring by vyžadovaly další infrastrukturu; odolnost proti výpadku celého počítače zde neměřím.

## Architektura

![Tři uzly a jejich datové svazky, klient a import CSV](architektura.svg)

### Specifika konfigurace

- **Cluster a uzly.** Jeden `SchoolCluster`, datové centrum `dc1`, rack `rack1`. Tři rovnocenné uzly dovolují ztratit jeden proces a zachovat většinu. `cassandra-1` a `cassandra-2` jsou kontaktní body při objevování uzlů. Kterýkoliv uzel může být koordinátorem. `GossipingPropertyFileSnitch` bere polohu z konfigurace DC a racku.
- **Rozdělení a replikace.** Murmur3 převede klíč oddílu na 64bitový token. Každý uzel spravuje 16 virtuálních tokenů, tedy celkem 48 rozsahů. Více rozsahů na uzel usnadňuje rozdělení zátěže. Rozsah může zahrnovat mnoho oddílů. `NetworkTopologyStrategy` s `dc1: 3` ukládá každý oddíl na tři různé uzly. Při právě třech uzlech má proto každý 100 % dat. Kapacita pro unikátní data se neztrojnásobí. RF 2 by při většinovém zápisu vyžadoval oba uzly.
- **Zápis a perzistence.** Koordinátor odešle změnu všem třem replikám a import čeká na dvě potvrzení. Replika zapisuje do commit logu a paměťové memtable. Periodická synchronizace logu po 10 s snižuje počet synchronních zápisů, ale při náhlé ztrátě napájení lze ztratit poslední nesynchronizované změny. Flush vytváří neměnné SSTable na disku. Kompakce slučuje jejich verze. Po restartu uzel přehraje potřebnou část logu. Při chybě disku nebo logu politika `stop` zastaví obsluhu požadavků; `auto_snapshot` chrání před některými operacemi jako `TRUNCATE`, nikoli smazáním svazku.
- **Čtení.** Koordinátor vybere podle tokenu potřebné repliky. Čtení spojuje data z memtable a SSTable, případné různé verze se řeší podle časových značek. `order_items` má klíč `(order_id, order_item_id)`: první část nasměruje dotaz, druhá udržuje pořadí položek uvnitř oddílu. Samotné `product_id` by položky jednoho košíku rozptýlilo.
- **Indexy.** Čtyři `StorageAttachedIndex` pokrývají stav a čas nákupu v `orders`, cenu v `order_items` a kategorii v `products`. Jsou lokální k datům repliky. Pro občasný výběr podle ceny či kombinaci filtrů stačí. U často čteného seznamu storen se vyplatí `orders_by_status` s časem sestupně a ID jako rozlišením stejných časů. Index na každém sloupci by zvyšoval cenu zápisů; důsledek chybějícího indexu hmotnosti ukazuje dotaz 11.

### Distribuce dat

Výstup [kontroly](scripts/check.py) po čistém importu. V každém sloupci uzlu je **počet fyzických řádků / velikost na disku v MiB**. Poslední sloupce ukazují oddíly na prvním uzlu.

| Tabulka | cassandra-1 | cassandra-2 | cassandra-3 | Oddíly | min / průměr / max v B |
|---|---:|---:|---:|---:|---:|
| `products` | 32 951 / 5 | 32 951 / 5 | 32 951 / 5 | 32 951 | 74 / 111,9 / 143 |
| `orders` | 99 441 / 19 | 99 441 / 19 | 99 441 / 19 | 99 441 | 119 / 134,7 / 135 |
| `order_items` | 112 650 / 21 | 112 650 / 21 | 112 650 / 21 | 98 666 | 142 / 158,8 / 2 105 |
| `orders_by_status` | 99 441 / 8 | 99 441 / 8 | 99 441 / 8 | 8 | 189 / 1 030 537 / 7 998 370 |

`COUNT(*)` přes tři koordinátory s `ONE` ověřuje logický obsah, sám neprokazuje místní počet. Proto skript po `nodetool flush` čte také místní `*-Data.db` přes `sstablepartitions`, sčítá části stejného klíče a zvlášť uvádí diskovou metriku `system_views.disk_usage`. Velikosti oddílů před kompresí nelze přímo srovnávat se zaokrouhleným místem na disku včetně indexů. Po přepisech mohou SSTable do kompakce obsahovat více fyzických verzí. Měření platí pro neměnný import; košíky jsou zvlášť. Cassandra zde pracuje s rozsahy tokenů a oddíly, pojem chunk z MongoDB se neuplatní.

### Zabezpečení

`PasswordAuthenticator` ověřuje heslo, `CassandraAuthorizer` kontroluje oprávnění rolí spravovaných `CassandraRoleManager`. `CassandraNetworkAuthorizer` umožňuje řídit přístup do DC. Dvousekundové cache rolí, přihlašovacích údajů a práv omezují opakované čtení metadat; změna se může projevit s krátkým odstupem. `system_auth` má rovněž RF 3. Správce zakládá schéma, `olist_app` smí `SELECT` a `MODIFY`, `olist_readonly` pouze `SELECT`; obě role smějí spouštět funkce. [Ověření práv](HOWTO.md).

V [cassandra.yaml](config/cassandra.yaml) jsou povoleny `user_defined_functions_enabled` a `materialized_views_enabled`. Funkce v Javě běží v JVM databáze a mohou vyčerpat prostředky uzlu. Aplikační role nemají právo vytvářet vlastní kód. Experimentální pohled znamená další zápisy, místo na disku a možnost dočasně zastaralých dat. Používám jej pro málo měněný katalog, přístup k datům omezuji na školní síť Docker a lokální port.

## Případ užití

Položky se obvykle čtou jako detail jedné objednávky, stavové přehledy podle stavu a období. Cassandra umožňuje pro oba přístupy navrhnout fyzické pořadí předem. U Redis by bylo třeba vedle detailu udržovat např. seřazené množiny ID a řešit paměťový rozpočet. MongoDB by dobře posloužilo pro vnořené položky; zde je cílem porovnat oddíly, SAI a nastavitelné kvórum nad stejnými daty.

## Výhody a nevýhody

Výhodou je cílené čtení a možnost obsluhovat většinové požadavky při výpadku jednoho uzlu. Cena zahrnuje tři kopie, další tabulku a odpovědnost za její aktualizace. CQL nemá běžný relační `JOIN`. Změna stavu by vyžadovala odstranění starého a vložení nového řádku v `orders_by_status`. Import je statický, ukázky zápisů proto používají zvláštní `cart_sessions`.

## CAP teorém a PACELC

Pro běžná čtení a zápisy zde volím `LOCAL_QUORUM` (`scripts/init.py` a úvod příkladů). V jediném DC s RF 3 je R = W = 2 a R + W > 3. Dokončený zápis a následné čtení mají alespoň jednu společnou repliku. Při rozdělení 2 + 1 pokračuje většinová strana, menšinová nedosáhne kvóra. To odpovídá preferenci **PC/EC**: při rozdělení i za normálního provozu dávám přednost konzistenci. Překryv kvór sám neposkytuje linearizovatelnost souběžných změn; pro podmíněnou změnu používám LWT.

Při `ONE` pro čtení i zápis se preference posouvá k **PA/EL**. Obě strany mohou odpovědět, ale čtení z jiné repliky může před doručením zápisu vrátit starší verzi. `ALL` čeká na všechny tři. Dotaz 2 naměřil 2 008 / 3 394 / 6 492 µs pro ONE / LOCAL_QUORUM / ALL. Jde o jednotlivé časy koordinátoru. Dotaz 3 dokládá rozdíl při výpadku.

## Další specifika

Všechny uzly běží na jednom hostiteli a v jediném racku. V produkci by měly oddělené poruchové domény, TLS, zálohy a plánované opravy replik. Praktickým omezením je také 96 478 řádků ve stavu `delivered`; pro dlouhodobý provoz bych oddíl ohraničil měsícem nákupu.

## Docker Compose

| Služba | Obraz a účel | Prostředky |
|---|---|---|
| `cassandra-1`, `cassandra-2`, `cassandra-3` | Oficiální `cassandra:5.0.9` z Docker Hubu obsahuje server, `nodetool`, `cqlsh` a nástroje pro SSTable. | Limit 2 GiB na uzel, JVM 1 GiB, `HEAP_NEWSIZE` 256 MiB. Zbytek je rezerva mimo haldu. |
| `cassandra-init` | Lokální `school-olist-init:3.30.1` z [Dockerfile](Dockerfile), oficiální `python:3.13.18-slim` a `cassandra-driver==3.30.1`. Driver se instaluje při sestavení a další běhy využívají cache. | 512 MiB, po importu končí. |

- **Síť a data:** na bridge síti `cassandra` se služby oslovují jmény. Mezi uzly běží port 7000, CQL používá 9042, ven je vystaven pouze `127.0.0.1:9042` z prvního uzlu. Každý má oddělený svazek `cassandra_1_data` až `cassandra_3_data` v `/var/lib/cassandra`. Přežijí `down`. Konfiguraci připojenou jen pro čtení vstupní příkaz zkopíruje do `/etc/cassandra`, aby oficiální entrypoint mohl doplnit adresy. Skripty jsou dostupné v `/scripts`, init navíc čte `/data`.
- **Proměnné:** [.env.example](.env.example) určuje `CASSANDRA_VERSION`, `PYTHON_VERSION`, `CASSANDRA_DRIVER_VERSION`, `CASSANDRA_PORT`, `CASSANDRA_CLUSTER_NAME`, `CASSANDRA_DC`, `CASSANDRA_RACK`, `CASSANDRA_KEYSPACE`, `CASSANDRA_REPLICATION_FACTOR`, `CASSANDRA_MEM_LIMIT`, `CASSANDRA_HEAP_SIZE`, `CASSANDRA_HEAP_NEWSIZE`. `CASSANDRA_SUPERUSER` a `CASSANDRA_SUPERUSER_PASSWORD` jsou pro správu, dvojice `APP_USER`/`APP_PASSWORD` a `RO_USER`/`RO_PASSWORD` pro aplikační role. Volitelné `CONFIG_PATH`, `SCRIPTS_PATH`, `DATA_PATH` mění zdroje připojení. `CASSANDRA_INITIAL_PASSWORD` má výchozí hodnotu podle továrního jména správce.
- **Pořadí:** uzly startují 1 → 2 → 3, aby se nepřipojovaly souběžně. `service_healthy` ověřuje přes `nodetool info` řádek `Native Transport active: true` (interval a timeout 10 s, 30 pokusů, úvodní lhůta 90 s). Init čeká na všechny tři. Žádná další služba na něj nenavazuje.
- **Inicializace:** [init.py](scripts/init.py) ověřuje připojení, při prvním spuštění změní tovární heslo, nastaví RF pro `system_auth`, `system_distributed`, `system_traces` a `school_project`, role, tabulky, indexy, pohled a funkce. `IF NOT EXISTS` zachová existující objekty. Připravené příkazy zpracují bloky 5 000 řádků s nejvýše 64 souběžnými požadavky. Až po úspěchu uloží `import_state` počet a čas. Při přerušení se stejný primární klíč přepíše, dokončené soubory se přeskočí.

## Dataset

Tři soubory CSV v UTF-8 pocházejí z [Olist na Kaggle](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licence CC BY-NC-SA 4.0. [Notebook](data/analyza_dat.ipynb) obsahuje typy, četnosti, chybějící hodnoty, statistiky, grafy a kontrolu vazeb. Verze knihoven jsou v [requirements.txt](data/requirements.txt).

| CSV | Řádky × sloupce | Uložení |
|---|---:|---|
| `olist_orders_dataset.csv` | 99 441 × 8 | `orders`: ID, zákazník a stav jako `text`, časy jako `timestamp`. Výběr ze stejných řádků jde do `orders_by_status`. |
| `olist_order_items_dataset.csv` | 112 650 × 7 | `order_items`: ID jako `text`, pořadí `int`, cena a doprava v BRL jako `double`. Pro účetnictví by byl vhodnější `decimal`. |
| `olist_products_dataset.csv` | 32 951 × 9 | `products`: ID a kategorie `text`, rozměry a hmotnost `double`, počet fotografií `int`. `products_by_category` mění pořadí klíčů pro hledání podle kategorie. |

Všech 112 650 položek má známý produkt i objednávku. Naopak 775 objednávek nemá položku. U 610 produktů chybí kategorie, proto dostanou `neznama_kategorie`; dvě chybějící hmotnosti zůstávají prázdné. Prázdné časy nenahrazuji epochou. Import ponechává pole potřebná pro dotazy. Samostatné řádky položek umožňují rozsah i pořadí bez načítání celé kolekce uvnitř jedné buňky.

## Dotazy

Příkazy pro terminál spouštějte ze složky první části. Ostatní příkazy patří do stejné relace `cqlsh`. Použity jsou názvy ze vzorového nastavení. Nejdříve se připojte:

```sh
docker compose exec cassandra-1 sh -c 'exec cqlsh -u "$CASSANDRA_SUPERUSER" -p "$CASSANDRA_SUPERUSER_PASSWORD"'
```

```sql
CONSISTENCY LOCAL_QUORUM;
```

### 1. Jak token určuje umístění objednávky?

`nodetool ring` vypíše rozsahy, `token(order_id)` spočítá Murmur3 hash klíče konkrétního řádku. Z 48 rozsahů uvádím prvních pět a z objednávek pět. Adresy a hranice rozsahů se po čistém startu mohou změnit.

```sh
docker compose exec cassandra-1 nodetool ring school_project
```

```sql
SELECT token(order_id) AS token_hodnota, order_id, status
FROM school_project.orders LIMIT 5;
```

Výstup:

```text
Datacenter: dc1
==========
Address          Rack        Status State   Load            Owns                Token
                                                                                8888174041026575560
172.20.0.2       rack1       Up     Normal  43.77 MiB       100.00%             -9178888271123600805
172.20.0.4       rack1       Up     Normal  37.28 MiB       100.00%             -8814295112151450921
172.20.0.3       rack1       Up     Normal  12.54 MiB       100.00%             -8524269386007571687
172.20.0.3       rack1       Up     Normal  12.54 MiB       100.00%             -8097982884726442297
172.20.0.4       rack1       Up     Normal  37.28 MiB       100.00%             -7666971403795774213

token_hodnota        | order_id                         | status
----------------------+----------------------------------+-----------
 -9222783253557307334 | 1e5ce0718c723a6d1a6b486ab15ac17e | delivered
 -9222681938696834398 | 9100fae7ed5a8787b6d4a9e50ffbf273 | delivered
 -9222544066837826135 | cf8b06e3cb532f6045a05a87af095b50 | delivered
 -9222541838796735474 | bff04363f492d6a9314326851a1e4991 | delivered
 -9222541674856535478 | 7ebc5c60f532934ce55b3025203ebe5b | delivered

(5 rows)
```

**Význam:** Hash rozptýlí i časově blízké zápisy. Každý uzel má 16 tokenů. `Owns` zahrnuje repliky, takže při RF 3 na třech uzlech mají všechny 100 %. Tím se vysvětlují shodné počty z kontrolního skriptu.

### 2. Jak se mění odezva detailu objednávky s konzistencí?

U první objednávky z příkladu 1 měním jen požadovaný počet odpovědí. `TRACING ON` zaznamená kroky koordinátoru. Uvádím výsledky všech tří čtení a konce tras; `source_elapsed` je předposlední sloupec v µs.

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

Výstup:

```text
TRACING set to ON
Consistency level set to ONE.

 order_id                         | status
----------------------------------+-----------
 1e5ce0718c723a6d1a6b486ab15ac17e | delivered

(1 rows)

Tracing session: 7bd883d0-fb18-11f1-bfb3-2d7187638a03

Request complete | 2026-12-18 19:23:20.079008 | 172.20.0.2 |           2008 | 172.20.0.2

Consistency level set to LOCAL_QUORUM.

 order_id                         | status
----------------------------------+-----------
 1e5ce0718c723a6d1a6b486ab15ac17e | delivered

(1 rows)

Tracing session: 7bd9bc50-fb18-11f1-bfb3-2d7187638a03

Request complete | 2026-12-18 19:23:20.088394 | 172.20.0.2 |           3394 | 172.20.0.2

Consistency level set to ALL.

 order_id                         | status
----------------------------------+-----------
 1e5ce0718c723a6d1a6b486ab15ac17e | delivered

(1 rows)

Tracing session: 7bdbb820-fb18-11f1-bfb3-2d7187638a03

Request complete | 2026-12-18 19:23:20.104492 | 172.20.0.2 |           6492 | 172.20.0.2

TRACING set to OFF
Consistency level set to LOCAL_QUORUM.
```

**Význam:** Stav je vždy `delivered`. Jedna replika odpověděla za 2 008 µs, místní většina za 3 394 µs a všechny tři za 6 492 µs. Vyšší úroveň čeká na více odpovědí. Jde o pozorování, nikoli stabilní poměr výkonu; měření ovlivňují i trasování, cache a zátěž.

### 3. Co se stane s košíkem při výpadku druhého uzlu?

V prvním terminálu ponechte otevřený `cqlsh` na `cassandra-1`. Příkazy Dockeru spouštějte ve druhém. Před pokračováním ověřte uvedený stav přes `nodetool status`. Pokus používá vyhrazený košík `vypadek`.

**Před výpadkem: tři UN.**

```sh
docker compose exec cassandra-1 nodetool status school_project
```

```text
Datacenter: dc1
===============
Status=Up/Down
|/ State=Normal/Leaving/Joining/Moving
--  Address     Load       Tokens  Owns (effective)  Host ID                               Rack
UN  172.20.0.3  51.82 MiB  16      100.0%            d2fa02f2-e287-4ec9-b67b-3b213b03d9cd  rack1
UN  172.20.0.2  51.86 MiB  16      100.0%            6342c0d1-bb81-4641-a703-9b5167bea900  rack1
UN  172.20.0.4  37.28 MiB  16      100.0%            f7c2c86b-112b-4047-a67e-e07883f0baed  rack1
```

```sql
CONSISTENCY LOCAL_QUORUM;
INSERT INTO school_project.cart_sessions (customer_id, product_id, quantity)
VALUES ('vypadek', '30fe9c818bb5746a839886f256329d5e', 1);
SELECT customer_id, product_id, quantity FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
```

```text
Consistency level set to LOCAL_QUORUM.

 customer_id | product_id                       | quantity
-------------+----------------------------------+----------
     vypadek | 30fe9c818bb5746a839886f256329d5e |        1

(1 rows)
```

**Během výpadku: pokračujte, až se objeví DN. Chyba u ALL je očekávaná.**

```sh
docker compose stop cassandra-2
docker compose exec cassandra-1 nodetool status school_project
```

```text
Datacenter: dc1
===============
Status=Up/Down
|/ State=Normal/Leaving/Joining/Moving
--  Address     Load       Tokens  Owns (effective)  Host ID                               Rack
DN  172.20.0.3  51.82 MiB  16      100.0%            d2fa02f2-e287-4ec9-b67b-3b213b03d9cd  rack1
UN  172.20.0.2  51.86 MiB  16      100.0%            6342c0d1-bb81-4641-a703-9b5167bea900  rack1
UN  172.20.0.4  51.87 MiB  16      100.0%            f7c2c86b-112b-4047-a67e-e07883f0baed  rack1
```

```sql
CONSISTENCY ALL;
SELECT customer_id, product_id, quantity FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
```

```text
<stdin>:1:NoHostAvailable: ('Unable to complete the operation against any hosts', {<Host: 172.20.0.2:9042 dc1>: Unavailable('Error from server: code=1000 [Unavailable exception] message="Cannot achieve consistency level ALL" info={\'consistency\': \'ALL\', \'required_replicas\': 3, \'alive_replicas\': 2}')})
```

```sql
CONSISTENCY LOCAL_QUORUM;
UPDATE school_project.cart_sessions SET quantity = 3
WHERE customer_id = 'vypadek' AND product_id = '30fe9c818bb5746a839886f256329d5e';
SELECT customer_id, product_id, quantity FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
```

```text
Consistency level set to LOCAL_QUORUM.

 customer_id | product_id                       | quantity
-------------+----------------------------------+----------
     vypadek | 30fe9c818bb5746a839886f256329d5e |        3

(1 rows)
```

**Po návratu: pokračujte po obnovení tří UN a dostupnosti CQL.**

```sh
docker compose start cassandra-2
docker compose exec cassandra-1 nodetool status school_project
```

```text
Datacenter: dc1
===============
Status=Up/Down
|/ State=Normal/Leaving/Joining/Moving
--  Address     Load       Tokens  Owns (effective)  Host ID                               Rack
UN  172.20.0.3  52.15 MiB  16      100.0%            d2fa02f2-e287-4ec9-b67b-3b213b03d9cd  rack1
UN  172.20.0.2  51.86 MiB  16      100.0%            6342c0d1-bb81-4641-a703-9b5167bea900  rack1
UN  172.20.0.4  51.87 MiB  16      100.0%            f7c2c86b-112b-4047-a67e-e07883f0baed  rack1
```

```sql
CONSISTENCY ALL;
SELECT customer_id, product_id, quantity FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
DELETE FROM school_project.cart_sessions WHERE customer_id = 'vypadek';
CONSISTENCY LOCAL_QUORUM;
```

```text
Consistency level set to ALL.

 customer_id | product_id                       | quantity
-------------+----------------------------------+----------
     vypadek | 30fe9c818bb5746a839886f256329d5e |        3

(1 rows)
Consistency level set to LOCAL_QUORUM.
```

**Význam:** `UN` znamená Up/Normal, `DN` Down/Normal. Při výpadku zbývají dvě repliky. `ALL` vyžaduje tři a selže, `LOCAL_QUORUM` stačí dvě, takže změna z 1 na 3 projde. Po návratu uzlu uspěje i `ALL`. Koordinátor může pro krátký výpadek ukládat odložené změny (hints); `max_hint_window: 3h` omezuje jejich vytváření. Při čtení může rozdíly opravit read repair. Samotný výstup nerozlišuje mechanismus obnovy. Po delším výpadku je nutná kontrola a oprava replik (`nodetool repair`). Při ztrátě dvou uzlů kvórum chybí; ONE připouští starší data a vyžaduje funkční přihlášení.

### 4. Které objednávky od října 2018 jsou stornované a který model je najde rychleji?

Stejný výběr měřím dvakrát s `LOCAL_QUORUM`. První dotaz využije SAI na stavu a čase; bez klíče objednávky může procházet více rozsahů tokenů. Druhý zná oddíl `canceled` a hledá rozsah v prvním řadicím sloupci. Z tras ponechávám poslední řádek každého měření.

```sql
TRACING ON;
SELECT order_id, purchase_timestamp FROM school_project.orders
WHERE status = 'canceled' AND purchase_timestamp >= '2018-10-01T00:00:00Z';
SELECT order_id, purchase_timestamp FROM school_project.orders_by_status
WHERE status = 'canceled' AND purchase_timestamp >= '2018-10-01T00:00:00Z';
TRACING OFF;
```

Výstup:

```text
TRACING set to ON

 order_id                         | purchase_timestamp
----------------------------------+---------------------------------
 a2ac6dad85cf8af5b0afb510a240fe8c | 2018-10-03 18:55:29.000000+0000
 b059ee4de278302d550a3035c4cdb740 | 2018-10-16 20:16:02.000000+0000
 616fa7d4871b87832197b2a137a115d2 | 2018-10-01 15:30:09.000000+0000
 10a045cdf6a5650c21e9cfeb60384c16 | 2018-10-17 17:30:18.000000+0000

(4 rows)

Tracing session: 7c3326f0-fb18-11f1-bfb3-2d7187638a03

Request complete | 2026-12-18 19:23:21.240535 | 172.20.0.2 |         569535 | 172.20.0.2


 order_id                         | purchase_timestamp
----------------------------------+---------------------------------
 10a045cdf6a5650c21e9cfeb60384c16 | 2018-10-17 17:30:18.000000+0000
 b059ee4de278302d550a3035c4cdb740 | 2018-10-16 20:16:02.000000+0000
 a2ac6dad85cf8af5b0afb510a240fe8c | 2018-10-03 18:55:29.000000+0000
 616fa7d4871b87832197b2a137a115d2 | 2018-10-01 15:30:09.000000+0000

(4 rows)

Tracing session: 7cadfc40-fb18-11f1-bfb3-2d7187638a03

Request complete | 2026-12-18 19:23:21.481127 | 172.20.0.2 |           5127 | 172.20.0.2

TRACING set to OFF
```

**Význam:** Oba dotazy našly tatáž čtyři ID. SAI zde trval 569 535 µs, samostatná tabulka 5 127 µs a vrací nejnovější storna jako první. Jeden běh nelze zobecnit. Odstranění obou SAI by první dotaz bez filtrování znemožnilo; druhý by fungoval dál, ale aplikace musí udržovat obě tabulky.

### 5. Kolik objednávek zůstalo v raných stavech a z jakého období jsou?

`IN` určí tři konkrétní oddíly. `GROUP BY` po klíči oddílu umožní pro každý stav spočítat počet a krajní časy nákupu. Varování upozorňuje, že agregace vyžaduje více oddílů.

```sql
SELECT status, count(*) AS pocet, min(purchase_timestamp) AS prvni,
       max(purchase_timestamp) AS posledni
FROM school_project.orders_by_status
WHERE status IN ('approved', 'created', 'processing')
GROUP BY status;
```

Výstup:

```text
status     | pocet | prvni                           | posledni
------------+-------+---------------------------------+---------------------------------
   approved |     2 | 2017-02-06 20:18:17.000000+0000 | 2017-04-25 01:25:34.000000+0000
    created |     5 | 2017-11-06 13:12:34.000000+0000 | 2018-02-09 17:21:04.000000+0000
 processing |   301 | 2016-10-05 22:44:13.000000+0000 | 2018-07-23 18:03:03.000000+0000

(3 rows)

Warnings :
Aggregation query used on multiple partition keys (IN restriction)
```

**Význam:** Stav `processing` má 301 objednávek, `created` jen pět a `approved` dvě. Jde o rozložení v posledním snímku dat. Čas nákupu neudává délku pobytu ve stavu.

### 6. Která ze dvou kategorií má více produktů a těžší maximum?

Pohled `products_by_category` mění klíč z ID produktu na kategorii a řadí podle ID. `IN` omezuje čtení na dvě kategorie, `count` a `max` vracejí souhrn každé. Databáze aktualizuje pohled při změně `products`; do `orders_by_status` naopak zapisuje přímo import.

```sql
SELECT category_name, count(*) AS produkty, max(weight_g) AS maximum_g
FROM school_project.products_by_category
WHERE category_name IN ('perfumaria', 'beleza_saude')
GROUP BY category_name;
```

Výstup:

```text
category_name | produkty | maximum_g
---------------+----------+-----------
  beleza_saude |     2444 |     30000
    perfumaria |      868 |     16050

(2 rows)

Warnings :
Aggregation query used on multiple partition keys (IN restriction)
```

**Význam:** `beleza_saude` má 2 444 produktů a maximum 30 kg, `perfumaria` 868 a 16,05 kg. Maximum samo neříká, jak těžký je běžný výrobek; to zkoumá příklad 8.

### 7. Kolik korun by stála doprava a zboží první objednávky?

`order_id` vybere oddíl položek objednávky z příkladu 1. UDF `brl_to_czk` z `init.py` přijme `double`, zachová `NULL` a jinak násobí ukázkovým kurzem 5,35 Kč/BRL. Volám ji samostatně pro dopravu i cenu.

```sql
SELECT order_item_id, freight_value, school_project.brl_to_czk(freight_value) AS doprava_czk,
       school_project.brl_to_czk(price) AS zbozi_czk
FROM school_project.order_items
WHERE order_id = '1e5ce0718c723a6d1a6b486ab15ac17e';
```

Výstup:

```text
order_item_id | freight_value | doprava_czk | zbozi_czk
---------------+---------------+-------------+-----------
             1 |         98.02 |     524.407 |  2567.465

(1 rows)
```

**Význam:** Doprava 98,02 BRL vychází přibližně na 524,41 Kč, zboží na 2 567,47 Kč. Kurz je pevný pro demonstraci výpočtu v databázi, nejde o historické vyúčtování.

### 8. Jaká je průměrná hmotnost parfumerie a u kolika výrobků ji známe?

Vlastní agregace `avg_price(double)` je přes název použitelná na libovolné hodnoty typu double. `INITCOND (0, 0.0)` zahájí dvojici počet a součet. `avg_state` vynechá NULL, jinak zvýší obě složky. `avg_final` je vydělí, při nulovém počtu vrací 0. `count(weight_g)` proto kontroluji proti `count(*)`.

```sql
SELECT school_project.avg_price(weight_g) AS prumer_g, count(weight_g) AS zvazeno,
       count(*) AS celkem
FROM school_project.products_by_category WHERE category_name = 'perfumaria';
```

Výstup:

```text
prumer_g  | zvazeno | celkem
-----------+---------+--------
 529.25691 |     868 |    868

(1 rows)
```

**Význam:** Všech 868 produktů má známou hmotnost, průměr činí 529,26 g. Maximum 16,05 kg z předchozího srovnání je mnohonásobně vyšší. Výpočet na koordinátoru je zde omezen na jedinou kategorii.

### 9. Co obsahuje konec vícepoložkové objednávky po třetí položce?

Rovnost `order_id` určí oddíl. Na řadicím sloupci `order_item_id` lze následně vybrat rozsah a obrátit směr čtení proti výchozímu `ASC`. Bez vymezení oddílu nelze tímto způsobem globálně třídit celý obchod.

```sql
SELECT order_item_id, product_id, price, freight_value
FROM school_project.order_items
WHERE order_id = 'a4f79d60f934a1fdc35b009f9415a8b3' AND order_item_id > 3
ORDER BY order_item_id DESC;
```

Výstup:

```text
order_item_id | product_id                       | price | freight_value
---------------+----------------------------------+-------+---------------
             6 | 8eae309a711208a0e5e41e110cddb1ee |  20.5 |         22.93
             5 | 8eae309a711208a0e5e41e110cddb1ee |  20.5 |         22.93
             4 | 8eae309a711208a0e5e41e110cddb1ee |  20.5 |         22.93

(3 rows)
```

**Význam:** Pozice 6, 5 a 4 obsahují stejný produkt, pokaždé za 20,50 BRL. Identifikátor produktu by jako druhá složka klíče opakované kusy sloučil.

### 10. Které položky překračují 6 000 BRL a jaké jsou jejich ceny v Kč?

Číselný SAI `order_items_price_sai` umožňuje rozsah nad cenou bez znalosti ID objednávky. UDF přepočte nalezené hodnoty. Bez indexu by toto hledání napříč oddíly vyžadovalo filtrování.

```sql
SELECT order_id, price, school_project.brl_to_czk(price) AS cena_czk
FROM school_project.order_items WHERE price > 6000.0;
```

Výstup:

```text
order_id                         | price | cena_czk
----------------------------------+-------+----------
 f5136e38d1a14a4dbd87dff67da82701 |  6499 | 34769.65
 fefacc66af859508bf1a7934eab1e97f |  6729 | 36000.15
 0812eb902a67711a1cb742b3cdaa65ae |  6735 | 36032.25

(3 rows)
```

**Význam:** Pouze tři položky překročily hranici. Nejvyšší cena 6 735 BRL odpovídá 36 032,25 Kč. Pořadí výsledku není řazení podle ceny.

### 11. Které výrobky z parfumerie váží přes 3 kg?

SAI na `category_name` zúží výběr, ale `weight_g` index nemá. `ALLOW FILTERING` dovolí ověřit zbytek podmínky čtením kandidátů. `LIMIT 4` omezuje počet výsledků, nikoli nutně objem přečtených dat.

```sql
SELECT product_id, category_name, weight_g FROM school_project.products
WHERE category_name = 'perfumaria' AND weight_g > 3000 LIMIT 4 ALLOW FILTERING;
```

Výstup:

```text
product_id                       | category_name | weight_g
----------------------------------+---------------+----------
 2800a94a39d630f1713089675b8350a9 |    perfumaria |     5750
 d6c69817b519edddbf1b289631b7160e |    perfumaria |     4800
 6a6ac21bea0794ba578bd5614699dcf3 |    perfumaria |     7650
 50847e645fcb3d38dee50e39e4c68c22 |    perfumaria |    16050

(4 rows)
```

**Význam:** Mezi čtyřmi ukázkami je i 16 050 g. Nejde o čtyři nejtěžší produkty. Pro pravidelný výběr by dával smysl klíč `(category_name, weight_g, product_id)` nebo další SAI.

### 12. Kolik storen připadá na horní úsek tokenového kruhu?

Kombinuji dolní mez `token(order_id)` s indexem stavu. `count` a `min` vrátí počet a nejstarší nákup v tomto úseku. Číslo 8 × 10¹⁸ je hranice hashů, nikoli čas nebo ID uzlu.

```sql
SELECT status, count(*) AS storna, min(purchase_timestamp) AS prvni_storno
FROM school_project.orders
WHERE token(order_id) > 8000000000000000000 AND status = 'canceled';
```

Výstup:

```text
status   | storna | prvni_storno
----------+--------+---------------------------------
 canceled |     48 | 2016-10-08 07:02:33.000000+0000

(1 rows)
```

**Význam:** V daném úseku je 48 z celkových 625 storen. Při paralelní dávkové analýze lze přidat horní mez a rozdělit kruh na nepřekrývající se části. Při RF 3 není tento výsledek počtem storen na jednom fyzickém uzlu.

### 13. Jak zabránit dvěma klientům ve změně stejné původní hodnoty?

V testovacím košíku nastavím množství 1. Dvakrát odešlu shodný podmíněný zápis. `IF` spouští lehkou transakci (LWT), která přes Paxos zajistí dohodu pro tento oddíl. Poslední příkaz uklidí testovací data.

```sql
INSERT INTO school_project.cart_sessions (customer_id, product_id, quantity)
VALUES ('rezervace', '30fe9c818bb5746a839886f256329d5e', 1);
UPDATE school_project.cart_sessions SET quantity = 2
WHERE customer_id = 'rezervace' AND product_id = '30fe9c818bb5746a839886f256329d5e' IF quantity = 1;
UPDATE school_project.cart_sessions SET quantity = 2
WHERE customer_id = 'rezervace' AND product_id = '30fe9c818bb5746a839886f256329d5e' IF quantity = 1;
DELETE FROM school_project.cart_sessions WHERE customer_id = 'rezervace';
```

Výstup:

```text
[applied]
-----------
      True

 [applied] | quantity
-----------+----------
     False |        2
```

**Význam:** První pokus vrátí `True`, druhý `False` a aktuální množství 2. Druhý klient tak pozná zastaralý předpoklad. Další komunikace mezi replikami se vyplácí při souběhu; běžné zápisy téže hodnoty by tento protokol obcházely.

### 14. Jak dlouho ještě zůstane dočasná položka v košíku?

`USING TTL 120` nastaví životnost zapisovaných hodnot na dvě minuty. `toTimestamp(now())` zaznamená vložení a `TTL(quantity)` ukáže zbývající sekundy. Spusťte druhé čtení s krátkým odstupem.

```sql
INSERT INTO school_project.cart_sessions (customer_id, product_id, quantity, added_at)
VALUES ('demo-zakaznik', '43267ceb81c34b7d49decd624671ccfa', 2, toTimestamp(now()))
USING TTL 120;
SELECT product_id, quantity, TTL(quantity) AS zbyva_sekund
FROM school_project.cart_sessions WHERE customer_id = 'demo-zakaznik';
SELECT product_id, quantity, TTL(quantity) AS zbyva_sekund
FROM school_project.cart_sessions WHERE customer_id = 'demo-zakaznik';
```

Výstup:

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

**Význam:** Zbývající doba se v ukázce změnila ze 120 na 119 s. Po vypršení nejsou hodnoty viditelné, jejich fyzické odstranění závisí na kompakci. TTL je vlastnost hodnot, takže novým zápisem bez TTL lze dobu života změnit.

### 15. Jak velkou část ceny objednávky tvoří doprava?

Po výběru oddílu sdružím položky podle `order_id`. Vestavěné agregace spočítají řádky a zvlášť sečtou cenu a dopravu v BRL. Seskupení sleduje prefix primárního klíče.

```sql
SELECT order_id, count(*) AS polozek, sum(price) AS cena_celkem,
       sum(freight_value) AS doprava_celkem
FROM school_project.order_items WHERE order_id = '58e7140d9d368a70076dc999a7a7bf85'
GROUP BY order_id;
```

Výstup:

```text
order_id                         | polozek | cena_celkem | doprava_celkem
----------------------------------+---------+-------------+----------------
 58e7140d9d368a70076dc999a7a7bf85 |       6 |      179.94 |          56.04

(1 rows)
```

**Význam:** Šest položek stojí 179,94 BRL, doprava 56,04 BRL. Celkem je to 235,98 BRL. Doprava představuje 31,14 % ceny zboží, ale 23,75 % celkových nákladů.

## Závěr

Při výpadku jednoho uzlu zůstal košík dostupný s většinovou konzistencí. U storen v říjnu vrátily oba modely stejná čtyři ID; časově uspořádaná tabulka měla při měření kratší odezvu. Přínos cíleného čtení je vykoupen dalším zápisem a nerovnoměrnými oddíly. Dalším krokem by bylo porovnat měsíční oddíly a opakovat měření na samostatných strojích.

## Prohlášení o použití AI

Původní návrh využil asistenta v IDE (model nezaznamenán) pro Compose, import a návrhy dotazů. Při revizi byl použit OpenCode s OpenAI GPT-6.3 Astra pro úpravy konfigurace a skriptů, analýzu, ověření dotazů, schéma a text. Původní popis chybně uváděl `SimpleStrategy` a `ONE`. Při ověřování bylo také nutné zpřesnit výběr `*-Data.db`, protože širší vzor zahrnul soubory SAI a zdvojil počty. Srovnání indexu a tabulky nyní používá totožný interval místo dvou různých vzorků `LIMIT`.

## Zdroje a nástroje

- [Apache Cassandra 5.0 – architektura, CQL, SAI, správa](https://cassandra.apache.org/doc/5.0/) a [Python driver](https://github.com/apache/cassandra-python-driver)
- [Docker Compose – pořadí startu](https://docs.docker.com/compose/how-tos/startup-order/), [Cassandra](https://hub.docker.com/_/cassandra), [Python](https://hub.docker.com/_/python)
- [Git](https://git-scm.com/) a [Jupyter](https://jupyter.org/)
- [Matplotlib](https://matplotlib.org/) a [NumPy](https://numpy.org/)
- [Olist – Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
- [OpenAI – GPT-6.3 Astra](https://openai.com/), [OpenCode](https://opencode.ai/) a původní asistent v IDE
- [pandas](https://pandas.pydata.org/), [Python](https://docs.python.org/3/) a [Seaborn](https://seaborn.pydata.org/)
