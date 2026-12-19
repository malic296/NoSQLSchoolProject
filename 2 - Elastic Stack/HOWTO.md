# Spuštění Elastic Stacku

Linux x86_64, Docker Compose, alespoň 6 GB RAM pro Docker a 10 GB na disku. Odhad se stažením obrazů 3–10 minut, po `down` 1–3 minuty, při opakovaném `up` několik sekund.

```sh
git clone https://github.com/malic296/NoSQLSchoolProject.git
cd "NoSQLSchoolProject/2 - Elastic Stack"
cp .env.example .env       # Jen poprvé
docker compose up -d
```

V PowerShellu místo `cp` použijte `Copy-Item .env.example .env`.

## Kontrola

```sh
docker compose logs -f kibana-setup   # Poprvé: Importováno 10 objektů.
docker compose ps -a                  # 3× healthy, oba setupy Exited (0)
```

Otevřete [dashboard v Kibaně](http://localhost:5601/app/dashboards#/view/dashboard-letecka-doprava). Přihlaste se jako `elastic` s `ELASTIC_PASSWORD` z `.env`. Uvidíte osm panelů a 40 000 letů.

V **Dev Tools → Console** spusťte:

```http
GET _cat/indices/flights,airports,airlines?v
GET _cat/shards/flights,airports,airlines?v
GET _cat/allocation?v
```

| flights | airports | airlines | Primární shardy | Repliky |
|---:|---:|---:|---|---|
| 40 000 | 322 | 14 | 3× STARTED | 3× UNASSIGNED |

`yellow` je na jednom uzlu očekávaný stav. [Další dotazy](elk/queries/queries.txt).

## Čistý start

```sh
docker compose down -v   # Smaže data i úpravy dashboardu
docker compose up -d
```
