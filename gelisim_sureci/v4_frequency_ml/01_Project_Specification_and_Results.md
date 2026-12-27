# Ankara Rail Transit Station Analysis (v4 – Frequency, Seasonality & ML)
## Passenger Density, Multi-Modal Accessibility, Real Timetables & Station Typology

**Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
**DBMS:** PostgreSQL 15.14 + PostGIS 3.5.3 (`ankara_rail_v4`) · **CRS:** EPSG:32636 (WGS 84 / UTM 36N)
**Standalone QGIS Package:** `data/ankara_rail_v4.gpkg` (7 spatial layers + 5 attribute tables)
**Reference Paper (Scopus Q1):** Brussel, M., Zuidgeest, M., Pfeffer, K., & van Maarseveen, M. (2019). *Access or Accessibility? A Critique of the Urban Transport SDG Indicator.* **ISPRS International Journal of Geo-Information**, 8(2), 67. https://doi.org/10.3390/ijgi8020067

---

## 1. Problem Definition & UN SDG 11.2.1 Linkage
Ankara's urban rail network (Metro **M1–M4** and Ankaray **A1** — 54 stations) carries **511,751 daily passengers** (official EGO Sep/Oct 2024 baseline). Yet station-level ridership, feeder-bus schedules, monthly seasonality, terrain difficulty, and overcrowding bottlenecks are typically stored in disconnected files. This creates two planning blind spots:
1. High-demand transfer hubs face peak-hour overcrowding without fair, cross-line capacity prioritization (in v3, `A1` Ankaray lacked trip counts).
2. Large peripheral districts (notably **Mamak**, population 682,279) remain severely underserved by high-capacity rail.

- **UN SDG Target 11.2 / Indicator 11.2.1** (*Proportion of population that has convenient access to public transport*): UN-Habitat defines convenient access as **500 m** (bus) and **1,000 m** (metro/rail).
- **Mamak Spillover Note:** In `Q1`, Mamak has **0 stations** and **0** rail pax inside its boundary, yet shows **1.08 km² (0.31%)** coverage solely due to 1,000 m buffer spillover from adjacent Çankaya stations (**Dikimevi** and **Kurtuluş**).
- **How v4 Contributes:** Combines PostGIS buffers (`ST_Buffer`, `ST_Intersection`, `ST_DWithin`) and KNN (`<->`) with **real EGO scheduled trips** (`transit_schedule`), **2024 monthly mode-level seasonality** (`monthly_mode_ridership`), **OSM rail line geometries**, **elevation relief**, and **K-Means (k=4) station clustering**.

### Scopus Paper Alignment — Brussel et al. (2019)
Brussel et al. (2019, *ISPRS IJGI* 8(2), 67) critique SDG 11.2.1 for measuring raw physical proximity ("supply") rather than **effective accessibility**.

| Brussel et al. (2019) Critique | v4 Implementation (Table / Field / Query) |
|---|---|
| Proximity alone ignores overcrowding | `ridership_record.avg_daily_pax` & generated `pax_per_trip` (`Q3`, `Q4`) |
| Ignores service frequency & load pressure | `transit_schedule` (665 EGO timetables; `A1-D`/`A1-G` proxy fills `A1` `avg_daily_trips`) (`Q4`, `Q7`) |
| Stops treated in isolation (no transfers) | 500 m real EGO bus stop count, `route_count` (`Q2`), and scheduled `weekday_feeder_trips` (`Q7`) |
| Ignores physical access barriers / terrain | Real EGO `elevation_m` (`yukseklik`) relief (`Q5`) + OSM `wheelchair=*` audit (`Q8b`) |
| Static snapshots hide seasonal swings | `monthly_mode_ridership` 2024 official mode totals & daily-avg indices (`Q8`, Fig. 5) |

---

## 2. Legal, Ethical & Licensing Aspects
- **KVKK (Law No. 6698) & GDPR:** Zero individual Ankarakart smart-card IDs or trip trajectories are stored. Only aggregated station-level and mode-level statistics are used.
- **OpenStreetMap — ODbL 1.0:** Station points, rail line geometries, and 25 district boundaries (`admin_level=6`) carry full attribution (`© OpenStreetMap contributors`).
- **Law No. 5378 (Law on Persons with Disabilities):** Station accessibility flags, OSM `wheelchair=*` audit (`yes`: 13, `limited`: 2, `no`: 1, `unknown`: 38), and `Q5` elevation relief highlight barrier-free transit gaps (notably **Kuyubaşı M4**: 50.0 m relief, `has_elevator = f`).
- **Third-Party Software & Data Licenses:**
  - `egomac` / Transit TR timetable snapshot reference: **MIT** (`byigitt/egomac`) / **Apache-2.0** (Transit TR repository).
  - **EGO General Directorate / Şeffaf Ankara published data:** Published public service information (Sep/Oct 2024 spreadsheets, 2024 monthly mode files, `bus_stops.gpkg`, `ego.gov.tr` timetables); **no explicit open-data license is specified** by the publisher — noted transparently for academic use.
- **Data Provenance Transparency:** Every `ridership_record` row explicitly labels `data_source` (`EGO_OFFICIAL` vs `EGO_SCALED_SEASONAL`) and `trips_source` (`EGO_OFFICIAL` vs `EGO_TIMETABLE_PROXY`). `service_alert` (260 rows) is synthetic.

---

## 3. Mini-World, Actors, Stakeholders & Requirements
**Mini-world:** Ankara's **25 districts** contain **5 rail lines** (`M1–M4`, `A1`) with OSM route geometries, **54 stations** (**511,751 daily pax** baseline), **6,957 real EGO bus stops**, **665 real EGO timetables**, and **11 official 2024 monthly mode-level files** (214 rows).

| Actor | System Usage |
|---|---|
| **Commuter / Passenger** | Find nearest station & feeder bus frequency, check elevator/wheelchair tags & elevation relief, report outages. |
| **EGO Operations Officer** | Validate `service_alert` events, coordinate extra peak dispatches, close resolved incidents. |
| **Transit Planner** | Compare `v3 vs v4` priority rankings, review `Q7` feeder frequency & `Q8` seasonality, adjust headways. |
| **GIS / Urban Analyst** | Ingest OSM lines, EGO Excel & timetable snapshots, run SDG 11.2.1 & K-Means clustering, export GeoPackages. |
| **System Admin** | Manage roles, backups, and KVKK compliance. |

**Key Stakeholders:** EGO General Directorate, Ankara Metropolitan Municipality, Ministry of Transport & Infrastructure, disability advocacy groups, daily commuters.

**Functional Requirements:** FR-01 spatial enrichment triggers (`district_id`); FR-02 KNN nearest-station distance; FR-03 generated `pax_per_trip` + `EGO_TIMETABLE_PROXY` for `A1`; FR-04 `compute_capacity_priorities()` with `v3`/`v4` comparison mode; FR-05 SDG 11.2.1 buffer, gap & elevation queries; FR-06 `service_alert` state-machine lifecycle; FR-07 frequency-aware feeder integration (`v_bus_stop_route_freq`) & K-Means station typology.

**Non-Functional Requirements:** Projected metric CRS **EPSG:32636** with **GiST** spatial indexes; **3NF** relational integrity (PK/FK/UNIQUE/CHECK); KVKK privacy by design; GitHub-ready portable repo (< 25 MB/file).

---

## 4. Database Realisation & Row-Count Justification (`ankara_rail_v4` — 9 Tables)

| Table | Rows | Type | Source |
|---|---:|---|---|
| `bus_stop` | **6,957** | Data (real) | Real EGO `bus_stops.gpkg` (UTF-8 repaired) + KNN trigger |
| `transit_schedule` | **665** | Data (real) | Deduplicated `ego.gov.tr` timetables (Transit TR snapshot) |
| `ridership_record` | **637** | Transactional | 54 `EGO_OFFICIAL` + 583 `EGO_SCALED_SEASONAL` (11/12 mode files) |
| `capacity_priority` | **324** | Transactional | 6 periods (`2024-BASE-V3`, `2024-BASE`, `2024-Q1..Q4`) × 54 stations |
| `service_alert` | **260** | Transactional | Synthetic operational incidents (reused from v3) |
| `monthly_mode_ridership` | **214** | Data (real) | 11 official 2024 monthly mode-level EGO Excel files |
| `rail_station` | **54** | Reference (real) | Official EGO Metro (43) + Ankaray (11) |
| `district` | **25** | Reference (real) | Real OSM Ankara districts (`admin_level=6`) |
| `rail_line` | **5** | Reference (real) | `M1–M4`, `A1` + OSM route geometries |

**Row-count justification:** All **6** data/transactional tables exceed **200 rows**; the **3** reference tables preserve Ankara's exact real-world counts.

---

## 5. Key Verified Results (`sql/queries_v4_output.txt`)

- **Q1 — SDG 11.2.1 Catchment (1,000 m):** Yenimahalle **13.66%** (31.78 km², 12 st.), Keçiören **8.06%** (6 st.), Çankaya **7.04%** (24 st., 288,133 pax/day). **Mamak** (682,279 pop.): **0 stations**, **0 pax**, **1.08 km² (0.31%)** spillover.
- **Q3 — Rail Lines & OSM Track Length:** `M1` 197,115 pax (28.59 km OSM mapped), `M2` 108,354 (34.08 km), **`A1` 98,386 (17.18 km, 366.9 proxy trips/day, 24.4 avg pax/trip)**, `M3` 69,683 (31.37 km), `M4` 38,213 (25.32 km). *(OSM lengths reflect double-track route relations.)*
- **Q4 / Q4b — Fair `A1` Recovery (`v3 → v4`):**
  - **15 Temmuz Kızılay Millî İrade (A1):** `21.10 → 31.74` (**+10.64**), rank **17 → 3** (**+14**), `MEDIUM → HIGH`.
  - **Dikimevi (A1):** `18.42 → 27.56` (**+9.14**), rank **22 → 6** (**+16**).
  - **AŞTİ (A1):** `17.76 → 23.20` (**+5.44**), rank **23 → 14** (**+9**), `LOW → MEDIUM`.
  - **Beşevler (A1):** `10.13 → 14.66`, rank gain **+13**.
- **Q5 — Elevation Relief (500 m):** **Dutluk (M4)** 57.0 m, **Demetevler (M1)** 56.0 m, **Kuyubaşı (M4)** **50.0 m** (`has_elevator = f`).
- **Q6 — First/Last-Mile Gap (> 1,000 m):** **Mamak** 840/854 (**98.4%**, avg **6,600 m**); **Çankaya** 1,077/1,437 (74.9%); **Etimesgut** 609/720 (84.6%); outer districts 100%.
- **Q7 — Frequency-Aware Feeder Access (500 m):** **Ulus (M1)** 16,101 weekday trips (557 matched routes); **Kızılay (M1/A1)** 12,903; **Sıhhiye (M1)** 12,143; **Dışkapı (M4)** 11,889.
- **Q8 — 2024 Mode Totals & Shares (11/12 official files):** Rail share (Metro + Ankaray) averages **~30–32%** in normal months (e.g. Mar 30.3%, Sep 31.5%, Nov 31.9%, Dec 31.6%).
- **Q8b — OSM `wheelchair=*` Audit:** `unknown`: **38**, `yes`: **13**, `limited`: **2**, `no`: **1**.
- **AI/ML K-Means (`k=4`, `seed=352`, Silhouette = `0.302`):**
  - *Cluster 1 — Mega Transfer Hub* (`n=1`): Kızılay M1 (55,353 pax, score 72.0).
  - *Cluster 2 — High-Freq Feeder Hub* (`n=4`): avg 16,689 pax, **13,259 weekday feeder trips**.
  - *Cluster 3 — Steep-Terrain Feeder* (`n=19`): avg **35.5 m** elevation relief.
  - *Cluster 4 — Standard / Suburban* (`n=30`): avg 7,937 pax, 1,252 weekday trips.

---

## 6. Known Limitations & Data Quality Notes
1. **Point-based elevation relief ≠ DEM slope:** `elev_relief_m` (`max − min` of EGO bus stops within 500 m) captures vertical range, not continuous walking-path gradient.
2. **`A1` timetable proxy:** `A1` `avg_daily_trips` (`366.9/day`) is derived from `A1-D` (197/164/137) + `A1-G` (197/162/135) published timetables (`EGO_TIMETABLE_PROXY`), not observed Oct/Sep 2024 actual runs.
3. **2024 monthly mode-level files (11/12 & anomalies):** `2024 EKİM AYI EGO TOPLU TAŞIMA YOLCU VERİLERİ.xlsx` was absent locally (11/12 loaded; Sep/Nov midpoint used only as Metro's scaling denominator). Raw source files for **April 2024** (`705,682` total pax) and **May 2024** (lower rail values vs. normal months) are preserved unmodified and flagged as publisher-file anomalies.
4. **Scaled monthly station series:** Only the 54 baseline rows are directly measured station counts (`EGO_OFFICIAL`); the other 583 rows scale station demand uniformly by mode-level seasonality (`EGO_SCALED_SEASONAL`).
5. **No live GPS / travel speeds:** Accessibility relies on Euclidean/buffer distances and scheduled frequencies, not live vehicle speeds or delay telemetry.

---

## 7. Evolution: v2 → v3 → v4

| Metric / Feature | `v2_prototype_synthetic` | `v3_official_ego` | `v4_frequency_ml` |
|---|---|---|---|
| Tables | 7 | 7 | **9 (+2 views)** |
| `bus_stop` | 651 synthetic/urban | 6,957 real EGO | **6,957 real EGO (UTF-8 repaired)** |
| `transit_schedule` | — | — | **665 real EGO timetables (`Q7`)** |
| `monthly_mode_ridership` | — | — | **214 rows (11/12 2024 EGO files)** |
| `ridership_record` | 1,944 synthetic | 702 (54 off. + 648 sim.) | **637 (54 off. + 583 seasonal)** |
| `A1` Ankaray `avg_daily_trips` | Synthetic | `NULL` (penalized in `Q4`) | **366.9/day (`EGO_TIMETABLE_PROXY`)** |
| Rail line geometries | None | None | **OSM route geometries (`M1–M4`, `A1`)** |
| Mamak > 1,000 m gap (`Q6`) | 66.7% (avg 1,129 m) | 98.4% (avg 6,600 m) | **98.4% (avg 6,600 m)** |
| AI/ML & Figures | — | — | **K-Means (k=4, sil. 0.302) + 5×300 DPI** |

---

## 8. AI for UN SDG 11.2.1
- **Actual role in this project:** AI assisted with pipeline prototyping, UTF-8 mojibake/name cleaning, SQL/diagram drafting, and implementing reproducible **K-Means (k=4)** station typology clustering.
- **Future applications:** Imputing missing monthly/line counts from multi-year EGO archives, real-time overcrowding alerts, and feeder-bus optimization targeting Mamak and outer districts.
- **Policy caveat:** Synthetic, proxy, and AI-imputed values support exploratory analysis and software testing, but **cannot replace verified official transit data** in public policy or capital investment decisions.
