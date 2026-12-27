# Ankara Rail Transit Station Analysis (v5 – Population-based SDG 11.2.1) — Run Guide

## Option A — Direct QGIS Access (Zero Server Setup)
Drag and drop **`data/ankara_rail_v5.gpkg`** directly into QGIS 3.x:
- **7 Spatial layers (EPSG:32636):**
  - `district` (25 real OSM Ankara districts)
  - `rail_line` (5 OSM route geometries: `M1–M4`, `A1`)
  - `rail_station` (54 official EGO stations with `v3` & `v5` scores and `osm_wheelchair` tags)
  - `bus_stop` (6,957 real EGO bus stops with derived `route_count`, elevation `m`, and KNN distance)
  - `station_catchment_1000m` (UN SDG 11.2.1 1 km buffers)
  - `station_multimodal_500m` (500 m bus–rail transfer buffers)
  - `station_clusters` (54 stations tagged with exploratory K-Means `k=4`, weak sil. `0.302`)
- **7 Attribute tables:** `bus_route` (520), `stop_route` (31,062), `transit_schedule` (665), `monthly_mode_ridership` (214, Apr/May flagged `is_anomaly`), `ridership_record` (529 clean rows), `service_alert` (260, shifted to 2024, `is_synthetic=TRUE`), `capacity_priority` (432 = 8 periods × 54 stations).
- **Population raster:** `data/worldpop_ankara_2020_100m.tif` (WorldPop 2020 Constrained 100 m UNadj, **CC BY 4.0**, 891 KB; loaded into PostGIS `population_grid` with 164,727 pixels + GiST index).

## Option B — Clean Rebuild from Empty PostgreSQL / PostGIS Database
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
