# Letecká doprava v USA (2015)

[Dashboard v Kibaně](http://localhost:5601/app/dashboards#/view/dashboard-letecka-doprava) · [Export](dashboard.ndjson) · [Postup v Lens](HOWTO.md)

![Společný pohled na osm panelů v Kibaně](dashboard.png)

Hodnoty platí pro výchozí rozsah 1.–3. ledna v UTC bez dalších filtrů. Čas na ose je plánovaný místní čas uložený bez posunu. Třetí den končí v 15:05.

| Panel | Co je vidět a jak výsledek číst |
|---|---|
| 1. Metrika | 40 000 plánovaných letů. Průměrná odchylka příletu je +10,007 min. Počet zahrnuje i zrušené lety, průměr jen 38 995 dostupných hodnot. |
| 2. Prstencový graf | Z 923 zrušení připadá 494 na počasí (B, 53,52 %), 267 na dopravce (A, 28,93 %) a 162 na národní letecký systém (C, 17,55 %). Jmenovatelem jsou pouze zrušené lety. |
| 3. Treemap | Plocha udává počet plánovaných odletů. V čele jsou ATL (2 271), DFW (2 025) a ORD (1 924). Po vyloučení zrušených letů se pořadí DFW a ORD obrátí, viz dotaz 4. |
| 4. Sloupcový graf | WN má 8 275 plánovaných letů, tedy přibližně pětinu vzorku. Při srovnání dopravců proto dává smysl sledovat vedle počtu zpoždění i jejich podíl. |
| 5. Čárový graf | Obě křivky sledují tutéž skupinu podle hodiny plánovaného odletu. Dne 3. ledna ve 2:00 má přílet průměr +90,89 min. V hodině je jen devět letů, jeden s odchylkou +418 min. |
| 6. Plošný graf | Výška obou vrstev dohromady udává počet plánovaných letů. Dne 2. ledna mezi 6:00 a 9:00 jich bylo 3 473, z toho 46 zrušených. Prázdný konec časové osy je hranice výběru dat. |
| 7. Heatmapa | Sloupec je dopravce, řádek letiště odletu, barva průměrná odchylka odletu v minutách. AA má na DFW +31,80 min, na LAX +6,96 min. Bílá buňka znamená chybějící kombinaci. Počty letů se liší, proto z barvy nelze určit příčinu. |
| 8. Tabulka | Pro každé z 20 letišť uvádí jeden nejčastější cíl nezrušených letů. Z ATL je to FLL (58 letů, 581 mil, nejvyšší zpoždění příletu 55 min). Z LAX do JFK jich letělo 98, maximum bylo 204 min. |

Pro ověření souvislosti vyberte v heatmapě AA a DFW. Po použití filtrů ukáže první panel velikost vybrané skupiny a časové grafy rozliší, zda průměr zvyšuje krátká špička. Lokální filtry panelů přitom zůstávají aktivní.
