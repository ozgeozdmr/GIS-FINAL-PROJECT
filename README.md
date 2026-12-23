# Ankara Rail Transit GIS (`ankara-rail-transit-gis`)

Spatial database, GIS analysis, real EGO timetable frequency modeling, 2024 seasonality, and K-Means station clustering for Ankara's urban rail network (Metro **M1–M4** & Ankaray **A1**, 54 stations) evaluating **UN SDG Indicator 11.2.1**.

- **Interactive Summary Page (GitHub Pages):** [`[web/index.html](https://ozgeozdmr.github.io/GIS-F-NAL-PROJECT/ankara-rail-transit-gis/web/index.html](https://ozgeozdmr.github.io/GIS-F-NAL-PROJECT/ankara-rail-transit-gis/web/index.html)`](web/index.html) (auto-redirected from root [`index.html`](index.html))
- **Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
- **Stack:** PostgreSQL 15 + PostGIS 3.5 (`EPSG:32636`) · QGIS 3.x GeoPackage · Python (`geopandas`, `psycopg2`, `scikit-learn`, `matplotlib`)
- **Reference Paper:** Brussel, M., Zuidgeest, M., Pfeffer, K., & van Maarseveen, M. (2019). *Access or Accessibility? A Critique of the Urban Transport SDG Indicator.* **ISPRS International Journal of Geo-Information**, 8(2), 67. https://doi.org/10.3390/ijgi8020067

---

## Evolution: `v2` → `v3` → `v4`

| Feature | `v2_prototype_synthetic` | `v3_official_ego` | `v4_frequency_ml` |
|---|---:|---:|---:|
| Database Tables | 7 | 7 | **9 (+2 views)** |
| `bus_stop` | 651 stops | 6,957 real EGO | **6,957 real EGO (UTF-8 repaired)** |
| `transit_schedule` | — | — | **665 real EGO timetables** |
| `monthly_mode_ridership` | — | — | **214 rows (11/12 2024 files)** |
| `ridership_record` | 1,944 synthetic | 702 (54 off. + 648 sim.) | **637 (54 off. + 583 seasonal)** |
| `A1` Ankaray trips/day | Synthetic | `NULL` | **366.9/day (`EGO_TIMETABLE_PROXY`)** |
| OSM Rail Line Geometries | — | — | **Included (`M1–M4`, `A1`)** |
| AI/ML Clustering & Figures | — | — | **K-Means (`k=4`, sil. 0.302) + 5×300 DPI** |

---

## Repository Structure

```text
ankara-rail-transit-gis/
├── README.md
├── .gitignore
├── index.html                      # GitHub Pages entry → web/index.html
├── web/
│   └── index.html                  # Cozy Turkish interactive presentation page
├── report/
│   └── .gitkeep                    # Reserved for final max-10-page PDF
├── v2_prototype_synthetic/         # Initial synthetic prototype (651 bus stops)
├── v3_official_ego/                # Official EGO data v3 (untouched .gpkg/.sql/outputs)
└── v4_frequency_ml/                # Upgraded submission (schedules, seasonality, ML)
    ├── 01_Project_Specification_and_Results.md
    ├── 02_Diagrams.md
    ├── README_RUN.md
    ├── data/                       # ankara_rail_v4.gpkg, CSVs, OSM GeoJSON, raw_ego/
    ├── diagrams/                   # Synced Mermaid diagrams (.mmd)
    ├── figures/                    # 5 publication-ready 300 DPI PNGs
    ├── scripts/                    # 00..05 ETL, ML clustering, figure generator
    └── sql/                        # schema_v4.sql, queries_v4.sql, queries_v4_output.txt
```

---

## Quick Start

### Option A — QGIS (No Server Setup)
Drag and drop **`v4_frequency_ml/data/ankara_rail_v4.gpkg`** into QGIS 3.x (7 spatial layers including OSM rail lines & K-Means `station_clusters`, plus 5 attribute tables).

### Option B — PostgreSQL / PostGIS (`v4`)
```powershell
cd v4_frequency_ml
psql -U postgres -c "CREATE DATABASE ankara_rail_v4;"
psql -U postgres -d ankara_rail_v4 -f sql/schema_v4.sql
python scripts/02_load_and_generate_v4.py
psql -U postgres -d ankara_rail_v4 -f sql/queries_v4.sql > sql/queries_v4_output.txt
python scripts/03_export_gpkg_v4.py
python scripts/04_station_clustering_ml.py
python scripts/05_generate_figures.py
```

---

## Data Sources & Acknowledgements
- **OpenStreetMap / Overpass Turbo (Overpass API):** Ankara district boundaries (`admin_level=6`), rail station coordinates & `wheelchair=*` tags, and rail line geometries (`© OpenStreetMap contributors`, **ODbL 1.0**).
- **Şeffaf Ankara & Official EGO General Directorate:** Sep/Oct 2024 rail station spreadsheets, 2024 monthly mode-level passenger files (11/12 present locally; Apr/May publisher anomalies documented transparently), `bus_stops.gpkg` (6,957 stops), and `ego.gov.tr` published timetables (no explicit open-data license specified by publisher).
- **Transit TR (GitHub):** Community open-data snapshot providing the deduplicated EGO timetables (`egomac` MIT / Transit TR Apache-2.0; raw `transit-tr-main/` excluded to keep repo lightweight for GitHub).
- **Scopus Reference:** Brussel et al. (2019), *ISPRS International Journal of Geo-Information*, 8(2), 67.

