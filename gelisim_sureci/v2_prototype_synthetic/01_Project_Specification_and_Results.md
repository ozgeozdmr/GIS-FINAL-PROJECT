# Ankara Rail Transit Station Analysis
## Passenger Density, Multi-Modal Accessibility & Capacity Prioritization

**Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
**DBMS:** PostgreSQL 15 + PostGIS 3.5 · **CRS:** EPSG:32636 (WGS 84 / UTM 36N)
**Reference Paper (Scopus):** Brussel, M., Zuidgeest, M., Pfeffer, K., & van Maarseveen, M. (2019). *Access or Accessibility? A Critique of the Urban Transport SDG Indicator.* **ISPRS International Journal of Geo-Information**, 8(2), 67. https://doi.org/10.3390/ijgi8020067

---

## 1. Problem Definition & UN SDG 11.2.1 Linkage
Ankara's urban rail network (Metro M1, M2, M3, M4 and Ankaray A1 — 54 stations) carries hundreds of thousands of daily commuters, yet station-level demand, feeder-bus connectivity, and capacity bottlenecks are typically analysed in separate spreadsheets. This creates two planning blind spots: (1) high-demand transfer hubs suffer peak-hour overcrowding without automated capacity prioritization, and (2) large peripheral districts (such as Mamak, population 682,279) remain underserved by high-capacity rail.

- **UN SDG Target 11.2 / Indicator 11.2.1** (*Proportion of population that has convenient access to public transport*): UN-Habitat defines convenient access as **500 m** for low-capacity transit (bus) and **1,000 m** for high-capacity transit (metro/rail).
- **How our system contributes:** Using PostGIS spatial buffers (`ST_Buffer`, `ST_Intersection`, `ST_DWithin`) and KNN nearest-neighbour queries (`<->`), the database continuously measures:
  1. District-level 1,000 m rail catchment coverage (Q1),
  2. Multi-modal feeder integration — bus stops within 300 m / 500 m of each rail station (Q2),
  3. First/last-mile transit gaps — bus stops > 1,000 m from the nearest rail station (Q6),
  4. Quarterly station capacity priority scores (`compute_capacity_priorities()`) combining peak load factor, relative passenger density, feeder connectivity, and open service alerts (Q4).
- **Use of Scopus Paper (Brussel et al., 2019):** Brussel et al. critique SDG 11.2.1 for measuring only raw physical proximity ("supply") while ignoring service frequency, crowding/capacity, and multi-modal transfer quality ("effective accessibility"). Our design directly addresses this critique by combining spatial buffers (500 m / 1,000 m) with `ridership_record.load_factor`, `rail_line.peak_headway_min`, `bus_stop` feeder counts, and station accessibility attributes (`has_elevator`, `has_tactile_paving`).

---

## 2. Legal & Ethical Aspects
- **KVKK (Law No. 6698) & GDPR:** Individual Ankarakart smart-card IDs and trip trajectories are **never** stored; `ridership_record` stores only aggregated monthly/time-band counts per station (privacy by design).
- **Data Licences:** OpenStreetMap station and district boundaries are used under **ODbL 1.0** with attribution (`© OpenStreetMap contributors`).
- **Accessibility & Spatial Equity:** Law No. 5378 (Law on Persons with Disabilities) requires barrier-free public transit; Q5 explicitly flags stations lacking elevators or tactile paving ranked by passenger volume.

---

## 3. Mini-World, Actors, Stakeholders & Requirements
**Mini-world:** Ankara's 25 districts contain 5 rail lines (M1–M4, A1) serving 54 rail stations and 651 feeder/urban bus stops. Each station records monthly passenger boardings, alightings, and train trips across 3 time bands (`AM_PEAK`, `PM_PEAK`, `OFF_PEAK`), experiences operational `service_alert` events, and receives a quarterly `capacity_priority` ranking (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`).

| Actor | System Usage |
|---|---|
| **Commuter / Passenger** | Query nearest rail station & feeder bus stops, check elevator/tactile status, report crowding/outages. |
| **Station Operations Officer** | Validate alerts, coordinate maintenance/extra trains, close resolved incidents. |
| **EGO Transit Planner** | Inspect peak load factors, review quarterly priority tiers, schedule peak headway adjustments. |
| **GIS / Urban Analyst** | Maintain OSM/district spatial layers, run SDG 11.2.1 coverage & multi-modal gap queries. |
| **System Admin** | Manage roles, backups, and KVKK compliance. |

**Key Stakeholders:** EGO General Directorate, Ankara Metropolitan Municipality, Ministry of Transport & Infrastructure, disability advocacy groups, daily commuters.

**Core Requirements:**
- *Functional:* Spatial enrichment of stations & bus stops via triggers (FR-01); nearest-station KNN distance computation (FR-02); automated `load_factor` calculation (FR-03); quarterly capacity priority ranking function (FR-04); SDG 11.2.1 buffer/gap queries (FR-05); alert lifecycle tracking (FR-06).
- *Non-Functional:* Metric CRS EPSG:32636 with GiST spatial indexes (< 1 s query response); 3NF referential integrity via PK/FK/CHECK; zero personal smart-card identifiers stored (KVKK).

---

## 4. Database Realisation (7 Tables — `ankara_rail_transit`)

| Table | Rows | Type | Source |
|---|---:|---|---|
| `ridership_record` | 1,944 | Transactional | 54 stations × 12 months × 3 time bands |
| `bus_stop` | 651 | Data (spatial) | Urban Ankara feeder & outer corridor stops |
| `service_alert` | 260 | Transactional | Crowding, elevator outage, headway delay, feeder gap events |
| `capacity_priority` | 216 | Transactional | Auto-computed via `compute_capacity_priorities()` (4 quarters × 54 stations) |
| `rail_station` | 54 | Reference (real) | Real OpenStreetMap Ankara Metro & Ankaray stations |
| `district` | 25 | Reference (real) | Real OpenStreetMap Ankara districts (`admin_level=6`) |
| `rail_line` | 5 | Reference (real) | Official Ankara rail lines (`M1`, `M2`, `M3`, `M4`, `A1`) |

*(All 4 data/transactional tables exceed 200 rows; the 3 real-world spatial reference tables preserve their exact real-world counts in Ankara.)*

---

## 5. Summary of Spatial Queries & Key Insights (`sql/queries.sql`)
1. **Q1 — SDG 11.2.1 Rail Catchment (1,000 m Buffer):** Yenimahalle achieves the highest district area coverage (13.66%, 12 stations), followed by Keçiören (8.06%, 6 stations) and Çankaya (7.04%, 24 stations). **Mamak** (population 682,279) has **0 rail stations** (0.31% edge overlap), confirming a major spatial equity gap.
2. **Q2 — Multi-Modal Accessibility (300 m / 500 m Bus Stops):** Central transfer hubs (**Maltepe** 24, **Gar** 23, **Sıhhiye** 23, **Kızılay** 18 bus stops within 500 m) show strong feeder integration, whereas peripheral stations have ≤ 4 feeder stops.
3. **Q3 — Peak Load Factor by Line:** Aggregates 1,944 ridership records by line to identify lines requiring shorter peak headways (`A1`, `M1`, `M2`).
4. **Q4 — Q4-2026 Station Capacity Prioritization:** Automatically ranks all 54 stations (`CRITICAL` hubs include Kızılay, Kurtuluş, Maltepe, Gar with scores 73–85) for EGO capacity investment.
5. **Q5 — Accessibility Equity:** Flags 7 stations lacking elevator or tactile paving ranked by daily ridership (highest priority: **Maltepe**, 3,056 pax/day, `CRITICAL`).
6. **Q6 — First/Last-Mile Transit Gaps (> 1,000 m):** Mamak (66.7% of stops > 1 km from rail, avg 1,129 m) and Etimesgut (27.3%) show the largest first/last-mile gaps.
