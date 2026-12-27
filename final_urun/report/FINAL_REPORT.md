# Ankara Rail Transit GIS — Final Report (`v1.0-final`)

**Course:** Hacettepe University · Faculty of Engineering · Department of Geomatics Engineering — **GMT 352 Geographical Information Systems**
**Release Tag:** `v1.0-final` (Feature Freeze)
**Core Stack:** PostgreSQL 15.14 + PostGIS 3.5.3 (`EPSG:32636`) · QGIS 3.x GeoPackage · Python (`geopandas`, `rasterio`, `psycopg2`, `scikit-learn`, `matplotlib`, `folium`)
**Reference Paper (Scopus Q1):** Brussel, M., Zuidgeest, M., Pfeffer, K., & van Maarseveen, M. (2019). *Access or Accessibility? A Critique of the Urban Transport SDG Indicator.* **ISPRS International Journal of Geo-Information**, 8(2), 67. https://doi.org/10.3390/ijgi8020067

---

## 1. Executive Summary

This report consolidates the final release (**`v1.0-final`**) of **Ankara Rail Transit GIS**, a **Spatial Decision Support System (SDSS)** and open-source GIS analysis pipeline developed for Ankara's urban rail network (Metro **M1–M4** and Ankaray **A1**, **54 stations**, **511,751 daily passengers** baseline) and its feeder bus system.

The project answers a single core planning question:

> *Where do Ankara residents actually have convenient public-transport access under UN SDG Indicator 11.2.1 when measured by population rather than land area, where are the capacity bottlenecks and terrain/accessibility barriers, and which peripheral corridors should be prioritised for peak-hour ring/feeder bus routes?*

Key headline outcomes from the frozen release:
- **Province-wide SDG 11.2.1 population coverage (`v5_population`):** **85.32%** (**5,295,517 / 6,206,673** WorldPop 2020 residents) live within the union of **500 m bus stop buffers** and **1,000 m rail station buffers** (**85.12%** bus-only; **14.94%** rail-only; **+0.20 pp** added by rail beyond bus).
- **Revised Mamak finding:** Replacing `v4`'s area-based proxy (`0.31%`) with WorldPop 2020 population revealed that **Mamak** has **0 rail stations** inside its boundary and only **1.56%** rail-buffer population coverage (**14,282 / 913,836**), yet **95.39%** (**871,687**) live within **500 m of an EGO bus stop**. Mamak lacks **high-capacity rail**, not basic stop-based access.
- **Data quality & transparency:** Publisher anomalies in **April and May 2024** monthly files are flagged (`is_anomaly = TRUE`) and excluded from seasonality, scaling, and scoring (`2024-Q2` = June only). Synthetic `service_alert` rows (260) were shifted to 2024, flagged `is_synthetic = TRUE`, trigger-guarded by a PostgreSQL state machine, and separated from the main priority score.
- **Peak-hour ring/feeder optimization (`v6_ring_analysis`):** Enriching EGO's **6,957** stops with **2,368** additional **OSM Overpass** bus stops (**9,325 total**) and matching **665 real EGO timetables** identified **20 priority ring-bus corridors**, led by **Ahi Mesut Mh. → Eryaman 1-2 (M3)** (`86.7`), **Atakent Mh. → Devlet Mahallesi (M3)** (`83.4`), and **Mareşal Çakmak Mh. → Harikalar Diyarı (M3)** (`81.3`).

---

## 2. Methodology and Data Evolution (`v2` → `v6`)

The system evolved through five documented stages, preserving earlier directories (`v2`–`v4`) as reproducible snapshots while freezing `v5_population` and `v6_ring_analysis` as the final deliverable outputs:

| Dimension | `v2_prototype_synthetic` | `v3_official_ego` | `v4_frequency_ml` | `v5_population` | `v6_ring_analysis` |
|---|---|---|---|---|---|
| **Primary Role** | Initial synthetic prototype | Official EGO baseline | Timetable & ML expansion | Population SDG 11.2.1 & 3NF DB | Ring/feeder corridor optimization |
| **Schema / Storage** | 7 tables | 7 tables | 9 tables (+2 views) | **12 tables (+3 views)** | Consumes `ankara_rail_v5.gpkg` |
| **Bus Stops & Routes** | 651 synthetic/urban | 6,957 real EGO | 6,957 real EGO (CSV `bus_lines`) | **6,957 real EGO + 3NF `bus_route` (520) & `stop_route` (31,062)** | **9,325 merged (`6,957` EGO + `2,368` OSM)** |
| **SDG 11.2.1 Metric** | Area % | Area % | Area % | **WorldPop 2020 100 m pop % (`ST_DWithin` union)** | Reuses WorldPop 2020 raster |
| **Timetables & Seasonality** | Synthetic | Official baseline only | 665 timetables + 11/12 monthly files | **665 timetables; Apr/May excluded (9/12 clean)** | **Real 07:00–09:00 / 17:00–19:00 headways** |
| **`ridership_record`** | 1,944 synthetic | 702 (54 off. + 648 sim.) | 637 (54 off. + 583 scaled) | **529 (54 off. + 475 clean scaled)** | — |
| **`service_alert`** | Synthetic | 260 (2026) | 260 (2026) | **260 (2024, `is_synthetic=TRUE`, trigger)** | — |
| **Analytical Additions** | Basic PostGIS | Real EGO `Q1–Q6` | `A1` proxy + K-Means (`k=4`) | **±10 weight sensitivity, `NO-PPT` & `ALERTS` scenarios** | **2 km grid scoring, Top 20 corridors, Folium + app** |

### 2.1 Database Architecture (`ankara_rail_v5` — 12 Tables, 3 Views)
All spatial tables use **EPSG:32636 (WGS 84 / UTM 36N)** with **GiST** spatial indexes:
- **Reference tables (real-world exact counts; no fake rows added):** `district` (**25**), `rail_line` (**5**), `rail_station` (**54**).
- **Data / transactional / junction tables (all > 200 rows):** `population_grid` (**164,727**), `stop_route` (**31,062**), `bus_stop` (**6,957**), `transit_schedule` (**665**), `ridership_record` (**529**), `bus_route` (**520**), `capacity_priority` (**432** = 8 periods × 54 stations), `service_alert` (**260**), `monthly_mode_ridership` (**214**).
- **Derived views:** `v_bus_stop_route_count`, `v_bus_stop_route_freq`, `v_mode_seasonality`.
- **Triggers & functions:** `trg_station_enrich` (auto-assigns `district_id`), `trg_bus_stop_enrich` (auto-assigns `district_id` and KNN `nearest_station_id` / `dist_to_station_m`), `trg_alert_status_guard` (enforces valid state-machine transitions), and `compute_capacity_priorities(...)` (supports `v3`, `v5`, `NO-PPT`, and `ALERTS` modes).

### 2.2 Theoretical Alignment (Brussel et al., 2019)
Following Brussel et al. (2019), SDG Indicator 11.2.1 captures physical proximity to transit infrastructure rather than effective accessibility to jobs, services, and opportunities. This motivated upgrading from area-% to population-based coverage (`Q1`), while explicitly separating the paper's core critique from the project's own engineering additions (load pressure `pax_per_trip`, feeder frequency `v_bus_stop_route_freq`, point-based elevation relief, monthly seasonality, and OSM `wheelchair=*` audit).

### 2.3 Legal, Ethical & Licensing Compliance
- **KVKK (Law No. 6698) & GDPR:** Zero individual Ankarakart IDs or personal trip trajectories are stored; only aggregated station/mode figures are used.
- **OpenStreetMap (ODbL 1.0)** and **WorldPop 2020 (CC BY 4.0):** Properly attributed.
- **Law No. 5378 (Accessibility):** Audited via `has_elevator`, `has_tactile_paving`, `osm_wheelchair`, and 500 m elevation relief.
- **EGO / Şeffaf Ankara & Transit TR:** EGO files have no explicit open-data licence stated by the publisher (noted for academic transparency); Transit TR reference snapshot is MIT / Apache-2.0.

---

## 3. Key Findings (Accessibility & Ring Candidates)

### 3.1 UN SDG 11.2.1 Population Coverage (`v5_population/sql/queries_v5_output.txt`)
- **Province-wide (`Q1b`):** **5,295,517 / 6,206,673 (85.32%)** combined coverage; **5,283,303 (85.12%)** within 500 m of a bus stop; **927,525 (14.94%)** within 1,000 m of a rail station.
- **Top urban districts (`Q1`):**

| District | Ref Pop (OSM/TÜİK) | WorldPop 2020 | Rail Stations | Bus 500 m % | Rail 1,000 m % | Combined % |
|---|---:|---:|---:|---:|---:|---:|
| Keçiören | 923,404 | 853,133 | 6 | 96.94% | 35.52% | **96.96%** |
| Altındağ | 412,267 | 471,761 | 5 | 96.84% | 17.04% | **96.84%** |
| Çankaya | 937,546 | 701,982 | 24 | 94.50% | 27.92% | **95.63%** |
| Mamak | 682,279 | 913,836 | 0 | **95.39%** | **1.56%** | **95.39%** |
| Pursaklar | 161,926 | 228,563 | 0 | 95.33% | 0.00% | **95.33%** |
| Yenimahalle | 701,638 | 455,579 | 12 | 94.03% | 34.50% | **94.47%** |
| Etimesgut | 617,229 | 1,020,871 | 3 | 94.24% | 4.16% | **94.35%** |
| Sincan | 571,889 | 891,029 | 4 | 70.20% | 15.06% | **70.32%** |

- **Sanity check (`Q1c`):** Province-wide WorldPop total is **+6.95%** above summed OSM/TÜİK district populations (`6,206,673` vs `5,803,482`), but district-level deviations are substantial (e.g. Akyurt **+101.49%**, Evren **−89.73%**, Etimesgut **+65.40%**, Yenimahalle **−35.07%**) because constrained building-footprint disaggregation is not re-calibrated to ADNKS district totals.

### 3.2 Rail Demand, Capacity Priority, Weight Sensitivity & Seasonality (`v5`)
- **Rail line totals (`Q3`):** **M1** 197,115 pax/day (12 st., 28.59 km OSM), **M2** 108,354 (11 st., 34.08 km), **A1** 98,386 (11 st., 17.18 km, `366.9` proxy trips/day), **M3** 69,683 (11 st., 31.37 km), **M4** 38,213 (9 st., 25.32 km).
- **Top capacity priorities (`Q4`, `2024-BASE`):** **15 Temmuz Kızılay Millî İrade (M1)** `72.00` (CRITICAL), **Sıhhiye (M1)** `35.26` (HIGH), **Kızılay (A1)** `31.74` (HIGH), **Söğütözü (M2)** `31.16` (HIGH), **Millî Kütüphane (M2)** `30.77` (HIGH).
- **A1 rank-shift caveat (`Q4b`):** Earlier `v3 → v4` jumps (e.g. Kızılay A1: `21.10 → 31.74`, +14 ranks; Dikimevi A1: `18.42 → 27.56`, +16 ranks) resulted purely from **filling missing `A1` trip counts** with `EGO_TIMETABLE_PROXY`, not real service recovery.
- **Weight sensitivity (`06_weight_sensitivity.py`, ±10 around assumed `45/25/15`):**
  - `Demand −10` / `Demand +10` / `PPT +10`: **10/10** Top-10 overlap.
  - `PPT −10` / `Gap −10`: **9/10** Top-10 overlap.
  - **`Gap +10` (`45/25/25`):** **7/10** overlap (most sensitive: Çayyolu, İstanbul Yolu, Bilkent enter; Dikimevi, Akköprü, Koru leave).
- **Elevation relief & accessibility (`Q5`, `Q8b`):** Highest 500 m bus-stop vertical ranges are **Dutluk (M4)** `57.0 m`, **Demetevler (M1)** `56.0 m`, and **Kuyubaşı (M4)** **`50.0 m`** (`has_elevator = f`). OSM `wheelchair=*` tags across the 54 stations: **38 `unknown`**, **13 `yes`**, **2 `limited`**, **1 `no`**.
- **2024 clean seasonality (`Q8`):** Across the **9 clean months** (Oct 2024 absent; Apr/May 2024 excluded as anomalies), rail share (Metro + Ankaray) ranges between **29.5% (Feb)** and **32.2% (Jun)**.
- **Feeder frequency (`Q7`) & first/last-mile gap (`Q6`):** Top 500 m weekday feeder hubs are **Ulus (M1)** `16,101` trips, **Kızılay (M1/A1)** `12,903`, **Sıhhiye (M1)** `12,143`, and **Dışkapı (M4)** `11,889`. In `Q6`, **Mamak** has **840 / 854 (98.4%)** bus stops beyond 1,000 m of rail (avg **6,600 m**).

### 3.3 Exploratory K-Means Add-on (`k=4`, weak Silhouette = `0.302`)
Strictly an exploratory typology (not used in SDG 11.2.1 coverage or priority rankings):
- **Cluster 1 — Mega Transfer Hub (`n=1`):** Kızılay M1 (55,353 pax, score `72.0`).
- **Cluster 2 — High-Freq Feeder Hub (`n=4`):** avg 16,689 pax, **13,259 weekday feeder trips**.
- **Cluster 3 — Steep-Terrain Feeder (`n=19`):** avg **35.5 m** elevation relief.
- **Cluster 4 — Standard / Suburban (`n=30`):** avg 7,937 pax, 1,252 weekday trips.

### 3.4 Top 20 Ring / Feeder Corridor Candidates (`v6_ring_analysis/ring_candidates_top20_v6_osm.csv`)
Using a **2,000 m grid**, **9,325 merged EGO + OSM bus stops**, a **1.30 road-detour factor**, **22 km/h** average feeder speed, and **5 min** turnaround per end, the highest-scoring peak-hour feeder corridors (`07:00–09:00` / `17:00–19:00` weekdays) are:

| Rank | Corridor | District | Score | WorldPop | Stops (+OSM) | AM Peak Trips | Est. Road km | Round-Trip min | Headway (min) | Min Vehicles |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Ahi Mesut Mh. → Eryaman 1-2 (M3) | Etimesgut | **86.7** | 196,688 | 64 (+2) | 4.9 | 6.08 | 43.2 | 15 | 3 |
| 2 | Atakent Mh. → Devlet Mahallesi/1910 Ankaragücü (M3) | Etimesgut | **83.4** | 200,656 | 44 (+3) | 9.6 | 4.05 | 32.1 | 15 | 3 |
| 3 | Mareşal Çakmak Mh. → Harikalar Diyarı (M3) | Sincan | **81.3** | 152,565 | 80 (+1) | 15.5 | 3.74 | 30.4 | 15 | 3 |
| 4 | Ayyıldız Mh. → Devlet Mahallesi/1910 Ankaragücü (M3) | Etimesgut | **79.2** | 174,087 | 30 (+0) | 10.4 | 6.19 | 43.8 | 15 | 3 |
| 5 | Malazgirt Mh. → GOP (M3) | Sincan | **72.5** | 118,074 | 46 (+0) | 12.0 | 4.46 | 34.3 | 15 | 3 |
| 6 | Üreğil Mh. → Dikimevi (A1) | Mamak | **72.5** | 106,781 | 82 (+16) | 19.4 | 7.22 | 49.4 | 15 | 4 |
| 7 | Şahintepe Mh. → Dikimevi (A1) | Mamak | **71.0** | 104,011 | 95 (+19) | 21.8 | 4.77 | 36.0 | 15 | 3 |
| 8 | Esertepe Mh. → Şehitler (M4) | Keçiören | **68.5** | 122,973 | 51 (+12) | 13.4 | 2.18 | 21.9 | 15 | 2 |
| 9 | Altıağaç Mh. → Dikimevi (A1) | Mamak | **68.3** | 98,175 | 70 (+20) | 16.4 | 4.31 | 33.5 | 15 | 3 |
| 10 | Atapark Mh. → Şehitler (M4) | Keçiören | **67.4** | 73,983 | 99 (+51) | 10.2 | 2.84 | 25.5 | 15 | 2 |
| 11 | Yayla Mh. → Şehitler (M4) | Keçiören | **67.2** | 57,353 | 113 (+26) | 10.6 | 4.02 | 32.0 | 20 | 2 |
| 12 | Harman Mh. → Dikimevi (A1) | Mamak | **67.1** | 116,969 | 60 (+24) | 26.9 | 2.65 | 24.5 | 15 | 2 |
| 13 | Yeşilbayır Mh. → Dikimevi (A1) | Mamak | **63.6** | 63,837 | 70 (+17) | 13.6 | 10.39 | 66.7 | 15 | 5 |
| 14 | Tepecik Mh. → Dikimevi (A1) | Mamak | **63.0** | 53,761 | 74 (+14) | 13.7 | 9.63 | 62.5 | 20 | 4 |
| 15 | Battalgazi Mh. → Mecidiye (M4) | Altındağ | **62.9** | 64,420 | 60 (+9) | 16.0 | 5.91 | 42.2 | 15 | 3 |
| 16 | Merkez Mh. → Dutluk (M4) | Pursaklar | **62.8** | 49,724 | 54 (+2) | 10.3 | 6.97 | 48.0 | 20 | 3 |
| 17 | Yıldıztepe Mh. → Mecidiye (M4) | Altındağ | **62.0** | 48,151 | 49 (+0) | 13.5 | 2.91 | 25.9 | 20 | 2 |
| 18 | İstasyon Mh. → İstanbul Yolu (M3) | Etimesgut | **61.2** | 46,248 | 65 (+2) | 7.1 | 5.78 | 41.5 | 20 | 3 |
| 19 | Feridun Çelik Mh. → Mecidiye (M4) | Altındağ | **60.9** | 39,727 | 67 (+12) | 13.6 | 7.54 | 51.1 | 20 | 3 |
| 20 | Akşemsettin Mh. → Dikimevi (A1) | Mamak | **60.8** | 25,587 | 78 (+30) | 12.4 | 7.64 | 51.7 | 25 | 3 |

Notice the clear geographic pattern: **western M3 corridors (Etimesgut/Sincan)** dominate the top 5 due to high WorldPop density and lower peak-hour bus frequencies (4.9–15.5 AM trips), while **Mamak → Dikimevi (A1)** accounts for **7 of the Top 20** candidates — reinforcing the `v5` finding that Mamak is heavily dependent on long bus routes to reach rail.

### 3.5 Known Limitations & AI-Use Statement
- **Euclidean buffers & no disaggregation:** `500 m / 1,000 m` straight-line buffers ignore street-network barriers/slope, and WorldPop lacks sex, age, and disability splits.
- **Point-based relief ≠ continuous slope:** `elev_relief_m` reflects `max − min` bus-stop elevation within 500 m.
- **Synthetic/proxy components:** `service_alert` (`is_synthetic = TRUE`), `A1` `EGO_TIMETABLE_PROXY`, scaled monthly station rows (`475`), and weak-silhouette K-Means (`0.302`) support exploratory analysis only and cannot replace verified official transit data for capital investment.
- **AI-use statement:** AI assisted with pipeline prototyping, UTF-8 cleaning, SQL/diagram drafting, test scripts, and exploratory clustering. All numbers, spatial joins, WorldPop pixel totals, trigger tests, and CSV outputs were executed directly in PostgreSQL/PostGIS and Python on real downloaded datasets.

---

## 4. Resulting Product and Usage Guide

### 4.1 Deliverable Entry Points
- **Single browser portal:** [`../index.html`](../index.html)
- **SDG 11.2.1 web summary (`v5`):** [`../web/index.html`](../web/index.html)
- **Ring candidates interactive map (`v6.1 OSM`):** [`../v6_ring_analysis/ring_analysis_map_v6_osm.html`](../v6_ring_analysis/ring_analysis_map_v6_osm.html)
- **Standalone transfer & ring simulator (`v6.1`):** [`../v6_ring_analysis/app/index.html`](../v6_ring_analysis/app/index.html)
- **Root overview & evolution:** [`../README.md`](../README.md)

### 4.2 Quick Usage — Zero Server Setup (QGIS & Browser)
1. **Interactive web outputs:** Open `index.html`, `web/index.html`, `v6_ring_analysis/ring_analysis_map_v6_osm.html`, or `v6_ring_analysis/app/index.html` directly in any modern browser.
2. **QGIS inspection:** Drag and drop `v5_population/data/ankara_rail_v5.gpkg` (7 spatial layers + 7 attribute tables, `EPSG:32636`) and/or `v6_ring_analysis/merged_bus_stops_v6.gpkg` (9,325 stops) into QGIS 3.x.

### 4.3 Full Rebuild from Empty PostgreSQL / PostGIS Database (`v5_population`)
```powershell
cd v5_population
psql -U postgres -c "DROP DATABASE IF EXISTS ankara_rail_v5;"
psql -U postgres -c "CREATE DATABASE ankara_rail_v5;"
psql -U postgres -d ankara_rail_v5 -f sql/schema_v5.sql
python scripts/02_load_and_generate_v5.py
psql -U postgres -d ankara_rail_v5 -f sql/test_alert_trigger.sql
psql -U postgres -d ankara_rail_v5 -f sql/queries_v5.sql > sql/queries_v5_output.txt
python scripts/06_weight_sensitivity.py
python scripts/03_export_gpkg_v5.py
python scripts/04_station_clustering_ml.py
python scripts/05_generate_figures.py
```

*(Database connection settings are read from `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, and `PGPASSWORD` environment variables.)*
