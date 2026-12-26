# Ankara Rail Transit Station Analysis (v3 – Official EGO Data Integrated)
## Passenger Density, Multi-Modal Accessibility & Capacity Prioritization

**Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
**DBMS:** PostgreSQL 15.14 + PostGIS 3.5.3 (`ankara_rail_v3`) · **CRS:** EPSG:32636 (WGS 84 / UTM 36N)
**Standalone QGIS Package:** `data/ankara_rail_v3.gpkg` (2.09 MB — 5 spatial + 4 attribute layers)
**Reference Paper (Scopus Q1):** Brussel, M., Zuidgeest, M., Pfeffer, K., & van Maarseveen, M. (2019). *Access or Accessibility? A Critique of the Urban Transport SDG Indicator.* **ISPRS International Journal of Geo-Information**, 8(2), 67. https://doi.org/10.3390/ijgi8020067

---

## 1. Problem Definition & UN SDG 11.2.1 Linkage
Ankara's urban rail network (Metro M1, M2, M3, M4 and Ankaray A1 — 54 stations) carries **511,751 daily passengers** (Sep/Oct 2024 official EGO baseline), yet station-level demand, feeder-bus connectivity, topography, and capacity bottlenecks are typically analysed in separate spreadsheets. This creates two planning blind spots: (1) high-demand transfer hubs suffer peak-hour overcrowding without automated capacity prioritization, and (2) large peripheral districts (such as Mamak, population 682,279) remain underserved by high-capacity rail.

- **UN SDG Target 11.2 / Indicator 11.2.1** (*Proportion of population that has convenient access to public transport*): UN-Habitat defines convenient access as **500 m** for low-capacity transit (bus) and **1,000 m** for high-capacity transit (metro/rail).
- **The Supply-Only Gap:** Standard SDG 11.2.1 reporting checks only geometric distance to a stop ("supply"), ignoring crowding, train frequency, feeder-bus route density, and terrain difficulty.
- **How our system contributes:** Using PostGIS spatial buffers (`ST_Buffer`, `ST_Intersection`, `ST_DWithin`) and KNN nearest-neighbour queries (`<->`), the database continuously measures:
  1. **Q1 — District-level 1,000 m rail catchment coverage:** Pairs district polygons with station buffers and official EGO daily ridership. *Note on Mamak:* Mamak has **0** stations and **0** rail pax inside its boundary, yet shows **1.08 km² (0.31%)** coverage in `Q1` solely due to 1,000 m buffer spillover from adjacent Çankaya stations (**Dikimevi** and **Kurtuluş**).
  2. **Q2 — Multi-modal feeder integration:** Counts real EGO bus stops and bus-route occurrences (`route_count`) within **300 m / 500 m** of each rail station.
  3. **Q4 — Capacity prioritization (`compute_capacity_priorities()`):** Combines normalized official daily demand (`avg_daily_pax`), load intensity (`pax_per_trip`), 500 m feeder-bus gap penalty, and open operational `service_alert` counts.
  4. **Q6 — First/last-mile transit gaps:** Measures all **6,957** real EGO bus stops lying beyond **1,000 m** from the nearest rail station using KNN distances.

### Scopus Paper Alignment — Brussel et al. (2019)
Brussel et al. (2019, *ISPRS IJGI* 8(2), 67) critique UN SDG 11.2.1 for measuring only raw physical proximity ("supply") rather than **effective accessibility**—which depends on service quality, frequency, capacity/crowding, multi-modal connectivity, and physical effort. Our v3 schema and queries operationalise this critique directly:

| Brussel et al. (2019) Critique | v3 Implementation (Field / Query) |
|---|---|
| Physical proximity alone hides overcrowding | `ridership_record.avg_daily_pax` & generated `pax_per_trip` (`Q3`, `Q4`) |
| Ignores service frequency & load pressure | `rail_line.peak_headway_min`, `avg_daily_trips`, `compute_capacity_priorities()` (`Q4`) |
| Treats transit stops in isolation (no transfers) | 500 m real EGO bus stop count & `route_count` sum (`Q2`) |
| Ignores physical access effort & barriers | Real EGO stop `elevation_m` (`yukseklik`) relief within 500 m (`Q5`) + station elevator/tactile flags |

---

## 2. Legal & Ethical Aspects
- **KVKK (Law No. 6698) & GDPR:** Zero individual Ankarakart smart-card IDs or trip trajectories are stored. `ridership_record` holds only aggregated station-level monthly statistics (privacy by design).
- **OpenStreetMap ODbL 1.0:** Station coordinates and Ankara district boundaries (`admin_level=6`) are used under **ODbL 1.0** with attribution (`© OpenStreetMap contributors`).
- **Law No. 5378 (Law on Persons with Disabilities):** Requires barrier-free public transit. Station accessibility flags (`has_elevator`, `has_tactile_paving`) and `Q5` elevation-relief analysis (`yukseklik`) highlight steep feeder catchments that burden elderly and mobility-impaired commuters.
- **Synthetic-vs-Real Data Transparency:** Official EGO baseline ridership rows are explicitly tagged `data_source = 'EGO_OFFICIAL'` (54 rows, Sep/Oct 2024), while scaled 2026 monthly projections are tagged `'SIMULATED'` (648 rows). `service_alert` (260 rows) is synthetic and used to exercise the operational state machine.
- **Spatial Equity:** `Q1` and `Q6` quantify transit deserts in high-population districts (**Mamak**, 682,279 pop., 0 stations, 98.4% bus-stop gap) and outer districts (Gölbaşı, Pursaklar, Akyurt, Kahramankazan, Çubuk — all 100% > 1,000 m from rail).

---

## 3. Mini-World, Actors, Stakeholders & Requirements
**Mini-world:** Ankara's **25 districts** contain **5 official rail lines** (`M1`, `M2`, `M3`, `M4`, `A1`) serving **54 rail stations** and **6,957 real EGO bus stops**, carrying **511,751 daily rail passengers** (Sep/Oct 2024 official baseline). Each station stores official EGO baseline demand plus a 12-month scaled 2026 series (`ridership_record`), tracks operational incidents (`service_alert`), and receives period-based capacity rankings (`capacity_priority`: `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`).

| Actor | System Usage |
|---|---|
| **Commuter / Passenger** | Query nearest rail station & feeder bus routes, check elevator/tactile status & stop elevation, report crowding or outages. |
| **EGO Operations Officer** | Validate alerts, coordinate maintenance or extra train dispatches, close resolved incidents. |
| **Transit Planner** | Inspect official EGO `pax_per_trip`, review priority tiers, adjust peak headways & feeder coverage. |
| **GIS / Urban Analyst** | Ingest EGO Excel / `bus_stops.gpkg` / OSM layers, run SDG 11.2.1 coverage & gap queries, export GeoPackages. |
| **System Admin** | Manage database roles, backups, and KVKK compliance. |

**Key Stakeholders:** EGO General Directorate, Ankara Metropolitan Municipality, Ministry of Transport & Infrastructure, disability advocacy groups, daily commuters.

**Functional Requirements (FR):**
- **FR-01:** Spatial enrichment of stations and bus stops via `BEFORE INSERT/UPDATE` triggers (`district_id` via `ST_Intersects`).
- **FR-02:** Automated nearest-station KNN lookup (`<->`) and metric `ST_Distance` computation for all bus stops.
- **FR-03:** Automated `pax_per_trip` generated stored column from `avg_daily_pax / NULLIF(avg_daily_trips, 0)`.
- **FR-04:** Period-based capacity priority ranking function (`compute_capacity_priorities()`).
- **FR-05:** UN SDG 11.2.1 buffer coverage (1,000 m), multi-modal integration (500 m), elevation relief, and gap (> 1,000 m) queries.
- **FR-06:** Operational `service_alert` lifecycle state-machine tracking (`detected` → `validated` → `scheduled` → `in_action` → `resolved` → `closed`).

**Non-Functional Requirements (NFR):**
- Metric projected CRS **EPSG:32636** (WGS 84 / UTM 36N) with **GiST** spatial indexes for sub-second queries.
- **3NF** relational integrity enforced via PK/FK/UNIQUE/CHECK constraints.
- Zero personal smart-card identifiers stored (**KVKK Law No. 6698** compliance).

---

## 4. Real-Life Datasets Integrated (Upgrade from v2 → v3)

| Dataset | Source | Records | Target Table(s) |
|---|---|---:|---|
| **EGO Metro Station Data (Oct 2024)** | Official EGO Excel (`2024 EKİM AYI EGO METRO DURAK VERİLERİ.xlsx`) | 43 stations | `rail_station`, `ridership_record` (`EGO_OFFICIAL`) |
| **EGO Ankaray Station Data (Sep 2024)** | Official EGO Excel (`2024 EYLÜL AYI EGO ANKARAY DURAK VERİLERİ.xlsx`) | 11 stations | `rail_station`, `ridership_record` (`EGO_OFFICIAL`) |
| **EGO Bus Stops** | Real EGO dataset (`data/bus_stops.gpkg`, UTF-8 cleaned) | **6,957 stops** | `bus_stop` |
| **Ankara Rail Station Coordinates** | OpenStreetMap (ODbL 1.0) | 54 stations (100% matched) | `rail_station.geom` |
| **Ankara District Boundaries** | OpenStreetMap `admin_level=6` (ODbL 1.0) | 25 districts + populations | `district` |

> **Data cleaning performed:** (1) Fixed UTF-8-as-Latin-1 encoding mojibake in `bus_stops.gpkg` (`Ã‡ankaya` → `Çankaya`, etc.); (2) parsed comma-separated bus line lists into `route_count`; (3) matched 100% of EGO Excel station names (e.g. `GAZİNO` → `Şehitler`, `BATI MERKEZİ` → `Batı Merkez`) to official OSM coordinates and corrected line codes (`M1–M4`, `A1`).

---

## 5. Database Realisation & Row-Count Justification (`ankara_rail_v3` — 7 Tables)

| Table | Rows | Type | Source |
|---|---:|---|---|
| `bus_stop` | **6,957** | Data (real) | Real EGO `bus_stops.gpkg` + KNN distance trigger |
| `ridership_record` | **702** | Transactional | 54 official EGO rows + 648 scaled 2026 monthly rows |
| `capacity_priority` | **270** | Transactional | 5 periods (`2024-BASE`, `2026-Q1..Q4`) × 54 stations |
| `service_alert` | **260** | Transactional | Synthetic operational incidents for State Machine |
| `rail_station` | **54** | Reference (real) | Official EGO Metro (43) + Ankaray (11) |
| `district` | **25** | Reference (real) | Real OSM Ankara districts (`admin_level=6`) |
| `rail_line` | **5** | Reference (real) | `M1`, `M2`, `M3`, `M4`, `A1` |

**Row-count justification:** All **4** data/transactional tables exceed **200 rows** (`bus_stop`: 6,957; `ridership_record`: 702; `capacity_priority`: 270; `service_alert`: 260), while the **3** reference tables preserve Ankara's exact real-world counts (`district`: 25; `rail_station`: 54; `rail_line`: 5).

---

## 6. Verified Spatial Query Results (`sql/queries.sql`)

### Q1 — SDG 11.2.1 Proxy: District Rail Catchment (1,000 m) & Official EGO Daily Pax
- **Çankaya:** 24 stations, **288,133** daily pax, 7.04% area coverage (31.76 km²)
- **Yenimahalle:** 12 stations, **124,110** daily pax, **13.66%** area coverage (31.78 km²)
- **Keçiören:** 6 stations, **29,132** daily pax, 8.06% coverage (12.10 km²)
- **Etimesgut:** 3 stations, **28,782** daily pax, 4.29% coverage (12.32 km²)
- **Altındağ:** 5 stations, **23,764** daily pax, 5.48% coverage (8.71 km²)
- **Sincan:** 4 stations, **17,830** daily pax, 0.98% coverage (8.53 km²)
- **Mamak (682,279 pop.):** **0 stations**, **0 pax**, 1.08 km² (0.31%) edge overlap *(buffer spillover from adjacent Dikimevi/Kurtuluş)* → sharpest equity deficit.

### Q2 — Multi-Modal Integration (REAL 6,957 EGO Bus Stops & Routes within 500 m)
- **Ulus (M1):** 47 stops, **586** bus-route occurrences within 500 m
- **15 Temmuz Kızılay Millî İrade (M1/A1):** **66 stops**, **462** bus-route occurrences
- **Sıhhiye (M1):** **55 stops**, **460** bus-route occurrences
- **Dışkapı (M4):** 21 stops, 370 bus-route occurrences
- **Dikimevi (A1):** 14 stops, 229 bus-route occurrences

### Q3 — Official EGO Rail Line Ridership & Efficiency (Sep/Oct 2024)

| Line | Stations | Total Daily Pax | Avg Pax / Station | Avg Daily Trips | Avg Pax / Trip |
|---|---:|---:|---:|---:|---:|
| **M1** (Kızılay – Batıkent) | 12 | **197,115** | 16,426 | 297.8 | **51.5** |
| **M2** (Kızılay – Koru) | 11 | **108,354** | 9,850 | 198.5 | **50.1** |
| **A1** (Ankaray) | 11 | **98,386** | 8,944 | — | — |
| **M3** (Batıkent – Törekent) | 11 | **69,683** | 6,335 | 206.7 | 30.8 |
| **M4** (Keçiören) | 9 | **38,213** | 4,246 | 163.9 | 26.7 |
| **Total** | **54** | **511,751** | — | — | — |

### Q4 — Station Capacity Prioritization (`2024-BASE`, Official EGO Demand)
- **CRITICAL:** **15 Temmuz Kızılay Millî İrade (M1)** — 55,353 pax/day, **150.42 pax/trip**, score **72.00**
- **HIGH:** **Sıhhiye (M1)** (35.26), **Söğütözü (M2)** (31.16, 65.13 pax/trip), **Millî Kütüphane (M2)** (30.77)
- **MEDIUM:** Akköprü (27.17), **Beytepe (M2)** (27.02, 62.49 pax/trip), Koru (26.63), **ODTÜ (M2)** (26.20, 73.52 pax/trip)

### Q5 — Elevation-Aware Feeder Access (Real EGO `yukseklik` within 500 m)
Topography analysis using real EGO bus-stop elevation data:
- **Dutluk (M4, Keçiören):** **57.0 m** elevation relief within 500 m (949–1,006 m)
- **Demetevler (M1, Yenimahalle):** **56.0 m** relief (867–923 m)
- **Kuyubaşı (M4, Keçiören):** **50.0 m** relief (899–949 m; `has_elevator = f`) — steep feeder access burden for elderly and disabled commuters.

### Q6 — City-Wide First/Last-Mile Gap (All 6,957 REAL EGO Bus Stops)
- **Mamak:** 854 real stops → **840 (98.4%)** > 1,000 m from rail (avg **6,600 m**)
- **Çankaya:** 1,437 real stops → 1,077 (74.9%) > 1,000 m (avg 3,323 m)
- **Etimesgut:** 720 real stops → 609 (84.6%) > 1,000 m (avg 4,070 m)
- **Yenimahalle:** 933 real stops → 564 (60.5%) > 1,000 m (avg 2,002 m)
- **Outer districts (100% gap):** Gölbaşı (480 stops, avg 15.2 km), Pursaklar (269, avg 8.8 km), Akyurt (161), Kahramankazan (101), Çubuk (88).

---

## 7. Known Limitation — Ankaray (`A1`) Missing Trip Counts
The official September 2024 EGO Ankaray spreadsheet does not provide `avg_daily_trips`. Consequently, `pax_per_trip` is **`NULL`** for all 11 `A1` stations (and evaluates to `0` inside `compute_capacity_priorities()` via `COALESCE(avg(rr.pax_per_trip), 0)`). This omits up to **25 points** of the Load Intensity component, artificially lowering high-demand `A1` stations—such as **15 Temmuz Kızılay Millî İrade (A1)** (23,495 pax/day) and **Dikimevi (A1)** (20,192 pax/day)—in the `Q4` rankings.

---

## 8. Evolution: v2 (Synthetic Prototype) → v3 (Official EGO Data)

| Metric / Feature | v2 (`v2_prototype_synthetic`) | v3 (`v3_official_ego`) |
|---|---|---|
| `bus_stop` | 651 synthetic/urban stops | **6,957 real EGO bus stops** |
| `ridership_record` | 1,944 synthetic rows (54 × 12 mo × 3 bands) | **702 rows** (54 `EGO_OFFICIAL` + 648 `SIMULATED` 2026) |
| Mamak > 1,000 m gap (`Q6`) | 66.7% (avg **1,129 m**) | **98.4%** (avg **6,600 m**) |
| `Q5` accessibility focus | Elevator / tactile paving flags | Real EGO `yukseklik` elevation relief (`m`) within 500 m |

---

## 9. AI for UN SDG 11.2.1
- **Actual role in this project:** AI assisted with early schema prototyping, UTF-8 mojibake/station-name cleaning scripts, and drafting SQL queries and Mermaid diagrams.
- **Future applications:** Imputing missing `A1` Ankaray `avg_daily_trips` from historical patterns, automated real-time overcrowding alert classification, and feeder-bus route optimization targeting high-gap districts like Mamak.
- **Policy caveat:** Synthetic and AI-imputed data are useful for prototyping and stress-testing pipelines, but **cannot replace verified official transit data** when making public policy or infrastructure investment decisions.
