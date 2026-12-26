"""Export the complete ankara_rail_v3 PostgreSQL/PostGIS database to a single QGIS GeoPackage."""
import os
import sqlite3
import pandas as pd
import geopandas as gpd
import psycopg2

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_GPKG = os.path.join(BASE, "data", "ankara_rail_v3.gpkg")

def connect_db():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("PGDATABASE", "ankara_rail_v3"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
    )

SPATIAL_LAYERS = [
    ("district", "SELECT district_id, osm_id, name, population, geom FROM district", "geom"),
    ("rail_station", """
        SELECT rs.station_id, rs.osm_id, rs.name, rl.line_code, d.name AS district,
               rs.ego_address, rs.ego_district, rs.is_transfer_hub,
               rs.has_elevator, rs.has_tactile_paving, rs.platform_capacity,
               cp.avg_daily_pax, cp.pax_per_trip::float, cp.bus_stops_500m,
               cp.bus_routes_500m, cp.priority_score::float, cp.priority_tier, rs.geom
          FROM rail_station rs
          JOIN rail_line rl ON rl.line_id = rs.line_id
          LEFT JOIN district d ON d.district_id = rs.district_id
          LEFT JOIN capacity_priority cp ON cp.station_id = rs.station_id AND cp.eval_period = '2024-BASE'
    """, "geom"),
    ("bus_stop", """
        SELECT stop_id, stop_code, location_text, bus_lines, route_count, elevation_m::float,
               district_id, nearest_station_id, dist_to_station_m::float, geom
          FROM bus_stop
    """, "geom"),
    ("station_catchment_1000m", """
        SELECT rs.station_id, rs.name, rl.line_code,
               ST_Buffer(rs.geom, 1000)::geometry(Polygon, 32636) AS geom
          FROM rail_station rs JOIN rail_line rl ON rl.line_id = rs.line_id
    """, "geom"),
    ("station_multimodal_500m", """
        SELECT rs.station_id, rs.name, rl.line_code,
               ST_Buffer(rs.geom, 500)::geometry(Polygon, 32636) AS geom
          FROM rail_station rs JOIN rail_line rl ON rl.line_id = rs.line_id
    """, "geom"),
]

ATTRIBUTE_TABLES = [
    ("rail_line", "SELECT line_id, line_code, line_name, mode, length_km::float, train_capacity, peak_headway_min::float FROM rail_line"),
    ("ridership_record", "SELECT record_id, station_id, obs_month::text AS obs_month, avg_daily_pax::float, avg_daily_trips::float, pax_per_trip::float, data_source FROM ridership_record"),
    ("service_alert", "SELECT alert_id, station_id, alert_type, severity, status, reported_at::text AS reported_at, resolved_at::text AS resolved_at, action_note FROM service_alert"),
    ("capacity_priority", "SELECT priority_id, station_id, eval_period, avg_daily_pax, pax_per_trip::float, bus_stops_500m, bus_routes_500m, open_alerts, priority_score::float, priority_tier, computed_at::text AS computed_at FROM capacity_priority"),
]

def main():
    if os.path.exists(OUT_GPKG):
        os.remove(OUT_GPKG)
    conn = connect_db()
    for name, sql, gcol in SPATIAL_LAYERS:
        gdf = gpd.read_postgis(sql, conn, geom_col=gcol, crs="EPSG:32636")
        gdf.to_file(OUT_GPKG, layer=name, driver="GPKG")
        print(f"  [spatial]   {name:<26s} {len(gdf):>6d} features")

    sq = sqlite3.connect(OUT_GPKG)
    for name, sql in ATTRIBUTE_TABLES:
        df = pd.read_sql(sql, conn)
        df.to_sql(name, sq, if_exists="replace", index=False)
        sq.execute(
            "INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier, description) VALUES (?, 'attributes', ?, ?)",
            (name, name, f"Ankara Rail Transit v3 {name}"),
        )
        print(f"  [attribute] {name:<26s} {len(df):>6d} rows")
    sq.commit()
    sq.close()
    conn.close()
    print(f"Exported {OUT_GPKG} ({os.path.getsize(OUT_GPKG)/(1024*1024):.2f} MB)")

if __name__ == "__main__":
    main()
