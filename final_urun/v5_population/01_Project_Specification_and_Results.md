# Ankara Rail Transit Station Analysis (v5 – Population-based SDG 11.2.1)
## Passenger Density, Multi-Modal Accessibility, Real Timetables & Station Typology

**Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
**DBMS:** PostgreSQL 15.14 + PostGIS 3.5.3 (`ankara_rail_v5`) · **CRS:** EPSG:32636 (WGS 84 / UTM 36N)
**Standalone QGIS Package:** `data/ankara_rail_v5.gpkg` (7 spatial layers + 7 attribute tables)
**Reference Paper (Scopus Q1):** Brussel, M., Zuidgeest, M., Pfeffer, K., & van Maarseveen, M. (2019). *Access or Accessibility? A Critique of the Urban Transport SDG Indicator.* **ISPRS International Journal of Geo-Information**, 8(2), 67. https://doi.org/10.3390/ijgi8020067

---

## 1. Problem Definition & UN SDG 11.2.1 Linkage
Ankara's urban rail network (Metro **M1–M4** and Ankaray **A1** — 54 stations) carries **511,751 daily passengers** (official EGO Sep/Oct 2024 baseline). Yet station-level ridership, feeder-bus schedules, monthly seasonality, terrain difficulty, and overcrowding bottlenecks are typically stored in disconnected files. This creates two planning blind spots:
1. High-demand transfer hubs face peak-hour overcrowding without fair, cross-line capacity prioritization (in v3, `A1` Ankaray lacked trip counts).
2. Large peripheral districts (notably **Mamak**, OSM/TÜİK population 682,279; WorldPop 2020: 913,836) have **0 rail stations** inside their boundary and only **1.56%** rail-buffer population coverage, even though **95.39%** of their WorldPop residents live within **500 m of a bus stop**.

- **UN SDG Target 11.2 / Indicator 11.2.1** (*Proportion of population that has convenient access to public transport*): UN-Habitat defines convenient access as **500 m** (bus) and **1,000 m** (metro/rail). In `v5`, coverage is measured as the **population** inside the **union of 500 m bus stop buffers and 1,000 m rail station buffers** using **WorldPop 2020 Constrained 100 m** (`tur_ppp_2020_UNadj_constrained.tif`, **CC BY 4.0**), replacing v4's area-% proxy.
- **Mamak Revised Claim (v5 Phase 1):** Mamak has **0 rail stations** inside its boundary and **0** rail pax recorded in Mamak, with only **14,282 / 913,836 (1.56%)** of its WorldPop residents within 1,000 m of a rail station (spillover from adjacent Çankaya stations **Dikimevi** and **Kurtuluş**). However, **871,687 / 913,836 (95.39%)** live within **500 m of a real EGO bus stop**. Thus Mamak is **not** underserved in basic stop-based SDG 11.2.1 access — it specifically lacks **high-capacity rail** access.
- **SDG 11.2.1 Methodological Limits:** (1) **Euclidean distance** buffers (500 m / 1,000 m) ignore street network connectivity, barriers, and slope; (2) **no sex, age, or disability disaggregation** is available in WorldPop total counts (required by the official SDG 11.2.1 metadata).
- **How v5 Contributes:** Combines PostGIS buffers (`ST_Buffer`, `ST_Intersection`, `ST_DWithin`) and KNN (`<->`) with **WorldPop 2020 100 m population coverage**, **real EGO scheduled trips** (`transit_schedule`), **2024 monthly mode-level seasonality** (`monthly_mode_ridership`, Apr/May excluded), **OSM rail line geometries**, **elevation relief**, and an exploratory **K-Means (k=4) station clustering** add-on.

### Scopus Paper Alignment — Brussel et al. (2019)
Brussel et al. (2019, *ISPRS IJGI* 8(2), 67) criticise SDG 11.2.1 for measuring physical proximity ("access to infrastructure") rather than **effective accessibility to activities** (jobs, services, opportunities).

| Dimension | Attribution | v5 Implementation (Table / Field / Query) |
|---|---|---|
| Proximity ≠ accessibility to activities | **Brussel et al. (2019) core critique** | Motivated moving from area-% proxy to population coverage (`population_grid`, `Q1`) and noting Euclidean/activity-data limits |
| Overcrowding & load pressure | **Our addition** (not Brussel et al.) | `ridership_record.avg_daily_pax` & generated `pax_per_trip` (`Q3`, `Q4`) |
| Service frequency & feeder transfers | **Our addition** (not Brussel et al.) | `transit_schedule` (665 timetables), `bus_route` / `stop_route`, `v_bus_stop_route_freq` (`Q7`) |
| Terrain / elevation relief | **Our addition** (not Brussel et al.) | Real EGO `elevation_m` relief (`Q5`) + OSM `wheelchair=*` audit (`Q8b`) |
| Monthly seasonality | **Our addition** (not Brussel et al.) | `monthly_mode_ridership` clean 9/12 2024 files (`Q8`, Fig. 5; Apr/May excluded) |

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

## 4. Database Realisation & Row-Count Justification (`ankara_rail_v5` — 12 Tables)

| Table | Rows | Type | Source |
|---|---:|---|---|
| `population_grid` | **164,727** | Data (real) | WorldPop 2020 Constrained 100 m (CC BY 4.0) |
| `stop_route` | **31,062** | Junction (3NF) | Normalized M:N `bus_stop` ↔ `bus_route` (replaces CSV `bus_lines`) |
| `bus_stop` | **6,957** | Data (real) | Real EGO `bus_stops.gpkg` (UTF-8 repaired) + KNN trigger |
| `transit_schedule` | **665** | Data (real) | Deduplicated `ego.gov.tr` timetables (Transit TR snapshot) |
| `ridership_record` | **529** | Transactional | 54 `EGO_OFFICIAL` + 475 `EGO_SCALED_SEASONAL` (Apr/May 2024 excluded) |
| `bus_route` | **520** | Data (real) | Distinct EGO route tokens (`EXACT`: 348, `BASE_CODE`: 132, `UNMATCHED`: 40) |
| `capacity_priority` | **432** | Transactional | 8 periods (`2024-BASE-V3`, `2024-BASE`, `NO-PPT`, `ALERTS`, `Q1..Q4`) × 54 stations |
| `service_alert` | **260** | Transactional | Synthetic operational incidents shifted to 2024 (`is_synthetic = TRUE`) |
| `monthly_mode_ridership` | **214** | Data (real) | 11 official 2024 monthly mode-level EGO Excel files (Apr/May flagged `is_anomaly`) |
| `rail_station` | **54** | Reference (real) | Official EGO Metro (43) + Ankaray (11) |
| `district` | **25** | Reference (real) | Real OSM Ankara districts (`admin_level=6`) |
| `rail_line` | **5** | Reference (real) | `M1–M4`, `A1` + OSM route geometries |

**Row-count justification:** All **9** data/transactional/junction tables exceed **200 rows**. The **3** reference tables — `district` (**25**), `rail_line` (**5**), and `rail_station` (**54**) — are under 200 rows because they represent Ankara's exact real-world administrative and rail entities; **no fake rows are added**.

---

## 5. Key Verified Results (`sql/queries_v5_output.txt`)

- **Q1 / Q1b — SDG 11.2.1 Population Coverage (WorldPop 2020 100 m, bus 500 m ∪ rail 1,000 m):** **Ankara Province total: 85.32%** (5,295,517 / 6,206,673; bus-only **85.12%**, rail-only **14.94%**). Top urban districts: **Keçiören 96.96%** (rail **35.52%**, 6 st.), **Altındağ 96.84%** (rail **17.04%**, 5 st.), **Çankaya 95.63%** (rail **27.92%**, 24 st.), **Yenimahalle 94.47%** (rail **34.50%**, 12 st.). **Mamak** (WorldPop 913,836; OSM/TÜİK 682,279): **0 stations**, **1.56%** rail-buffer spillover (14,282), but **95.39%** bus coverage (871,687). *(District sanity check `Q1c`: province total +6.95% vs. OSM/TÜİK; largest district gaps are Akyurt +101.49%, Evren −89.73%, Etimesgut +65.40%, Yenimahalle −35.07%.)*
- **Q3 — Rail Lines & OSM Track Length:** `M1` 197,115 pax (28.59 km OSM mapped), `M2` 108,354 (34.08 km), **`A1` 98,386 (17.18 km, 366.9 proxy trips/day, 24.4 avg pax/trip)**, `M3` 69,683 (31.37 km), `M4` 38,213 (25.32 km). *(OSM lengths reflect double-track route relations.)*
- **Q4 / Q4b — A1 Rank Shift from Filling Missing Trips (NOT service recovery):**
  - EGO per-station trips vary **70–446/day** within single lines (`M1`: 160–416, `M2`: 100–368, `M3`: 128–446, `M4`: 70–269); `A1` lacks official per-station trips and uses `A1-D + A1-G` (**366.9/day**) as a timetable proxy. Therefore `pax_per_trip` is **not** assumed comparable across stations/lines — `Q4` reports rankings **with** (`2024-BASE`) and **without** (`2024-BASE-NO-PPT`) `pax_per_trip`.
  - Earlier v3→v4 rank shifts for `A1` (e.g. Kızılay A1: `21.10 → 31.74`, rank `17 → 3`; Dikimevi A1: `18.42 → 27.56`, rank `22 → 6`) resulted purely from **filling missing trip data**, not service recovery or a fairer line comparison.
  - **Synthetic alerts (`service_alert`):** Shifted from `2026` to `2024`, flagged `is_synthetic = TRUE`, excluded from `2024-BASE`, and reported separately in `2024-BASE-ALERTS`.
  - **Weight assumptions (`45/25/15`):** Weights are **assumptions**, not calibrated parameters. ±10 sensitivity on Top 10: Demand ±10 and PPT +10 → **10/10** overlap; PPT -10 and Gap -10 → **9/10**; **Gap +10 (`45/25/25`) → 7/10** (most sensitive: Çayyolu, İstanbul Yolu, Bilkent enter; Dikimevi, Akköprü, Koru leave).
- **Q8 — 2024 Mode Totals (9/12 clean official files; Apr/May excluded):** `Apr 2024` and `May 2024` are flagged `is_anomaly = TRUE` in `monthly_mode_ridership` and excluded from seasonality, scaling, scores, and `fig5_2024_seasonality.png`. **`2024-Q2` contains June 2024 only.** Rail share averages ~29.5–32.2% across the 9 clean months.
- **Q5 — Elevation Relief (500 m):** **Dutluk (M4)** 57.0 m, **Demetevler (M1)** 56.0 m, **Kuyubaşı (M4)** **50.0 m** (`has_elevator = f`).
- **Q6 — First/Last-Mile Gap (> 1,000 m):** **Mamak** 840/854 (**98.4%**, avg **6,600 m**); **Çankaya** 1,077/1,437 (74.9%); **Etimesgut** 609/720 (84.6%); outer districts 100%.
- **Q7 — Frequency-Aware Feeder Access (500 m):** **Ulus (M1)** 16,101 weekday trips (557 matched routes); **Kızılay (M1/A1)** 12,903; **Sıhhiye (M1)** 12,143; **Dışkapı (M4)** 11,889.
- **Q8b — OSM `wheelchair=*` Audit:** `unknown`: **38**, `yes`: **13**, `limited`: **2**, `no`: **1**.
- **Minor Add-on — K-Means (`k=4`, `seed=352`, weak Silhouette = `0.302`):** Treated strictly as an exploratory add-on due to weak cluster separation; not used for SDG 11.2.1 or capacity prioritization rankings.
  - *Cluster 1 — Mega Transfer Hub* (`n=1`): Kızılay M1 (55,353 pax, score 72.0).
  - *Cluster 2 — High-Freq Feeder Hub* (`n=4`): avg 16,689 pax, **13,259 weekday feeder trips**.
  - *Cluster 3 — Steep-Terrain Feeder* (`n=19`): avg **35.5 m** elevation relief.
  - *Cluster 4 — Standard / Suburban* (`n=30`): avg 7,937 pax, 1,252 weekday trips.

---

## 6. Known Limitations & Data Quality Notes
1. **Point-based elevation relief ≠ DEM slope:** `elev_relief_m` (`max − min` of EGO bus stops within 500 m) captures vertical range, not continuous walking-path gradient.
2. **`A1` timetable proxy:** `A1` `avg_daily_trips` (`366.9/day`) is derived from `A1-D` (197/164/137) + `A1-G` (197/162/135) published timetables (`EGO_TIMETABLE_PROXY`), not observed Oct/Sep 2024 actual runs.
3. **2024 monthly mode-level files (11/12 & anomalies):** `2024 EKİM AYI EGO TOPLU TAŞIMA YOLCU VERİLERİ.xlsx` was absent locally (11/12 loaded; Sep/Nov midpoint used only as Metro's scaling denominator). Raw source files for **April 2024** (`705,682` total pax) and **May 2024** (lower rail values vs. normal months) are preserved unmodified and flagged as publisher-file anomalies.
4. **Scaled monthly station series:** Only the 54 baseline rows are directly measured station counts (`EGO_OFFICIAL`); the other **475** rows scale station demand uniformly by mode-level seasonality (`EGO_SCALED_SEASONAL`, Apr/May 2024 excluded).
5. **No live GPS / travel speeds:** Accessibility relies on Euclidean/buffer distances and scheduled frequencies, not live vehicle speeds or delay telemetry.

---

## 7. Evolution: v2 → v3 → v4 → v5

| Metric / Feature | `v2_prototype_synthetic` | `v3_official_ego` | `v4_frequency_ml` | `v5_population` |
|---|---|---|---|---|
| Tables | 7 | 7 | 9 (+2 views) | **12 (+3 views)** |
| SDG 11.2.1 Metric | Area % | Area % | Area % | **WorldPop 2020 100 m pop % (bus 500 m ∪ rail 1,000 m)** |
| `bus_stop` / routes | 651 synthetic/urban | 6,957 real EGO | 6,957 real EGO (CSV `bus_lines`) | **6,957 real EGO + 3NF `bus_route` (520) & `stop_route` (31,062)** |
| `transit_schedule` | — | — | 665 real EGO timetables (`Q7`) | **665 real EGO timetables (`Q7`)** |
| `monthly_mode_ridership` | — | — | 214 rows (11/12 2024 EGO files) | **214 rows (Apr/May flagged `is_anomaly`, excluded)** |
| `ridership_record` | 1,944 synthetic | 702 (54 off. + 648 sim.) | 637 (54 off. + 583 seasonal) | **529 (54 off. + 475 clean seasonal; Q2 = Jun only)** |
| `service_alert` | synthetic | 260 (2026) | 260 (2026) | **260 shifted to 2024, `is_synthetic=TRUE`, trigger-guarded** |
| `capacity_priority` | — | — | 324 (6 periods) | **432 (8 periods: incl. `NO-PPT` & `ALERTS`) + ±10 sensitivity** |
| `A1` Ankaray `avg_daily_trips` | Synthetic | `NULL` (penalized in `Q4`) | 366.9/day (`EGO_TIMETABLE_PROXY`) | **366.9/day (`EGO_TIMETABLE_PROXY`)** |
| Rail line geometries | None | None | OSM route geometries (`M1–M4`, `A1`) | **OSM route geometries (`M1–M4`, `A1`)** |
| Mamak > 1,000 m gap (`Q6`) | 66.7% (avg 1,129 m) | 98.4% (avg 6,600 m) | 98.4% (avg 6,600 m) | **98.4% (avg 6,600 m); 95.39% bus / 1.56% rail pop. (`Q1`)** |
| AI/ML & Figures | — | — | K-Means (`k=4`, sil. 0.302) + 5×300 DPI | **Minor add-on: K-Means (`k=4`, weak sil. 0.302) + 5×300 DPI** |

---

## 8. AI-Use Statement & UN SDG 11.2.1
- **AI assistance in this project:** AI assisted with pipeline prototyping, UTF-8 mojibake/name cleaning, SQL/diagram drafting, test scripts, and implementing the minor exploratory **K-Means (k=4, sil. 0.302)** add-on. All numbers, spatial joins, WorldPop pixel totals, trigger tests, and sensitivity outputs were executed directly in PostgreSQL/PostGIS and Python on real downloaded data — no results were invented or hand-written.
- **Policy caveat:** Synthetic alerts (`is_synthetic = TRUE`), proxy trip counts (`EGO_TIMETABLE_PROXY`), scaled monthly series (`EGO_SCALED_SEASONAL`), and weak-silhouette clustering support exploratory analysis and software testing only; they **cannot replace verified official transit data** in public policy or capital investment decisions.
