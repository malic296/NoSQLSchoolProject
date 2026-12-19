# Lety v USA · 1.–3. ledna 2015

[Kibana](http://localhost:5601/app/dashboards#/view/dashboard-letecka-doprava) · [Nastavení v Lens](HOWTO.md) · [Export](dashboard.ndjson)

![Osm panelů v Kibaně](dashboard.png)

| Panel | Co ukazuje |
|---|---|
| Metrika | 40 000 plánovaných letů. Průměrné zpoždění příletu je 10 minut z 38 995 známých hodnot. |
| Prstencový graf | Počasí způsobilo 494 z 923 zrušení (53,52 %). |
| Treemap | Nejvíc plánovaných odletů mělo ATL (2 271), pak DFW (2 025) a ORD (1 924). |
| Sloupcový graf | WN měl 8 275 letů, přibližně pětinu vzorku. |
| Čárový graf | 3. ledna ve 2:00 vystoupal průměr zpoždění příletu na 90,89 min. Z devíti letů měl jeden zpoždění 418 min. |
| Plošný graf | 2. ledna od 6 do 9 hodin bylo plánováno 3 473 letů, z toho 46 zrušených. |
| Heatmapa | Barva ukazuje průměr zpoždění odletu. U AA vyšlo DFW +31,80 min, LAX +6,96 min. |
| Tabulka | Nejčastějším cílem z ATL bylo FLL: 58 nezrušených letů, 581 mil, největší zpoždění příletu 55 min. |

Pro kontrolu heatmapy nastavte společný filtr. První panel ukáže 1 022 letů, ze kterých vychází průměr pro AA na DFW.

```text
airline: AA AND origin_airport: DFW AND cancelled: false
```
