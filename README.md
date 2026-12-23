
# Ankara Rail Transit GIS (`ankara-rail-transit-gis`)

Spatial database, GIS analysis, population-based UN SDG Indicator 11.2.1 coverage, EGO timetable integration, 2024 seasonality (anomalies excluded), and an exploratory K-Means add-on for Ankara's urban rail network (Metro **M1–M4** & Ankaray **A1**, 54 stations).

- **Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
- **Active version:** [`v5_population/`](v5_population/) (DB: `ankara_rail_v5`) — see [`v5_population/README_RUN.md`](v5_population/README_RUN.md)
- **Web summary page:** [- **Live Web Summary Page (GitHub Pages):** [Ankara Rail Transit GIS Web](https://ozgeozdmr.github.io/GIS-FINAL-PROJECT/ankara-rail-transit-gis/web/)`](web/index.html) (auto-redirected from root [`index.html`](index.html))
- **Stack:** PostgreSQL 15 + PostGIS 3.5 (`EPSG:32636`) · QGIS 3.x GeoPackage · Python (`geopandas`, `rasterio`, `psycopg2`, `scikit-learn`, `matplotlib`)
- **Reference Paper:** Brussel, M., Zuidgeest, M., Pfeffer, K., & van Maarseveen, M. (2019). *Access or Accessibility? A Critique of the Urban Transport SDG Indicator.* **ISPRS International Journal of Geo-Information**, 8(2), 67. https://doi.org/10.3390/ijgi8020067

---

## Evolution: `v2` → `v3` → `v4` → `v5`

| Feature | `v2` | `v3` | `v4` | `v5_population` |
|---|---:|---:|---:|---:|
| Database Tables | 7 | 7 | 9 (+2 views) | **12 (+3 views)** |
| SDG 11.2.1 Metric | Area % | Area % | Area % | **WorldPop 2020 100 m pop % (bus 500 m ∪ rail 1,000 m)** |
| `bus_lines` storage | CSV | CSV | CSV | **3NF `bus_route` (520) + `stop_route` (31,062)** |
| `ridership_record` | 1,944 syn. | 702 | 637 (incl. Apr/May) | **529 (Apr/May `is_anomaly` excluded; Q2 = Jun only)** |
| `service_alert` | syn. | 260 (2026) | 260 (2026) | **260 shifted to 2024, `is_synthetic=TRUE`, trigger-guarded** |
| Weight sensitivity | — | — | — | **±10 tested on Top 10 (Gap +10 → 7/10 overlap)** |
| K-Means add-on | — | — | `k=4`, sil. 0.302 | **Minor add-on (`k=4`, weak sil. `0.302`)** |

---

## Repository Structure

```text
ankara-rail-transit-gis/
├── README.md
├── index.html                      # Redirects to web/index.html
├── web/
│   └── index.html                  # Project presentation page
├── v2_prototype_synthetic/         # Initial synthetic prototype
├── v3_official_ego/                # Official EGO data v3
├── v4_frequency_ml/                # Previous v4 snapshot (untouched)
└── v5_population/                  # Current v5 submission (WorldPop, 3NF, Phase 1-4 fixes)
    ├── 01_Project_Specification_and_Results.md
    ├── README_RUN.md
    ├── data/                       # ankara_rail_v5.gpkg, worldpop_ankara_2020_100m.tif, CSVs, raw_ego/
    ├── diagrams/                   # Mermaid (.mmd), PlantUML (.puml), SVG & PNG exports
    ├── figures/                    # 5× 300-DPI PNG figures
    ├── scripts/                    # 00..06 ETL, sensitivity, GPKG export, K-Means, figures
    └── sql/                        # schema_v5.sql, queries_v5.sql, test_alert_trigger.sql, output
```

> **Note:** Check `.gitignore` and `report/` locally if committing to GitHub (`report/` is reserved for the final report and is not included here; this local folder is not a git repository).

---

## Data Sources & Licences
- **WorldPop 2020 Constrained 100 m UN-adjusted** (`tur_ppp_2020_UNadj_constrained.tif`, clipped to Ankara): **CC BY 4.0** (https://www.worldpop.org/).
- **OpenStreetMap / Overpass API:** Districts (`admin_level=6`), rail lines, stations & `wheelchair=*` tags (**ODbL 1.0**, `© OpenStreetMap contributors`).
- **EGO General Directorate / Şeffaf Ankara:** Sep/Oct 2024 station Excel files, 2024 monthly mode files (11/12 present; Apr/May flagged `is_anomaly=TRUE`), `bus_stops.gpkg`, and `ego.gov.tr` timetables (no explicit open-data licence specified by publisher).
- **Transit TR snapshot:** MIT (`egomac`) / Apache-2.0.
