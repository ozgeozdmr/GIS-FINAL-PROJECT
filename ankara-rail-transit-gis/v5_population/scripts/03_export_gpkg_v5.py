"""Export the complete ankara_rail_v5 PostgreSQL/PostGIS database to data/ankara_rail_v5.gpkg."""
import os
import sqlite3
import warnings

warnings.filterwarnings("ignore")
import pandas as pd
import geopandas as gpd
import psycopg2

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_GPKG = os.path.join(BASE, "data", "ankara_rail_v5.gpkg")


def connect_db():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("PGDATABASE", "ankara_rail_v5"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
    )


SPATIAL_LAYERS = [
    ("district", "SELECT district_id, osm_id, name, population, geom FROM district", "geom"),
    ("rail_line", """
        SELECT line_id, line_code, line_name, mode, length_km::float, osm_length_km::float,
               train_capacity, peak_headway_min::float, geom
          FROM rail_line
         WHERE geom IS NOT NULL
    """, "geom"),
    ("rail_station", """
        SELECT rs.station_id, rs.osm_id, rs.name, rl.line_code, d.name AS district,
               rs.ego_address, rs.ego_district, rs.is_transfer_hub,
               rs.has_elevator, rs.has_tactile_paving, rs.osm_wheelchair, rs.platform_capacity,
               cp.avg_daily_pax, cp.pax_per_trip::float, cp.bus_stops_500m,
               cp.bus_routes_500m, cp.priority_score::float AS priority_score_v4,
               cp.priority_tier AS priority_tier_v4,
               cp3.priority_score::float AS priority_score_v3,
               cp3.priority_tier AS priority_tier_v3,
               rs.geom
          FROM rail_station rs
          JOIN rail_line rl ON rl.line_id = rs.line_id
          LEFT JOIN district d ON d.district_id = rs.district_id
          LEFT JOIN capacity_priority cp  ON cp.station_id  = rs.station_id AND cp.eval_period  = '2024-BASE'
          LEFT JOIN capacity_priority cp3 ON cp3.station_id = rs.station_id AND cp3.eval_period = '2024-BASE-V3'
    """, "geom"),
    ("bus_stop", """
        SELECT bs.stop_id, bs.stop_code, bs.location_text, rc.route_count, bs.elevation_m::float,
               bs.district_id, bs.nearest_station_id, bs.dist_to_station_m::float, bs.geom
          FROM bus_stop bs
          LEFT JOIN v_bus_stop_route_count rc ON rc.stop_id = bs.stop_id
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
    ("bus_route", "SELECT route_token, base_code, matched_route_code, match_type FROM bus_route"),
    ("stop_route", "SELECT stop_id, route_token FROM stop_route"),
    ("transit_schedule", "SELECT route_code, route_name, service_mode, origin, destination, duration_min, stop_count, weekday_trips, sat_trips, sun_trips, avg_daily_trips::float, source_url FROM transit_schedule"),
    ("monthly_mode_ridership", "SELECT record_id, obs_month::text AS obs_month, transport_mode, mode_group, total_monthly_pax, is_anomaly, data_source, source_file FROM monthly_mode_ridership"),
    ("ridership_record", "SELECT record_id, station_id, obs_month::text AS obs_month, avg_daily_pax::float, avg_daily_trips::float, pax_per_trip::float, seasonal_index::float, is_anomaly, data_source, trips_source FROM ridership_record"),
    ("service_alert", "SELECT alert_id, station_id, alert_type, severity, status, reported_at::text AS reported_at, resolved_at::text AS resolved_at, is_synthetic, action_note FROM service_alert"),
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
            "INSERT OR REPLACE INTO gpkg_contents (table_name, data_type, identifier, description) "
            "VALUES (?, 'attributes', ?, ?)",
            (name, name, f"Ankara Rail Transit v4 {name}"),
        )
        print(f"  [attribute] {name:<26s} {len(df):>6d} rows")
    sq.commit()
    sq.close()
    conn.close()
    print(f"Exported {OUT_GPKG} ({os.path.getsize(OUT_GPKG)/(1024*1024):.2f} MB)")


if __name__ == "__main__":
    main()
