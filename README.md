# Ankara Rail Transit GIS (`ankara-rail-transit-gis`)

Spatial Decision Support System (SDSS) and open-source GIS analysis pipeline for Ankara's urban rail network (Metro **M1–M4** & Ankaray **A1**, 54 stations) and multi-modal bus feeder system.

- **Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
- **Release:** **`v1.0-final`** (feature freeze)
- **Stack:** PostgreSQL 15 + PostGIS 3.5 (`EPSG:32636`) · QGIS 3.x GeoPackage · Python (`geopandas`, `rasterio`, `psycopg2`, `scikit-learn`, `matplotlib`, `folium`)
- **Reference Paper:** Brussel, M., Zuidgeest, M., Pfeffer, K., & van Maarseveen, M. (2019). *Access or Accessibility? A Critique of the Urban Transport SDG Indicator.* **ISPRS International Journal of Geo-Information**, 8(2), 67. https://doi.org/10.3390/ijgi8020067

---

## Final Release (`v1.0-final`)

This project evolved from a synthetic prototype (`v2`) into a **Spatial Decision Support System (SDSS) / Open-Source Analysis Pipeline** spanning **`v2 → v3 → v4 → v5_population → v6_ring_analysis`**.

- **Core question:** *Which Ankara neighbourhoods have convenient public-transport access under UN SDG Indicator 11.2.1 when measured by real population rather than area, where are the high-capacity rail bottlenecks and feeder-frequency gaps, and which corridors should be prioritised for peak-hour ring/feeder bus routes?*
- **Resulting product (`final_urun/`):**
  1. **Normalized Spatial Database & GIS Package (`final_urun/v5_population/`):** 12-table 3NF PostGIS database (`ankara_rail_v5`), QGIS GeoPackage (`ankara_rail_v5.gpkg`), WorldPop 2020 population-based SDG 11.2.1 coverage, EGO timetables, seasonality (anomalies excluded), sensitivity checks, and exploratory K-Means typology.
  2. **Ring / Feeder Route Optimization & Interactive Maps (`final_urun/v6_ring_analysis/`):** Enriched 9,325-stop bus dataset (`6,957` EGO + `2,368` OSM Overpass), real 07:00–09:00 / 17:00–19:00 peak headways for 665 EGO routes, ranked Top 20 ring-bus corridor candidates, interactive Folium map, and standalone transfer & buffer-ring comparison app.
  3. **Consolidated Final Report:** [`final_urun/report/FINAL_REPORT.md`](final_urun/report/FINAL_REPORT.md).

---

## Single Entry Point — Quick Navigation

| Output | Description | Direct Link |
|---|---|---|
| **Unified Presentation Page** | Single browser entry point linking all final outputs | [`index.html`](index.html) |
| **Final Report (10-Page PDF)** | Submission-ready GMT 352 report (Cover + 9 pages, ER & 3 UML diagrams) | [`final_urun/report/GMT352_Ankara_Rayli_Sistemler_Final_Raporu.pdf`](final_urun/report/GMT352_Ankara_Rayli_Sistemler_Final_Raporu.pdf) · [Markdown](final_urun/report/FINAL_REPORT.md) |
| **Population & Accessibility Package (`v5`)** | PostGIS SQL schema, queries, GeoPackage, diagrams, figures & scripts | [`final_urun/v5_population/`](final_urun/v5_population/) · [Run Guide](final_urun/v5_population/README_RUN.md) |
| **Ring Optimization Map (`v6.1 OSM`)** | Interactive map of 9,325 stops & Top 20 ring candidates | [`final_urun/v6_ring_analysis/ring_analysis_map_v6_osm.html`](final_urun/v6_ring_analysis/ring_analysis_map_v6_osm.html) |
| **Transfer & Ring Planner App (`v6.1 Demo`)** | Standalone client-side transfer & buffer-ring comparison interface | [`final_urun/v6_ring_analysis/app/index.html`](final_urun/v6_ring_analysis/app/index.html) |
| **Ring Analysis Folder (`v6`)** | Top 20 CSV, merged GeoPackage, peak headways & Python scripts | [`final_urun/v6_ring_analysis/`](final_urun/v6_ring_analysis/) |
| **Development Archive (`v2`–`v4`)** | Historical evolution snapshots | [`gelisim_sureci/`](gelisim_sureci/) |

---

## Evolution: `v2` → `v3` → `v4` → `v5` → `v6`

| Feature | `v2` | `v3` | `v4` | `v5_population` | `v6_ring_analysis` |
|---|---|---|---|---|---|
| Focus | Synthetic prototype | Official EGO baseline | Timetables & K-Means | Population SDG 11.2.1 & 3NF | Ring/feeder optimization |
| Database / Data | 7 tables | 7 tables | 9 tables (+2 views) | **12 tables (+3 views)** | Builds on `v5` GeoPackage |
| Bus Stops | 651 synthetic | 6,957 EGO | 6,957 EGO (CSV lines) | **6,957 EGO (3NF `bus_route` / `stop_route`)** | **9,325 (EGO + 2,368 OSM)** |
| SDG 11.2.1 Metric | Area % | Area % | Area % | **WorldPop 2020 100 m pop % (85.32% province)** | Uses `v5` WorldPop grid |
| `ridership_record` | 1,944 syn. | 702 | 637 (incl. Apr/May) | **529 (Apr/May excluded; Q2 = Jun)** | Uses `v5` baseline |
| `service_alert` | syn. | 260 (2026) | 260 (2026) | **260 (2024, `is_synthetic=TRUE`, trigger)** | — |
| Key Analytical Add-on | — | EGO baseline | K-Means (`k=4`, sil. `0.302`) | **±10 weight sensitivity (Gap +10 → 7/10)** | **Top 20 ring candidates + interactive apps** |

---

## Repository Structure

```text
ankara-rail-transit-gis/
├── README.md                                         # Release overview & entry point
├── index.html                                        # Unified final presentation page (GitHub Pages root)
├── final_urun/                                       # Final Product (v1.0-final)
│   ├── report/
│   │   └── FINAL_REPORT.md                           # Consolidated final report (v2–v6)
│   ├── v5_population/                                # Active spatial DB & SDG 11.2.1 release
│   │   ├── 01_Project_Specification_and_Results.md
│   │   ├── README_RUN.md
│   │   ├── data/                                     # ankara_rail_v5.gpkg, WorldPop TIF, CSVs, raw_ego/
│   │   ├── diagrams/                                 # ER, Use-Case, Sequence, State-Machine (.mmd/.puml/.svg/.png)
│   │   ├── figures/                                  # 5× 300-DPI PNG figures
│   │   ├── scripts/                                  # 00..06 ETL, sensitivity, GPKG export, K-Means, figures
│   │   └── sql/                                      # schema_v5.sql, queries_v5.sql, test_alert_trigger.sql, output
│   └── v6_ring_analysis/                             # Ring/feeder optimization & interactive maps
│       ├── ring_analysis_map_v6_osm.html             # Interactive Esri/Folium map
│       ├── ring_candidates_top20_v6_osm.csv          # Ranked Top 20 ring corridor candidates
│       ├── ring_candidates_summary_v6_osm.png        # Summary chart
│       ├── merged_bus_stops_v6.gpkg                  # 9,325 merged EGO + OSM bus stops
│       ├── ego_peak_headways.csv                     # 665 routes real peak-hour headways
│       ├── audit_v6.py                               # Data & demo verification script
│       └── app/
│           └── index.html                            # Standalone transfer & buffer-ring planner (Demo)
└── gelisim_sureci/                                   # Development Process Archive (v2 → v4)
    ├── v2_prototype_synthetic/                       # Initial synthetic prototype
    ├── v3_official_ego/                              # Official EGO baseline
    └── v4_frequency_ml/                              # Timetables & K-Means expansion
```

---

## Data Sources & Licences
- **WorldPop 2020 Constrained 100 m UN-adjusted** (`tur_ppp_2020_UNadj_constrained.tif`, clipped to Ankara): **CC BY 4.0** (https://www.worldpop.org/).
- **OpenStreetMap / Overpass API:** Districts (`admin_level=6`), rail lines, stations, `wheelchair=*` tags & 2,368 additional bus stops (**ODbL 1.0**, `© OpenStreetMap contributors`).
- **EGO General Directorate / Şeffaf Ankara:** Sep/Oct 2024 station Excel files, 2024 monthly mode files (11/12 present; Apr/May flagged `is_anomaly=TRUE`), `bus_stops.gpkg`, and `ego.gov.tr` timetables (no explicit open-data licence specified by publisher).
- **Transit TR snapshot:** MIT (`egomac`) / Apache-2.0.
