# Jak vytvořit osm panelů v Lens

Hotový [export](dashboard.ndjson) načítá `kibana-setup`. Pro zopakování postupu otevřete **Dashboards → Create dashboard → Create visualization → Lens**. Vyberte datový pohled `flights` a absolutní rozsah od `2015-01-01T00:00:00Z` do `2015-01-04T00:00:00Z`. Snímek používá UTC. Filtry níže patří do konkrétní vizualizace.

1. **Metric:** hlavní hodnota Count of records, doplňková Average of `arrival_delay`. Chybějící minuty nedoplňujte nulou.
2. **Donut:** KQL `cancelled: true`, výseče Top values `cancellation_reason` (5), velikost Count of records. Zapněte procenta, vypněte skupinu Other.
3. **Treemap:** Top 15 `origin_airport` sestupně podle Count of records. Velikost dlaždic určuje stejný počet, bez Other.
4. **Bar horizontal:** Top 14 `airline`, Count of records, sestupně podle počtu, bez Other. Zůstávají i zrušené lety.
5. **Line:** KQL `cancelled: false`, osa X histogram `@timestamp` po 1 h, dvě řady Average of `departure_delay` a Average of `arrival_delay`.
6. **Area stacked:** histogram `@timestamp` po 3 h, Y Count of records, rozpad Top 2 `cancelled` bez Other. Vrstvy jsou absolutní počty.
7. **Heat map:** X Top values `airline`, Y Top values `origin_airport` (limit 10 na obou osách, bez Other). Hodnota Average of `departure_delay`, zobrazit čísla. Pro čitelnost a stálé skupiny použijte KQL:

   ```text
   cancelled: false AND airline: (AA OR DL OR EV OR MQ OR OO OR UA OR WN) AND origin_airport: (ATL OR DFW OR ORD OR LAX OR DEN OR IAH OR SFO OR PHX)
   ```

8. **Table:** KQL `cancelled: false`. Řádky Top 20 `origin_airport`, uvnitř Top 1 `destination_airport`, obojí podle počtu sestupně bez Other. Přidejte Count of records, Average of `distance` a Maximum of `arrival_delay`.

Panely uložte do knihovny a na společný dashboard. Při uložení dashboardu zahrňte časový rozsah. **Stack Management → Saved Objects → Export** se zapnutými souvisejícími objekty zahrne dashboard, osm objektů Lens a datový pohled. Stejný export poskytuje `POST /api/saved_objects/_export` s `includeReferencesDeep: true`. Číselníky mají vlastní datové pohledy, dashboard je nevyžaduje.
