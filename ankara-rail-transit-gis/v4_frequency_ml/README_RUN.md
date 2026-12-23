# Ankara Rail Transit Station Analysis (v4 – Frequency, Seasonality & ML) — Run Guide

## Option A — Direct QGIS Access (Zero Server Setup)
Drag and drop **`data/ankara_rail_v4.gpkg`** directly into QGIS 3.x:
- **7 Spatial layers (EPSG:32636):**
  - `district` (25 real OSM Ankara districts)
  - `rail_line` (5 OSM route geometries: `M1–M4`, `A1`)
  - `rail_station` (54 official EGO stations with `v3` & `v4` priority scores and `osm_wheelchair` tags)
  - `bus_stop` (6,957 real EGO bus stops with UTF-8 repaired text, elevation `m`, and KNN distance)
  - `station_catchment_1000m` (UN SDG 11.2.1 1 km buffers)
  - `station_multimodal_500m` (500 m bus–rail transfer buffers)
  - `station_clusters` (54 stations tagged with K-Means `k=4` archetypes)
- **5 Attribute tables:** `transit_schedule` (665), `monthly_mode_ridership` (214), `ridership_record` (637), `service_alert` (260), `capacity_priority` (324).

## Option B — PostgreSQL / PostGIS Rebuild
```powershell
cd v4_frequency_ml
psql -U postgres -c "CREATE DATABASE ankara_rail_v4;"
psql -U postgres -d ankara_rail_v4 -f sql/schema_v4.sql
python scripts/00_extract_v3_baseline.py   # optional (baseline CSVs already bundled)
python scripts/01_parse_ego_timetables.py  # optional (ego_timetables.csv already bundled)
python scripts/02_load_and_generate_v4.py
psql -U postgres -d ankara_rail_v4 -f sql/queries_v4.sql > sql/queries_v4_output.txt
python scripts/03_export_gpkg_v4.py
python scripts/04_station_clustering_ml.py
python scripts/05_generate_figures.py
```

> **Note:** Pre-built `data/ankara_rail_v4.gpkg`, `data/ego_timetables.csv`, `data/station_clusters.csv`, `sql/queries_v4_output.txt`, and all 5 300-DPI figures in `figures/` are already bundled.
