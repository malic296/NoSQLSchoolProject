# Spuštění Cassandry

Ověřeno na Linuxu x86_64 s Docker Engine a zásuvným modulem Docker Compose. Pro samostatný běh vyhraďte Dockeru alespoň 8 GB RAM na počítači s 16 GB. První sestavení potřebuje internet pro obrazy a Python driver. Data jsou v repozitáři. Počítejte přibližně s 5–10 minutami při prvním importu, 2–4 minutami po `down` a sekundami až desítkami sekund při opakovaném `up` nad běžícími uzly.

```sh
git clone https://github.com/malic296/NoSQLSchoolProject.git
cd "NoSQLSchoolProject/1 - NoSQL technologie"
cp .env.example .env
docker compose up -d
```

Máte-li projekt stažený, začněte v adresáři této části. V PowerShellu použijte `Copy-Item .env.example .env`. Kopii vytvářejte jen poprvé. Další kroky slouží pouze ke kontrole.

```sh
docker compose logs -f cassandra-init
docker compose ps -a
docker compose exec cassandra-1 python3 /scripts/check.py
docker compose exec cassandra-2 python3 /scripts/check.py
docker compose exec cassandra-3 python3 /scripts/check.py
```

- Poslední zpráva importu je `inicializace dokoncena`. `cassandra-init` skončí s kódem 0. Tři databázové služby mají stav `healthy`.
- `nodetool status` ukazuje třikrát `UN`, 16 tokenů na uzel, `Owns` 100 % pro `school_project`. Dále se vypíše 48 tokenů a role.
- Každý běh skriptu zkontroluje logické počty přes všechny tři koordinátory. Sekce 6 měří fyzická data právě toho uzlu, ve kterém příkaz běží. Po čistém importu očekávejte na každém uzlu 32 951 produktů, 99 441 objednávek, 112 650 položek a 99 441 řádků podle stavu. Kontrolu provádějte po importu, mimo simulaci výpadku.

Pro [dotazy](queries.txt) otevřete `cqlsh` uvnitř prvního uzlu. Heslo se načte z prostředí kontejneru:

```sh
docker compose exec cassandra-1 sh -c 'exec cqlsh -u "$CASSANDRA_SUPERUSER" -p "$CASSANDRA_SUPERUSER_PASSWORD"'
```

Pro ruční ověření práv použijte `docker compose exec cassandra-1 cqlsh -u olist_readonly` a po výzvě zadejte `RO_PASSWORD`. `SELECT * FROM school_project.products LIMIT 1;` projde, `DELETE FROM school_project.cart_sessions WHERE customer_id = 'test-prav';` skončí `Unauthorized`. Stejný příkaz s `olist_app` a `APP_PASSWORD` projde.

`docker compose down` ponechá datové svazky. Při dalším `docker compose up -d` zachovejte stejné přihlašovací údaje. Čistý test **smaže všechna data této části**:

```sh
docker compose down -v
docker compose up -d
```
