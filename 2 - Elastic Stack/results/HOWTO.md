# Tvorba dashboardu v Lens

Hotový [export](dashboard.ndjson) načítá `kibana-setup`. Pro vlastní vytvoření otevřete **Dashboards → Create dashboard → Create visualization → Lens**.

Vyberte `flights` a období `2015-01-01 00:00` až `2015-01-04 00:00` UTC. U kategorií vypněte **Other**.

| Panel | Nastavení | Filtr panelu |
|---|---|---|
| Metric | Počet letů a průměr `arrival_delay` | — |
| Donut | Podíl letů podle `cancellation_reason` | `cancelled: true` |
| Treemap | 15 nejčastějších `origin_airport` podle počtu | — |
| Bar horizontal | Počet letů podle `airline`, top 14 | — |
| Line | `@timestamp` po hodině, průměry `departure_delay` a `arrival_delay` | `cancelled: false` |
| Area stacked | `@timestamp` po 3 h, počet letů podle `cancelled` | — |
| Heat map | X `airline`, Y `origin_airport`, barva a číslo = průměr `departure_delay` | KQL níže |
| Table | Top 20 odletových letišť a jejich nejčastější cíl, počet, průměr `distance`, maximum `arrival_delay` | `cancelled: false` |

Filtr heatmapy pro čitelný výběr dopravců a letišť:

```text
cancelled: false AND airline: (AA OR DL OR EV OR MQ OR OO OR UA OR WN) AND origin_airport: (ATL OR DFW OR ORD OR LAX OR DEN OR IAH OR SFO OR PHX)
```

Panely uložte do knihovny, dashboard včetně času. V **Stack Management → Saved Objects → Export** zahrňte i související objekty.
