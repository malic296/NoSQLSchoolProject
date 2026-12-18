# Semestrální práce – NoSQL databáze a Elastic Stack

Jméno a příjmení: Jan Málek

Kód studenta: STxxxxx

Studijní program:

Předmět (název a zkratka):

Akademický rok: 2026/2027

Zvolená NoSQL databáze (Redis / MongoDB / Apache Cassandra): **Apache Cassandra**

Téma 1. části: Brazilská e-commerce platforma Olist – objednávky, položky objednávek a produkty v distribuovaném wide-column storu

Téma 2. části: Letecká doprava v USA (2015) – lety, letiště a aerolinky v Elastic Stacku

## Struktura repozitáře

| Cesta | Obsah | Hotovo |
|---|---|---|
| `1 - NoSQL technologie/data/` | datové soubory, Jupyter notebook s analýzou dat a `requirements.txt` | ☑ |
| `1 - NoSQL technologie/docker-compose.yml` | spuštění celého řešení 1. části jedním příkazem | ☑ |
| `1 - NoSQL technologie/.env.example` | vzor konfigurace a přihlašovacích údajů | ☑ |
| `1 - NoSQL technologie/HOWTO.md` | postup nasazení řešení | ☑ |
| `1 - NoSQL technologie/queries.txt` | 15 příkladů včetně výpadku, trasování a UDF/UDA | ☑ |
| `1 - NoSQL technologie/scripts/` | inicializační skripty a kontrolní skript (`check.py`) | ☑ |
| [1. část](1%20-%20NoSQL%20technologie/README.md) | popis řešení, schéma a dotazy | ☑ |
| `2 - Elastic Stack/data/` | datové soubory, Jupyter notebook s analýzou dat a `requirements.txt` | ☑ |
| `2 - Elastic Stack/docker-compose.yml` | spuštění celého řešení 2. části jedním příkazem | ☑ |
| `2 - Elastic Stack/.env.example` | vzor konfigurace a přihlašovacích údajů | ☑ |
| `2 - Elastic Stack/elk/` | konfigurační a doplňkové soubory řešení Elastic Stack | ☑ |
| `2 - Elastic Stack/HOWTO.md` | postup nasazení řešení | ☑ |
| [2. část](2%20-%20Elastic%20Stack/README.md) | popis dat, konfigurace a dotazů | ☑ |
| `2 - Elastic Stack/results/` | export NDJSON a snímek všech osmi vizualizací | ☑ |
| [Tvorba vizualizací](2%20-%20Elastic%20Stack/results/HOWTO.md) | postup v Lens | ☑ |
| [Výsledky](2%20-%20Elastic%20Stack/results/README.md) | výklad jednotlivých panelů | ☑ |
| `.gitignore` | obsahuje minimálně `.env` | ☑ |

## Spuštění

Každá část se spouští samostatně ze své složky:

```
cd "1 - NoSQL technologie"
cp .env.example .env
docker compose up -d
```

Ve Windows PowerShell vytvořte `.env` příkazem `Copy-Item .env.example .env`. Postup pro 2. část je stejný ve složce `2 - Elastic Stack`. Podrobnosti: [spuštění Cassandry](1%20-%20NoSQL%20technologie/HOWTO.md) a [spuštění Elastic Stacku](2%20-%20Elastic%20Stack/HOWTO.md).

## Pravidla práce s repozitářem

- Soubor `.env` do repozitáře nepatří, odevzdává se pouze `.env.example` se zkušebními hodnotami.
- Jednotlivý soubor nesmí přesáhnout 100 MB.
- Skripty spouštěné v kontejnerech (`*.sh`) musí mít konce řádků LF, jinak se v Linuxu nespustí. Nastavení je v souboru `.gitattributes`.
- Před odevzdáním ověřte v obou částech čisté spuštění příkazem `docker compose down -v && docker compose up -d`.
