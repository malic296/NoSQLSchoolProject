# Elastic Stack 9.5.0 – letecká doprava v USA

## Úvod

U kterých dopravců hrozilo větší zpoždění a proč byly některé lety zrušeny? Od šesti CSV sleduji cestu přes Logstash do tří indexů Elasticsearch, dotazů v Query DSL a ES|QL a osmi panelů Kibany. Pracuji s prvními 40 000 záznamy roku 2015. Výběr nepokrývá sezónnost ani celý třetí den. Živý přenos, více uzlů a TLS jsou mimo rozsah lokální ukázky. [Spuštění a kontrola](HOWTO.md).

## Data

### Zdroje a vazby

Všechny tři kolekce jsou z [2015 Flight Delays and Cancellations](https://www.kaggle.com/datasets/usdot/flight-delays), U.S. Department of Transportation, Bureau of Transportation Statistics. Každý řádek číselníku má jedinečný kód IATA.

| Původní zdroj | Soubory ve složce `data` | Počet řádků | Licence |
|---|---|---:|---|
| `flights.csv` | `kolekce1_flights_part1.csv`, `kolekce1_flights_part2.csv` | 20 000 + 20 000 | CC0 – Public Domain |
| `airports.csv` | `kolekce2_airports_part1.csv`, `kolekce2_airports_part2.csv` | 161 + 161 | CC0 – Public Domain |
| `airlines.csv` | `kolekce3_airlines_part1.csv`, `kolekce3_airlines_part2.csv` | 7 + 7 | CC0 – Public Domain |

`flights.airline` odkazuje na `airlines.iata_code`, `origin_airport` a `destination_airport` na `airports.iata_code`. [Notebook](data/analyza_dat.ipynb) ověřil všechny tři vazby u všech 40 000 letů. Například kód MQ z dotazu 1 označuje American Eagle Airlines Inc. V Dev Tools lze výsledek propojit s číselníkem přes `GET airlines/_doc/MQ`, protože `_id` je kód dopravce. Stejně `GET airports/_doc/ATL` doplní název a polohu letiště z dotazu 4. Elasticsearch sám referenční integritu nevynucuje.

### Formát, úpravy a mapování

CSV používají UTF-8, čárku, záhlaví a uvozovky kolem hodnot obsahujících čárku. [Příprava vzorku](data/split_data.py) vybrala prvních 40 000 letů a každou kolekci rozdělila na poloviny. Při spuštění jsou soubory připravené. Analýza pro každý soubor včetně grafů je v notebooku, verze knihoven v [requirements.txt](data/requirements.txt).

Každá pipeline v [pipeline/](elk/logstash/pipeline/) čte svůj soubor v režimu `read`. Záhlaví vyřadí `drop`; filtr `csv` pojmenuje pole podle pozice a vynechá prázdné hodnoty (`skip_empty_columns`). `mutate` přidá `source_file` a odstraní původní zprávu, cestu a pomocná pole. `@metadata` se do indexu neukládá. Všechny šablony mají `dynamic: strict`, takže neznámé pole způsobí odmítnutí dokumentu. Povinnost vyplnit konkrétní hodnotu tím nevzniká.

**Společná pole:** `source_file` (`keyword`) identifikuje polovinu CSV, `@timestamp` (`date`) znamená u letů plánovaný odlet a u číselníků okamžik zpracování. Původní hlavičky jsou velkými písmeny. Následující tabulky uvádějí názvy v indexech.

#### [flights – kolekce1.json](elk/logstash/template/kolekce1.json)

| Pole | Typ | Význam a omezení |
|---|---|---|
| `year` | short | Rok 2015. |
| `month`, `day`, `day_of_week` | byte | Měsíc 1–12, den v měsíci 1–31, den týdne 1–7 od pondělí. |
| `airline`, `flight_number`, `tail_number` | keyword | Kód dopravce, číslo linky a registrace letadla. Číslo linky se může opakovat, registrace může chybět. |
| `origin_airport`, `destination_airport` | keyword | Kódy letiště odletu a cíle, pro přesné filtry a skupiny. |
| `scheduled_departure`, `departure_time`, `wheels_off` | integer | Plánovaný odlet, skutečný odjezd od brány a vzlet; místní HHMM bez vedoucích nul. |
| `scheduled_arrival`, `arrival_time`, `wheels_on` | integer | Plánovaný přílet, příjezd k bráně a přistání, také HHMM. HHMM nelze odečítat jako minuty. |
| `departure_delay`, `arrival_delay` | integer | Odchylka od plánu v minutách, záporná hodnota znamená předstih. |
| `taxi_out`, `taxi_in` | integer | Minuty pojíždění před vzletem a po přistání. |
| `scheduled_time`, `elapsed_time`, `air_time` | integer | Plánovaná délka, skutečná délka mezi branami a čas ve vzduchu v minutách. |
| `distance` | integer | Vzdálenost v mílích. |
| `diverted`, `cancelled` | boolean | Odklon a zrušení, příznaky `0/1` pipeline převádí na `false/true`. |
| `cancellation_reason` | keyword | A dopravce, B počasí, C národní letecký systém, D bezpečnost. Jen u zrušení. |
| `air_system_delay`, `security_delay`, `airline_delay`, `late_aircraft_delay`, `weather_delay` | integer | Minuty připisované leteckému systému, bezpečnosti, dopravci, pozdnímu příletu letadla a počasí v tomto pořadí. Nevyplněné důvody se vynechají. |

Ve vzorku bylo 923 zrušení a 82 odklonů. U 21 zrušení je vyplněna odchylka odletu, proto rozhoduje příznak `cancelled`. Chybějící minuty zůstávají bez hodnoty; nula by znamenala přesný čas. Zápisy jako `150.0` čte `csv` jako `float`, v indexu jsou to celé minuty. `ruby` oddělí hodiny a minuty plánovaného odletu, `date` spojí datum a čas ve formátu `yyyy-MM-dd HH:mm`. UTC slouží jako společná reprezentace místních hodin bez posunu. Nelze z ní odvodit skutečný časový rozdíl mezi pásmy. SHA-256 z názvu souboru a původního řádku dává opakovatelné `_id` pro dodané soubory.

#### [airports – kolekce2.json](elk/logstash/template/kolekce2.json)

| Pole | Typ | Význam |
|---|---|---|
| `iata_code` | keyword | Jedinečný kód letiště a `_id`. |
| `airport_name`, `airport_name.keyword` | text, keyword | `AIRPORT` jako analyzovaný název pro fulltext a přesný tvar pro řazení, do 256 znaků. |
| `city`, `state`, `country` | keyword | Město, kód státu či území a země. |
| `latitude`, `longitude` | double | Šířka −90 až 90°, délka −180 až 180°. |
| `location` | geo_point | Odvozená dvojice `lat`, `lon` pro prostorové dotazy. Chybí u ECP, PBG a UST, kde souřadnice nejsou úplné. |

#### [airlines – kolekce3.json](elk/logstash/template/kolekce3.json)

`iata_code` je jedinečný `keyword` a `_id`. `AIRLINE` zde znamená celý název společnosti, ukládá se jako `airline_name` (`text`) a `airline_name.keyword` (`keyword`, limit 256 znaků). V souboru letů stejná hlavička obsahuje kód.

## Konfigurace

### Docker Compose a zabezpečení

Všechny tři obrazy vydává Elastic na Docker Hubu a mají shodnou verzi 9.5.0. Na bridge síti `elk` jsou jména služeb DNS adresami.

| Služba a obraz | Úloha a dostupnost | Limit a halda |
|---|---|---|
| `elasticsearch` · `elastic/elasticsearch:9.5.0` | Jeden uzel `school-elk-cluster`, REST API na `127.0.0.1:9200`. `single-node` nevyhledává další uzly. | 2 GiB, JVM 1 GiB |
| `es-setup` · `python:3.13.18-slim` | Interní jednorázový [skript](elk/setup/es_setup.py) nastaví účty přes REST. | 128 MiB |
| `kibana` · `elastic/kibana:9.5.0` | Web na `127.0.0.1:5601`, připojení k `http://elasticsearch:9200` jako `kibana_system`. | 1 GiB |
| `logstash` · `elastic/logstash:9.5.0` | Čte CSV a posílá dokumenty na `elasticsearch:9200`. Statistické API 9600 je interní. | 1 GiB, JVM 512 MiB |
| `kibana-setup` · `python:3.13.18-slim` | Interní [skript](elk/setup/kibana_setup.py) ověří počty, zajistí datové pohledy a importuje dashboard přes `kibana:5601`. | 128 MiB |

1. `elasticsearch` má zapnuté `xpack.security.enabled`, licenci Basic a pro místní jediný uzel HTTP bez TLS. Bootstrap heslo `elastic` načítá z prostředí. `curl -fsS` s autentizací požaduje `/_cluster/health?wait_for_status=yellow&timeout=5s` každých 10 s (timeout 10 s, 30 pokusů, úvodní lhůta 30 s).
2. Po `service_healthy` nastaví `es-setup` hesla `elastic` a `kibana_system`, roli `logstash_writer` a nakonec účet `logstash_internal`. Při přechodné odpovědi 503 z bezpečnostního API opakuje požadavek nejvýše 30krát s intervalem 2 s. Existující účet signalizuje dokončené nastavení. Role má `monitor` a `manage_index_templates` na úrovni clusteru; `create_index`, `index` a `view_index_metadata` jen na `flights`, `airports` a `airlines`.
3. Na `service_completed_successfully` čekají Kibana a Logstash. Kibana kontroluje `curl -fsS /api/status` a `level: available` po 10 s, maximálně 60 neúspěchů. Logstash kontroluje `curl -fsS /_node/stats` a `status: green` po 15 s, maximálně 40 neúspěchů. Obě kontroly mají timeout 10 s a úvodní lhůtu 60 s. Stav Logstashe se liší od stavu indexů.
4. `kibana-setup` čeká na obě `service_healthy`, ověří celkový stav Kibany a přes `_count` všechny tři počty (až 120 kontrol po 3 s). Založí chybějící datové pohledy se jmény indexů, u `flights` nastaví `@timestamp`. Chybějící dashboard nahraje pomocí `POST /api/saved_objects/_import?overwrite=true`. Kontroluje i výsledek v JSON; chybný import ukončí službu s chybou. Při dalším spuštění zachová uložený dashboard.

**Úložiště:** `es_data` uchovává indexy včetně účtů a objektů Kibany, `ls_data` pozice souborů (`sincedb`) a seznamy dokončených importů. Oba svazky přežijí `down`. Konfigurace Elasticsearch, Kibany, Logstashe, `pipelines.yml`, pipeline a šablony jsou připojeny pouze ke čtení z `elk/`. Stejně se připojují `data/` pro Logstash, `elk/setup/` pro Python a `results/` pro import. Po změně identity souboru mohou být řádky znovu přečteny; stejné `_id` přepíše dokument.

**Proměnné:** [.env.example](.env.example) obsahuje `ELASTIC_VERSION`, hesla `ELASTIC_PASSWORD`, `KIBANA_PASSWORD`, `LOGSTASH_PASSWORD`, klíč `KIBANA_ENCRYPTION_KEY` pro relace, uložené objekty a reporty, lokální porty `ES_PORT`, `KIBANA_PORT`, limity `ES_MEM_LIMIT`, `KIBANA_MEM_LIMIT`, `LOGSTASH_MEM_LIMIT` a pevnou počáteční i maximální haldu `ES_JAVA_OPTS`, `LS_JAVA_OPTS`. Polovina limitu zbývá JVM službám na paměť mimo haldu a cache. Volitelné `PYTHON_VERSION`, `ELK_PATH`, `DATA_PATH` a `RESULTS_PATH` přepisují výchozí verzi Pythonu a cesty v Compose.

### Pipeline a šablony

[pipelines.yml](elk/logstash/config/pipelines.yml) registruje šest samostatných pipeline `kolekce1_soubor1.conf` až `kolekce3_soubor2.conf`. Každá má jednoho pracovníka, vlastní pozici čtení a soubor dokončených vstupů. `file_completed_action: log` ponechává CSV beze změny. Obě poloviny kolekce míří do společného indexu.

`manage_template: true` pověřuje výstupní plugin instalací šablony. `template` je cesta k JSON, `template_name` její jméno v clusteru (`flights-template`, `airports-template`, `airlines-template`). `template_overwrite: false` zachová existující šablonu. `template_api: composable` používá `_index_template`; `ilm_enabled: false` zachová názvy indexů bez rotace. Vzory `flights*`, `airports*`, `airlines*` mají prioritu 200. Jediný primární shard na index stačí pro 14 až 40 000 dokumentů. Jedna replika demonstruje požadavek na druhý uzel. Obnova hledatelného obsahu po 5 s omezuje režii hromadného importu.

## Dotazy

[Soubor pro Dev Tools](elk/queries/queries.txt) obsahuje i srovnání obou jazyků a stav shardů.

V Kibaně otevřete Dev Tools → Console. Každý požadavek lze spustit samostatně. Výstupy jsou výřezy odpovědí; vynechány jsou provozní metadata.

### 1. Který dopravce má největší průměrné zpoždění při příletu?

Z nezrušených a neodkloněných letů v lednu vyber dopravce s více než 500 lety. Urči i podíl příletů přes 15 minut po plánu.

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

Výstup: 5 z 13 skupin.

```text
[
  {
    "key": "MQ",
    "doc_count": 2190,
    "prumerne_zpozdeni": {"value": 22.270319634703196},
    "zpozdene_lety": {"doc_count": 1013},
    "podil_zpozdenych": {"value": 46.25570776255708}
  },
  {
    "key": "F9",
    "doc_count": 609,
    "prumerne_zpozdeni": {"value": 19.908045977011493},
    "zpozdene_lety": {"doc_count": 234},
    "podil_zpozdenych": {"value": 38.42364532019704}
  },
  {
    "key": "HA",
    "doc_count": 563,
    "prumerne_zpozdeni": {"value": 19.571936056838364},
    "zpozdene_lety": {"doc_count": 198},
    "podil_zpozdenych": {"value": 35.168738898756665}
  },
  {
    "key": "AA",
    "doc_count": 3769,
    "prumerne_zpozdeni": {"value": 19.294507827009816},
    "zpozdene_lety": {"doc_count": 1313},
    "podil_zpozdenych": {"value": 34.83682674449456}
  },
  {
    "key": "OO",
    "doc_count": 4129,
    "prumerne_zpozdeni": {"value": 15.852991038992492},
    "zpozdene_lety": {"doc_count": 1298},
    "podil_zpozdenych": {"value": 31.436183095180432}
  }
]
```

`bool.filter` vybírá období a stav bez bodování, `must_not` vyloučí odklony. `terms` rozdělí lety podle přesného kódu a řadí skupiny podle `avg`. Pro podíl počítá vnitřní `filter` zpožděné lety, `bucket_script` dělí jejich počet počtem letů skupiny a násobí stem. `bucket_selector` odstraní malé skupiny. `size: 0` vynechá jednotlivé dokumenty.

**Význam:** Z 38 995 letů po filtraci vzniklo 13 dostatečně velkých skupin. U MQ (American Eagle) jde o 1 013 z 2 190 příletů, tedy 46,26 %. Průměrná odchylka je +22,27 min. Jde jen o začátek ledna.

### 2. Jak se měnil počet zrušených letů?

Porovnej jednotlivé dny, průběžný součet a změnu proti předchozímu dni.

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

Výstup: 3 z 3 skupin.

```text
[
  {
    "key_as_string": "2015-01-01T00:00:00.000Z",
    "key": 1420070400000,
    "doc_count": 466,
    "kumulativne": {"value": 466.0}
  },
  {
    "key_as_string": "2015-01-02T00:00:00.000Z",
    "key": 1420156800000,
    "doc_count": 257,
    "kumulativne": {"value": 723.0},
    "zmena": {"value": -209.0}
  },
  {
    "key_as_string": "2015-01-03T00:00:00.000Z",
    "key": 1420243200000,
    "doc_count": 200,
    "kumulativne": {"value": 923.0},
    "zmena": {"value": -57.0}
  }
]
```

Po filtru `cancelled` vytváří `date_histogram` kalendářní dny v UTC. `min_doc_count: 0` zachová mezilehlé prázdné dny. `cumulative_sum` sčítá počty od začátku včetně aktuálního dne. `derivative` je rozdíl dvou sousedních počtů; první den předchůdce nemá.

**Význam:** Počty 466, 257 a 200 dávají 923 zrušení. Pokles o 209 mezi prvními dvěma dny lze porovnat za celé dny. Pokles o 57 už zahrnuje neúplný 3. leden. Příčinu změny samotný časový graf neprokazuje.

### 3. Která letiště mají v názvu International?

Hledej v Kalifornii, Texasu a na Floridě mimo Houston. Seřaď výsledky podle státu a názvu.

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

Výstup: `_source` prvních 5 z 35 shod.

```text
[
  {
    "iata_code": "FAT",
    "city": "Fresno",
    "state": "CA",
    "airport_name": "Fresno Yosemite International Airport"
  },
  {
    "iata_code": "LAX",
    "city": "Los Angeles",
    "state": "CA",
    "airport_name": "Los Angeles International Airport"
  },
  {
    "iata_code": "SJC",
    "city": "San Jose",
    "state": "CA",
    "airport_name": "Norman Y. Mineta San José International Airport"
  },
  {
    "iata_code": "OAK",
    "city": "Oakland",
    "state": "CA",
    "airport_name": "Oakland International Airport"
  },
  {
    "iata_code": "ONT",
    "city": "Ontario",
    "state": "CA",
    "airport_name": "Ontario International Airport"
  }
]
```

`wildcard` s hvězdičkami hledá podřetězec v celém názvu (`.keyword`). Úvodní hvězdička rozšiřuje hledání, ale číselník má jen 322 řádků. `terms` připustí kterýkoliv ze tří států a `must_not` vyloučí přesný název města. `sort` využije netokenizovaná pole, `_source` omezí vracená data a `size` počet položek.

**Význam:** Ze 35 shod se vrací prvních pět. První je FAT ve Fresnu. Kód `iata_code` lze použít ve `flights` jako `origin_airport` či `destination_airport`. Název sám nedokazuje skutečný mezinárodní provoz.

### 4. Jak se liší pět nejrušnějších letišť?

U nezrušených odletů porovnej počet cílů, medián, 90. a 99. percentil zpoždění a průměrnou vzdálenost.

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

Výstup: 5 z 5 skupin.

```text
[
  {
    "key": "ATL",
    "doc_count": 2261,
    "ruznych_destinaci": {"value": 164},
    "zpozdeni": {"values": {"50.0": -0.25491579144788806, "90.0": 32.11257672634272, "99.0": 90.21916666666648}},
    "vzdalenost": {"value": 680.2375055285272}
  },
  {
    "key": "ORD",
    "doc_count": 1884,
    "ruznych_destinaci": {"value": 153},
    "zpozdeni": {"values": {"50.0": 1.0, "90.0": 46.700000000000045, "99.0": 149.0}},
    "vzdalenost": {"value": 744.5483014861995}
  },
  {
    "key": "DFW",
    "doc_count": 1781,
    "ruznych_destinaci": {"value": 146},
    "zpozdeni": {"values": {"50.0": 16.0, "90.0": 79.0, "99.0": 205.4000000000001}},
    "vzdalenost": {"value": 811.3104997192588}
  },
  {
    "key": "LAX",
    "doc_count": 1528,
    "ruznych_destinaci": {"value": 78},
    "zpozdeni": {"values": {"50.0": 1.0, "90.0": 44.0, "99.0": 166.0}},
    "vzdalenost": {"value": 1264.5124345549739}
  },
  {
    "key": "DEN",
    "doc_count": 1513,
    "ruznych_destinaci": {"value": 135},
    "zpozdeni": {"values": {"50.0": 16.0, "90.0": 68.0, "99.0": 158.51999999999953}},
    "vzdalenost": {"value": 891.5287508261731}
  }
]
```

`terms` vybírá pět letišť podle počtu záznamů po filtrování. `cardinality` odhaduje počet různých cílů, `percentiles` odhaduje hranice rozdělení odchylek v minutách, `avg` počítá míle. Odhady se mohou po novém importu mírně změnit.

**Význam:** ATL má 2 261 nezrušených odletů a medián blízko nuly. U DFW je medián 16 min, ale 99. percentil přibližně 205 min. K popisu rizika velkého zpoždění samotný průměr nestačí.

### 5. Najde hledání letiště i při překlepu?

Vyhledej „Internatinal Airport“ a ukaž pět států s nejvíce shodami.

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

Výstup: 5 z 5 skupin.

```text
[
  {"key": "FL", "doc_count": 14},
  {"key": "TX", "doc_count": 12},
  {"key": "CA", "doc_count": 9},
  {"key": "NY", "doc_count": 8},
  {"key": "MI", "doc_count": 7}
]
```

`match` na poli `text` analyzuje slova a převádí je na malá písmena. `fuzziness: AUTO` dovolí podle délky tokenu 0, 1 nebo 2 úpravy. V prvním slově chybí o. `operator: and` vyžaduje obě slova, takže samotné Airport nestačí. `terms` agreguje jen nalezená letiště podle státu.

**Význam:** Vyhovuje 139 názvů, z toho 14 na Floridě a 12 v Texasu. Rozsah hledání je zde celá země; dotaz 3 pracoval s přesným podřetězcem a omezením států.

### 6. Kdo během letu nabírá další zpoždění? ES|QL a Query DSL

Z letů s oběma odchylkami spočítej přílet minus odlet, počet letů a maximální vzdálenost. Ze společností s více než 1 000 lety vyber pět nejvyšších průměrných změn.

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

Výstup: všech 5 řádků (`pocet`, `prumer`, `maximum_mil`, `airline`).

```text
[
  [2190, 3.1853881278538814, 1236, "MQ"],
  [4077, 0.4037282315428011, 1330, "EV"],
  [4129, 0.02203923468152095, 1735, "OO"],
  [3769, -0.6200583709206686, 3784, "AA"],
  [2795, -1.870840787119857, 2979, "US"]
]
```

Ekvivalent v Query DSL:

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

Výstup: 5 z 5 skupin.

```text
[
  {
    "key": "MQ",
    "doc_count": 2190,
    "prumer": {"value": 3.1853881278538814},
    "maximum_mil": {"value": 1236.0}
  },
  {
    "key": "EV",
    "doc_count": 4077,
    "prumer": {"value": 0.4037282315428011},
    "maximum_mil": {"value": 1330.0}
  },
  {
    "key": "OO",
    "doc_count": 4129,
    "prumer": {"value": 0.02203923468152095},
    "maximum_mil": {"value": 1735.0}
  },
  {
    "key": "AA",
    "doc_count": 3769,
    "prumer": {"value": -0.6200583709206686},
    "maximum_mil": {"value": 3784.0}
  },
  {
    "key": "US",
    "doc_count": 2795,
    "prumer": {"value": -1.870840787119857},
    "maximum_mil": {"value": 2979.0}
  }
]
```

`FROM` čte lety, `WHERE` ponechá nezrušené s oběma časy. `EVAL` odčítá minuty pro každý let, `STATS … BY` seskupí dopravce. Druhý `WHERE` filtruje už vypočtené počty. `SORT` a `LIMIT` vyberou první pětici. Ekvivalent v DSL používá `exists`, skript Painless uvnitř `avg`, `max` a `terms` s `min_doc_count: 1001`. Velikost 14 pokrývá všechny dopravce, `bucket_sort` zkrátí až seřazené skupiny. Shodu průměrů rozhoduje kód. Jeden primární shard vylučuje ztrátu kandidátů při slučování shardů.

**Význam:** Obě varianty dávají stejné pořadí a hodnoty, ES|QL jako řádky a DSL jako vnořené skupiny. MQ přidá v průměru 3,19 min, AA naopak 0,62 min dohání. Záporná změna ještě neznamená včasný přílet. Součet odchylek by tutéž prodlevu mohl započítat dvakrát.

### Rozložení dat po importu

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

`p` označuje primární shard a `r` repliku. Všechny tři primární shardy jsou `STARTED` na uzlu `elasticsearch`. Replika nesmí být na stejném uzlu jako primární shard, proto je `UNASSIGNED` a index je `yellow`. Data lze číst, výpadek jediného uzlu však nezastoupí jiná kopie. Pro `green` je možné přidat druhý uzel s TLS, případně na jednom uzlu nastavit nula replik bez získání redundance. `allocation` zahrnuje i systémové indexy, proto vidíme 54 přidělených a 6 nepřidělených shardů. `disk.used` zahrnuje celý souborový systém; samotné indexy zabíraly 17 MB.

## Vizualizace

[Osm panelů a interpretace](results/README.md) · [Postup v Lens](results/HOWTO.md) · [NDJSON](results/dashboard.ndjson). Společný čas a filtry dovolují přejít z celkového provozu ke konkrétnímu dopravci, letišti a hodině. Všechny panely používají `flights`.

## Další specifika a závěr

Jednouzelové nasazení se snadno opakuje, ale nedokáže převzít provoz při výpadku. Výhodou vlastního mapování je možnost použít stejný název letiště pro tolerantní hledání i přesné řazení. Rozdíl mezi 2 271 plánovanými a 2 261 nezrušenými odlety z ATL ukazuje, proč je nutné u každé metriky znát filtr. Pro dlouhodobé srovnání by bylo potřeba doplnit celé období a časová pásma jednotlivých letišť.

## Prohlášení o použití AI

OpenCode s modelem OpenAI GPT-6.3 Astra byl použit při revizi konfigurace, skriptů, notebooku, dotazů, objektů Lens a dokumentace i při testování v Dockeru. První kontrola předpokládala, že po zpřístupnění clusteru je připraveno i API účtů. Čistý start ukázal chybu 503, proto skript opakuje jen takto odmítnuté požadavky. V dotazu 6 bylo třeba sjednotit zacházení s chybějícími hodnotami a omezit počet skupin až po filtraci. Dřívější snímek se třemi panely byl nahrazen snímkem aktuálního dashboardu.

## Zdroje a nástroje

- [Bureau of Transportation Statistics – údaje o letech a příčinách zrušení](https://www.transtats.bts.gov/)
- [Chromium](https://www.chromium.org/) – snímek dashboardu
- [Docker Compose](https://docs.docker.com/compose/) a [Docker Hub – Elastic](https://hub.docker.com/u/elastic)
- [Elastic – Elasticsearch, Kibana, Lens a Logstash](https://www.elastic.co/docs/), [výstup Elasticsearch](https://www.elastic.co/docs/reference/logstash/plugins/plugins-outputs-elasticsearch)
- [Git](https://git-scm.com/) a [Jupyter](https://jupyter.org/)
- [Kaggle – U.S. DOT, 2015 Flight Delays and Cancellations](https://www.kaggle.com/datasets/usdot/flight-delays)
- [Matplotlib](https://matplotlib.org/) a [NumPy](https://numpy.org/)
- [OpenAI – GPT-6.3 Astra](https://openai.com/) a [OpenCode](https://opencode.ai/)
- [pandas](https://pandas.pydata.org/), [Puppeteer](https://pptr.dev/) a [Python](https://docs.python.org/3/)
- [Seaborn](https://seaborn.pydata.org/)
