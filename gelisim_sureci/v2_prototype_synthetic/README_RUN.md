# Ankara Rail Transit Station Analysis — Local Run Guide

## Option A — Direct QGIS Access (Zero Server Setup)
Drag and drop **`data/ankara_rail_transit.gpkg`** directly into QGIS 3.x:
- **5 Spatial layers (EPSG:32636):** `district` (25 OSM), `rail_station` (54 OSM stations with Q4 priority scores), `bus_stop` (651 stops with KNN distance), `station_catchment_1000m` (SDG 11.2.1 buffers), `station_multimodal_500m`.
- **4 Attribute tables:** `rail_line`, `ridership_record` (1,944), `service_alert` (260), `capacity_priority` (216).

## Option B — One-Click PostgreSQL / PostGIS Rebuild
The database **`ankara_rail_transit`** is already created and populated on local PostgreSQL 15. To rebuild from scratch:
```powershell
cd v2_prototype_synthetic
.\setup_local.bat
```

## Option C — pgAdmin 4 / VS Code Commands
```powershell
$psql = "C:\Program Files\PostgreSQL\15\bin\psql.exe"
& $psql -U postgres -h localhost -d ankara_rail_transit -f "sql\schema.sql"
python scripts\02_load_and_generate.py
& $psql -U postgres -h localhost -d ankara_rail_transit -f "sql\queries.sql"
python scripts\03_export_gpkg.py
```
