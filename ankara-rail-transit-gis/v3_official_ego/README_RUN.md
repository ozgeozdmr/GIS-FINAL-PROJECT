# Ankara Rail Transit Station Analysis (v3 – Official EGO Data) — Local Run Guide

## Option A — Direct QGIS Access (Zero Server Setup)
Drag and drop **`data/ankara_rail_v3.gpkg`** (2.09 MB) directly into QGIS 3.x:
- **5 Spatial layers (EPSG:32636):**
  - `district` (25 real OSM Ankara districts)
  - `rail_station` (54 official EGO Metro & Ankaray stations with `2024-BASE` priority tiers)
  - `bus_stop` (**6,957 REAL EGO bus stops** with UTF-8 cleaned addresses, bus lines, route count, elevation `m`, and KNN distance to nearest rail station)
  - `station_catchment_1000m` (UN SDG 11.2.1 1 km buffers)
  - `station_multimodal_500m` (500 m bus–rail transfer buffers)
- **4 Attribute tables:** `rail_line` (5), `ridership_record` (702: 54 official EGO + 648 simulated 2026), `service_alert` (260), `capacity_priority` (270).

## Option B — One-Click PostgreSQL / PostGIS Rebuild
The database **`ankara_rail_v3`** is already created and populated on your local PostgreSQL 15 instance. To rebuild cleanly:
```powershell
cd v3_official_ego
.\setup_local.bat
```
*(Raw EGO Excel files are not bundled in `data/`; pre-built `.gpkg` files are already included for direct QGIS/SQL use. If you want to rebuild from raw spreadsheets, place both Sep/Oct 2024 EGO Excel files inside `v3_official_ego/data/` before running `02_load_and_generate.py`.)*

## Option C — pgAdmin 4 / VS Code Commands
```powershell
$psql = "C:\Program Files\PostgreSQL\15\bin\psql.exe"
& $psql -U postgres -h localhost -d ankara_rail_v3 -f "sql\schema.sql"
python scripts\02_load_and_generate.py
& $psql -U postgres -h localhost -d ankara_rail_v3 -f "sql\queries.sql"
python scripts\03_export_gpkg.py
```
*(In pgAdmin 4 Query Tool, select individual `SELECT ...;` statements and press **F5** to avoid `\echo` meta-commands.)*
