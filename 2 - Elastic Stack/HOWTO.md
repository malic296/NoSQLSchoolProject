# Spuštění Elastic Stacku

Ověřeno na Linuxu x86_64 s Docker Engine a Docker Compose. Pro tuto část vyhraďte Dockeru alespoň 6 GB RAM na počítači s 16 GB a alespoň 10 GB volného místa pro obrazy, data a rezervu. Odhad: poprvé 3–10 minut podle připojení, s obrazy po `down` přibližně 1–3 minuty, nad již běžícími službami obvykle několik sekund.

```sh
git clone https://github.com/malic296/NoSQLSchoolProject.git
cd "NoSQLSchoolProject/2 - Elastic Stack"
cp .env.example .env
docker compose up -d
```

U staženého projektu začněte v adresáři této části. V PowerShellu použijte `Copy-Item .env.example .env`. Kopii vytvořte jen poprvé. CSV jsou připravená, `split_data.py` se při nasazení nepoužívá.

## Kontrola

```sh
docker compose logs -f kibana-setup
docker compose ps -a
```

1. `elasticsearch`, `kibana`, `logstash` jsou `healthy`. `es-setup` a `kibana-setup` mají `Exited (0)`. Při prvním startu log hlásí `Importováno 10 objektů`, při opakování zachová existující dashboard.
2. Na [localhost:5601](http://localhost:5601) se přihlaste jako `elastic` s `ELASTIC_PASSWORD` ze svého `.env`. V **Dashboards** otevřete [Letecká doprava v USA (2015)](http://localhost:5601/app/dashboards#/view/dashboard-letecka-doprava). Očekávejte osm panelů a počet 40 000. Časový rozsah se ukládá s dashboardem. V Discover nastavte 1.–3. ledna 2015.
3. V **Dev Tools → Console** spusťte:

   ```http
   GET _cat/indices/flights,airports,airlines?v
   GET _cat/shards/flights,airports,airlines?v
   GET _cat/allocation?v
   ```

   `flights` má 40 000 dokumentů, `airports` 322 a `airlines` 14. Tři primární shardy jsou `STARTED`, tři repliky `UNASSIGNED`. Na jednom uzlu je tedy `yellow` očekávaný stav. Další [dotazy](elk/queries/queries.txt) jsou ve formátu konzole.

`docker compose down` ponechá indexy, účty, dashboard i pozice čtení. Pro nové spuštění ponechte stejná hesla. Čistý test **odstraní obě datová úložiště včetně vlastních změn v Kibaně**:

```sh
docker compose down -v
docker compose up -d
```
