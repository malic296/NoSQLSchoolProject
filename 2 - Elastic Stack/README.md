# Letecká doprava v USA · Elastic Stack 9.5.0

[Spuštění](HOWTO.md) · [Analýza CSV](data/analyza_dat.ipynb) · [Dotazy](elk/queries/queries.txt) · [Dashboard](results/README.md)

## Úvod

Porovnávám zpoždění a rušení letů podle letišť a dopravců. Vzorek pokrývá jen 1.–3. leden 2015, takže z něj nelze hodnotit celý rok.

## Data

### Zdroje a formát

[U.S. DOT – 2015 Flight Delays and Cancellations](https://www.kaggle.com/datasets/usdot/flight-delays). Každá kolekce má dvě CSV v UTF-8 s hlavičkou a oddělovačem čárkou.

| Zdroj → index | Soubory v `data/` | Řádky | Licence |
|---|---|---:|---|
| `flights.csv` → `flights` | `kolekce1_flights_part1.csv`, `kolekce1_flights_part2.csv` | 2 × 20 000 | CC0 |
| `airports.csv` → `airports` | `kolekce2_airports_part1.csv`, `kolekce2_airports_part2.csv` | 2 × 161 | CC0 |
| `airlines.csv` → `airlines` | `kolekce3_airlines_part1.csv`, `kolekce3_airlines_part2.csv` | 2 × 7 | CC0 |

Všech 40 000 letů má v číselnících dopravce i obě letiště. Spojují je kódy IATA, např. název dopravce `MQ` z prvního dotazu zjistím takto:

```http
GET airlines/_doc/MQ
```

### Provedené úpravy

[split_data.py](data/split_data.py) vybral prvních 40 000 letů a rozdělil soubory. Hotové CSV i [verze knihoven](data/requirements.txt) jsou v repozitáři.

Logstash zahodí hlavičku a vynechá prázdné hodnoty. U 21 z 923 zrušených letů je vyplněné zpoždění odletu, proto zrušení určuje `cancelled`.

### Mapování

`keyword` zachová přesný kód pro filtry, `text` umožní hledat slova v názvu. Všechny indexy mají `source_file` (`keyword`, zdrojové CSV) a `@timestamp` (`date`, plánovaný odlet nebo čas načtení číselníku).

<details>
<summary>Sloupce a datové typy všech tří indexů</summary>

**[Lety](elk/logstash/template/kolekce1.json)**

| Pole | Typ | Význam |
|---|---|---|
| `year` | short | Rok 2015 |
| `month`, `day`, `day_of_week` | byte | Měsíc 1–12, den 1–31, den týdne 1–7 |
| `airline`, `flight_number`, `tail_number` | keyword | Kód dopravce, číslo letu a registrace letadla |
| `origin_airport`, `destination_airport` | keyword | Kód letiště odletu a příletu |
| `scheduled_departure`, `departure_time`, `wheels_off` | integer | Plánovaný odlet, odjezd od brány a vzlet v HHMM |
| `scheduled_arrival`, `arrival_time`, `wheels_on` | integer | Plánovaný přílet, příjezd k bráně a přistání v HHMM |
| `departure_delay`, `arrival_delay` | integer | Minuty proti plánu, záporné znamenají předstih |
| `taxi_out`, `taxi_in` | integer | Minuty pojíždění před vzletem a po přistání |
| `scheduled_time`, `elapsed_time`, `air_time` | integer | Plánovaná délka, skutečná délka a čas ve vzduchu v minutách |
| `distance` | integer | Vzdálenost v mílích |
| `diverted`, `cancelled` | boolean | Odklon a zrušení, převod z 0/1 |
| `cancellation_reason` | keyword | A dopravce, B počasí, C letecký systém, D bezpečnost |
| `air_system_delay`, `security_delay`, `airline_delay`, `late_aircraft_delay`, `weather_delay` | integer | Minuty zpoždění kvůli provozu, bezpečnosti, dopravci, předchozímu letu a počasí |

**[Letiště](elk/logstash/template/kolekce2.json) a [dopravci](elk/logstash/template/kolekce3.json)**

| Pole | Typ | Význam |
|---|---|---|
| `iata_code` | keyword | Jedinečný kód a ID dokumentu v obou číselnících |
| `airport_name`, `airline_name` | text + keyword | Název letiště nebo společnosti pro hledání i řazení |
| `city`, `state`, `country` | keyword | Město, stát a země letiště |
| `latitude`, `longitude` | double | Šířka ±90° a délka ±180° |
| `location` | geo_point | Poloha ze souřadnic, chybí u ECP, PBG a UST |

</details>

## Konfigurace

```text
CSV → Logstash → Elasticsearch → Kibana
```

| Služba | Obraz | Co dělá | RAM / halda |
|---|---|---|---|
| `elasticsearch` | `elastic/elasticsearch:9.5.0` | Jeden uzel, API na `127.0.0.1:9200` | 2 / 1 GiB |
| `es-setup` | `python:3.13.18-slim` | [Nastaví účty a roli](elk/setup/es_setup.py) | 128 MiB |
| `logstash` | `elastic/logstash:9.5.0` | Čte CSV, interní API 9600 | 1 GiB / 512 MiB |
| `kibana` | `elastic/kibana:9.5.0` | Dashboard a Dev Tools na `127.0.0.1:5601` | 1 GiB |
| `kibana-setup` | `python:3.13.18-slim` | [Ověří počty a nahraje dashboard](elk/setup/kibana_setup.py) | 128 MiB |

Na výchozí síti Docker Compose se služby oslovují jmény. Ven jsou dostupné jen Elasticsearch a Kibana na localhostu.

### Start a zabezpečení

1. `es-setup` čeká na zdravý Elasticsearch (`service_healthy`). Nastaví hesla `elastic`, `kibana_system` a účet `logstash_internal` s rolí `logstash_writer`. Ten smí instalovat šablony a zapisovat pouze do tří uvedených indexů.
2. Po úspěchu (`service_completed_successfully`) startují Kibana a Logstash. Při dalším startu se založené účty přeskočí.
3. `kibana-setup` čeká na obě `service_healthy` a přes `_count` ověří 40 000, 322 a 14 dokumentů. Přes `POST /api/saved_objects/_import` nahraje chybějící dashboard s osmi panely a pohledem `flights`. Doplní pohledy číselníků.

| Healthcheck přes `curl -fsS` | Očekává | Interval / timeout / pokusy / úvodní lhůta |
|---|---|---|
| Elasticsearch `/_cluster/health?wait_for_status=yellow&timeout=5s` s přihlášením | alespoň `yellow` | 10 s / 10 s / 30 / 30 s |
| Kibana `/api/status` | `overall.level: available` | 10 s / 10 s / 60 / 60 s |
| Logstash `/_node/stats` | `status: green` | 15 s / 10 s / 40 / 60 s |

<details>
<summary>Uložení dat a proměnné prostředí</summary>

`es_data` uchovává indexy, účty a dashboard. `ls_data` uchovává pozice čtení CSV (`sincedb`). Oba svazky přežijí `docker compose down`.

| [Nastavení v .env](.env.example) | Význam |
|---|---|
| `ELASTIC_VERSION`, `PYTHON_VERSION` | Verze obrazů |
| `ELASTIC_PASSWORD`, `KIBANA_PASSWORD`, `LOGSTASH_PASSWORD` | Hesla správce a služeb |
| `KIBANA_ENCRYPTION_KEY` | Klíč pro relace, uložené objekty a reporty |
| `ES_PORT`, `KIBANA_PORT` | Porty na počítači |
| `ES_MEM_LIMIT`, `KIBANA_MEM_LIMIT`, `LOGSTASH_MEM_LIMIT` | Limity paměti |
| `ES_JAVA_OPTS`, `LS_JAVA_OPTS` | Počáteční a maximální velikost haldy |
| `ELK_PATH`, `DATA_PATH`, `RESULTS_PATH` | Konfigurace a skripty, CSV a export připojené jen ke čtení |

</details>

### Logstash

[pipelines.yml](elk/logstash/config/pipelines.yml) registruje šest [pipeline](elk/logstash/pipeline), jednu pro každé CSV. Dvě poloviny kolekce zapisují do stejného indexu.

```text
file → csv → mutate → elasticsearch
```

U letů `ruby` a `date` spojí datum s místním časem odletu bez posunu pásma. ID vznikne z názvu souboru a řádku, u číselníků z kódu IATA. Opakované načtení přepíše stejný dokument.

```ruby
manage_template => true       # Instalovat šablonu
template => "/usr/share/logstash/template/kolekce1.json"
template_name => "flights-template"
template_overwrite => false   # Zachovat existující
template_api => "composable"
```

`template` určuje soubor a `template_name` název v Elasticsearch. `dynamic: strict` odmítne neznámé pole.

## Dotazy

Příkazy patří do **Kibana → Dev Tools → Console**. Po rozkliknutí otázky je vidět dotaz a ukázka odpovědi.

<details>
<summary>1. Který dopravce má největší průměrné zpoždění při příletu?</summary>

`bool` vyřadí zrušené a odkloněné lety, `terms` seskupí dopravce a `bucket_selector` ponechá skupiny nad 500 letů. U MQ vyšel nejvyšší průměr (+22,27 min) a `bucket_script` spočítal 46,26 % příletů přes 15 minut po plánu.

```http
GET flights/_search
{
  "size": 0,
  "query": {
    "bool": {
      "filter": [
        {"term": {"cancelled": false}},
        {"range": {"@timestamp": {"gte": "2015-01-01", "lte": "2015-01-31"}}}
      ],
      "must_not": [{"term": {"diverted": true}}]
    }
  },
  "aggs": {
    "podle_aerolinky": {
      "terms": {"field": "airline", "size": 20, "order": {"prumerne_zpozdeni": "desc"}},
      "aggs": {
        "prumerne_zpozdeni": {"avg": {"field": "arrival_delay"}},
        "zpozdene_lety": {"filter": {"range": {"arrival_delay": {"gt": 15}}}},
        "podil_zpozdenych": {
          "bucket_script": {
            "buckets_path": {"zpozdene": "zpozdene_lety>_count", "vse": "_count"},
            "script": "params.zpozdene / params.vse * 100"
          }
        },
        "jen_velke": {"bucket_selector": {"buckets_path": {"pocet": "_count"}, "script": "params.pocet > 500"}}
      }
    }
  },
  "track_total_hits": true
}
```

Výstup: 1 z 13.

```text
{"key": "MQ", "doc_count": 2190, "prumerne_zpozdeni": {"value": 22.270319634703196}, "zpozdene_lety": {"doc_count": 1013}, "podil_zpozdenych": {"value": 46.25570776255708}}
```

</details>

<details>
<summary>2. Jak se měnil počet zrušených letů?</summary>

`date_histogram` seskupí zrušení po dnech, `cumulative_sum` je sčítá a `derivative` počítá rozdíl. Druhý den jich bylo o 209 méně, celkem 923 za celý vzorek.

```http
GET flights/_search
{
  "size": 0,
  "query": {"bool": {"filter": [{"term": {"cancelled": true}}]}},
  "aggs": {
    "po_dnech": {
      "date_histogram": {"field": "@timestamp", "calendar_interval": "day", "min_doc_count": 0},
      "aggs": {
        "kumulativne": {"cumulative_sum": {"buckets_path": "_count"}},
        "zmena": {"derivative": {"buckets_path": "_count"}}
      }
    }
  }
}
```

Výstup: 3 z 3.

```text
{"key_as_string": "2015-01-01T00:00:00.000Z", "key": 1420070400000, "doc_count": 466, "kumulativne": {"value": 466.0}}
{"key_as_string": "2015-01-02T00:00:00.000Z", "key": 1420156800000, "doc_count": 257, "kumulativne": {"value": 723.0}, "zmena": {"value": -209.0}}
{"key_as_string": "2015-01-03T00:00:00.000Z", "key": 1420243200000, "doc_count": 200, "kumulativne": {"value": 923.0}, "zmena": {"value": -57.0}}
```

</details>

<details>
<summary>3. Která letiště mají v názvu International?</summary>

`wildcard` hledá část názvu, `filter` omezí státy a `must_not` vyloučí Houston. Po seřazení podle státu a názvu je první FAT ve Fresnu.

```http
GET airports/_search
{
  "size": 5,
  "query": {
    "bool": {
      "must": [{"wildcard": {"airport_name.keyword": {"value": "*International*"}}}],
      "filter": [{"terms": {"state": ["TX", "CA", "FL"]}}],
      "must_not": [{"term": {"city": "Houston"}}]
    }
  },
  "sort": [{"state": "asc"}, {"airport_name.keyword": "asc"}],
  "_source": ["iata_code", "airport_name", "city", "state"]
}
```

Výstup: 1 z 35.

```text
{"iata_code": "FAT", "city": "Fresno", "state": "CA", "airport_name": "Fresno Yosemite International Airport"}
```

</details>

<details>
<summary>4. Jak se liší pět nejrušnějších letišť?</summary>

`terms` vybere pět letišť podle počtu nezrušených odletů, `cardinality` odhadne počet cílů a `percentiles` rozložení zpoždění. DFW má medián 16 minut a 99. percentil asi 205 minut.

```http
GET flights/_search
{
  "size": 0,
  "query": {"bool": {"filter": [{"term": {"cancelled": false}}]}},
  "aggs": {
    "letiste": {
      "terms": {"field": "origin_airport", "size": 5},
      "aggs": {
        "ruznych_destinaci": {"cardinality": {"field": "destination_airport"}},
        "zpozdeni": {"percentiles": {"field": "departure_delay", "percents": [50, 90, 99]}},
        "vzdalenost": {"avg": {"field": "distance"}}
      }
    }
  }
}
```

Výřez: DFW z pěti letišť.

```text
{"key": "DFW", "doc_count": 1781, "ruznych_destinaci": {"value": 146}, "zpozdeni": {"values": {"50.0": 16.0, "90.0": 79.0, "99.0": 205.4000000000001}}, "vzdalenost": {"value": 811.3104997192588}}
```

</details>

<details>
<summary>5. Najde hledání letiště i při překlepu?</summary>

`fuzziness: AUTO` toleruje překlep v „Internatinal“, `and` vyžaduje obě slova a `terms` seskupí shody podle státu. Ze 139 shod jich má nejvíc Florida (14).

```http
GET airports/_search
{
  "size": 0,
  "query": {
    "bool": {
      "must": [
        {
          "match": {"airport_name": {"query": "Internatinal Airport", "fuzziness": "AUTO", "operator": "and"}}
        }
      ]
    }
  },
  "aggs": {"podle_statu": {"terms": {"field": "state", "size": 5}}}
}
```

Výstup: 5 z 5.

```text
{"key": "FL", "doc_count": 14}
{"key": "TX", "doc_count": 12}
{"key": "CA", "doc_count": 9}
{"key": "NY", "doc_count": 8}
{"key": "MI", "doc_count": 7}
```

</details>

<details>
<summary>6. Kdo během letu nabírá další zpoždění? ES|QL a Query DSL</summary>

`EVAL` odečte odchylku odletu od příletu, `STATS` počítá průměr za dopravce a `WHERE` ponechá skupiny nad 1 000 letů. DSL používá skript v `avg`, `min_doc_count` a `bucket_sort`. Obě varianty vrátí stejnou pětici: MQ přidá 3,19 min, AA dohání 0,62 min.

```http
POST /_query
{
  "query": """
FROM flights
| WHERE cancelled == false AND arrival_delay IS NOT NULL AND departure_delay IS NOT NULL
| EVAL zmena = arrival_delay - departure_delay
| STATS pocet = COUNT(*), prumer = AVG(zmena), maximum_mil = MAX(distance) BY airline
| WHERE pocet > 1000
| SORT prumer DESC, airline ASC
| LIMIT 5
  """
}
```

První z 5 řádků: počet, průměr, maximum mil, dopravce.

```text
[2190, 3.1853881278538814, 1236, "MQ"]
```

Stejný výpočet v Query DSL:

```http
GET flights/_search
{
  "size": 0,
  "query": {
    "bool": {
      "filter": [
        {"term": {"cancelled": false}},
        {"exists": {"field": "arrival_delay"}},
        {"exists": {"field": "departure_delay"}}
      ]
    }
  },
  "aggs": {
    "dopravci": {
      "terms": {
        "field": "airline",
        "size": 14,
        "min_doc_count": 1001,
        "order": [{"prumer": "desc"}, {"_key": "asc"}]
      },
      "aggs": {
        "prumer": {"avg": {"script": {"source": "doc['arrival_delay'].value - doc['departure_delay'].value"}}},
        "maximum_mil": {"max": {"field": "distance"}},
        "prvnich_pet": {"bucket_sort": {"size": 5}}
      }
    }
  }
}
```

Výstup: 1 z 5.

```text
{"key": "MQ", "doc_count": 2190, "prumer": {"value": 3.1853881278538814}, "maximum_mil": {"value": 1236.0}}
```

</details>

### Rozložení dat po importu

Pro každý malý index stačí jeden primární shard. Jedna replika čeká na další uzel (`UNASSIGNED`), proto je stav `yellow`. Pro `green` lze přidat uzel s TLS nebo nastavit nula replik bez záložní kopie.

<details>
<summary>Výpis indexů, shardů a využití disku</summary>

```http
GET _cat/indices?v
```

Výstup: 3 z 6 řádků.

```text
health status index                                           uuid                   pri rep docs.count docs.deleted store.size pri.store.size dataset.size
yellow open   airlines                                        oJWLAl2kRperv6TwAzOpFw   1   1         14            0       16kb           16kb         16kb
yellow open   flights                                         D6DWWNDITLqwQKxlg6kcAg   1   1      40000            0     12.9mb         12.9mb       12.9mb
yellow open   airports                                        qUS1EfERRi6j07aaAdfPqg   1   1        322            0      107kb          107kb        107kb
```

```http
GET _cat/shards?v
```

Výstup: 6 z 60 řádků.

```text
index                                                              shard prirep state       docs   store dataset ip         node
airlines                                                           0     p      STARTED       14    16kb    16kb 172.19.0.2 elasticsearch
airlines                                                           0     r      UNASSIGNED
airports                                                           0     p      STARTED      322   107kb   107kb 172.19.0.2 elasticsearch
airports                                                           0     r      UNASSIGNED
flights                                                            0     p      STARTED    40000  12.9mb  12.9mb 172.19.0.2 elasticsearch
flights                                                            0     r      UNASSIGNED
```

```http
GET _cat/allocation?v
```

Výstup: 2 z 2 řádků.

```text
shards shards.undesired write_load.forecast disk.indices.forecast disk.indices disk.used disk.avail disk.total disk.percent host       ip         node          node.role
    54                0                 0.0                  17mb         17mb     7.1gb      2.5gb      9.7gb           73 172.19.0.2 172.19.0.2 elasticsearch cdfhilmrstw
     6                                                                                                                                            UNASSIGNED
```


Na uzlu je 54 přidělených shardů včetně systémových. Indexy zabíraly 17 MB, celý disk byl využitý ze 73 %.

</details>

## Vizualizace

[Osm panelů a výsledky](results/README.md) · [Postup v Lens](results/HOWTO.md) · [Export](results/dashboard.ndjson)

## Další specifika

Na jednom místním uzlu používám HTTP bez TLS. Přihlášení je povinné (`xpack.security.enabled: true`).

## Závěr

Z 923 zrušených letů připadlo 494 na počasí. Třetí den končí v 15:05, takže pro srovnání celých dnů bych doplnil zbytek dat.

## Prohlášení o použití AI

OpenCode s OpenAI GPT-6.3 Astra mi pomohl s notebookem, dotazy, panely Lens a testováním. Upravil také konfiguraci, skripty a dokumentaci. Bylo nutné ošetřit dočasnou chybu 503 při nastavování účtů a sjednotit práci s chybějícími časy v dotazu 6.

## Zdroje a nástroje

- [Bureau of Transportation Statistics](https://www.transtats.bts.gov/)
- [Chromium](https://www.chromium.org/)
- [Docker Compose](https://docs.docker.com/compose/), [Docker Hub](https://hub.docker.com/u/elastic)
- [Elastic Stack](https://www.elastic.co/docs/), [výstup Logstashe](https://www.elastic.co/docs/reference/logstash/plugins/plugins-outputs-elasticsearch)
- [Git](https://git-scm.com/), [Jupyter](https://jupyter.org/)
- [Kaggle – U.S. DOT, 2015 Flight Delays and Cancellations](https://www.kaggle.com/datasets/usdot/flight-delays)
- [Matplotlib](https://matplotlib.org/), [NumPy](https://numpy.org/)
- [OpenAI GPT-6.3 Astra](https://openai.com/), [OpenCode](https://opencode.ai/)
- [pandas](https://pandas.pydata.org/), [Puppeteer](https://pptr.dev/), [Python](https://docs.python.org/3/), [Seaborn](https://seaborn.pydata.org/)
