"""
Ankara Rail Transit Station Analysis (v3) — Live PostGIS Web API Server
Serves interactive dashboard (index.html) + live REST/GeoJSON endpoints
backed by PostgreSQL/PostGIS database `ankara_rail_v3`.
Zero external web framework needed — uses Python stdlib + psycopg2.
"""
import json
import os
import sys
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import psycopg2
from psycopg2.extras import RealDictCursor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("WEB_PORT", "8765"))

DB_CFG = {
    "host": os.environ.get("PGHOST", "localhost"),
    "port": int(os.environ.get("PGPORT", "5432")),
    "dbname": os.environ.get("PGDATABASE", "ankara_rail_v3"),
    "user": os.environ.get("PGUSER", "postgres"),
    "password": os.environ.get("PGPASSWORD", ""),
}

VALID_PERIODS = {"2024-BASE", "2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4"}


def json_default(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    return str(obj)


def query_db(sql, params=None):
    with psycopg2.connect(**DB_CFG) as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, params or ())
            return cur.fetchall()


def query_geojson(sql, params=None):
    with psycopg2.connect(**DB_CFG) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            row = cur.fetchone()
            return row[0] if row and row[0] else {"type": "FeatureCollection", "features": []}


SQL_SUMMARY = """
SELECT
    (SELECT count(*) FROM rail_station) AS stations,
    (SELECT count(*) FROM rail_line) AS lines,
    (SELECT count(*) FROM district) AS districts,
    (SELECT count(*) FROM bus_stop) AS bus_stops,
    (SELECT COALESCE(round(sum(avg_daily_pax)), 0)::int
       FROM ridership_record WHERE data_source = 'EGO_OFFICIAL') AS total_daily_pax,
    (SELECT count(*) FROM capacity_priority
      WHERE eval_period = '2024-BASE' AND priority_tier = 'CRITICAL') AS critical_stations,
    (SELECT count(*) FROM service_alert) AS alerts,
    (SELECT round(100.0 * count(*) FILTER (WHERE dist_to_station_m > 1000) / NULLIF(count(*), 0), 1)
       FROM bus_stop) AS city_gap_pct;
"""

SQL_Q1 = """
WITH rail_catchment AS (
    SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, 1000))) AS geom
      FROM rail_station
),
district_pax AS (
    SELECT rs.district_id,
           sum(rr.avg_daily_pax)::int AS ego_daily_pax
      FROM rail_station rs
      JOIN ridership_record rr ON rr.station_id = rs.station_id
                              AND rr.data_source = 'EGO_OFFICIAL'
     GROUP BY rs.district_id
)
SELECT d.district_id,
       d.name AS district,
       d.population,
       count(rs.station_id) AS rail_stations,
       COALESCE(max(dp.ego_daily_pax), 0) AS ego_daily_pax,
       round((ST_Area(d.geom) / 1e6)::numeric, 2) AS district_km2,
       round((ST_Area(ST_Intersection(d.geom, rc.geom)) / 1e6)::numeric, 2) AS covered_km2,
       round((100.0 * ST_Area(ST_Intersection(d.geom, rc.geom)) / ST_Area(d.geom))::numeric, 2) AS area_covered_pct,
       round(ST_Y(ST_Transform(ST_PointOnSurface(d.geom), 4326))::numeric, 6) AS lat,
       round(ST_X(ST_Transform(ST_PointOnSurface(d.geom), 4326))::numeric, 6) AS lon
  FROM district d
  CROSS JOIN rail_catchment rc
  LEFT JOIN rail_station rs ON rs.district_id = d.district_id
  LEFT JOIN district_pax dp ON dp.district_id = d.district_id
 WHERE ST_Intersects(d.geom, rc.geom)
 GROUP BY d.district_id, d.name, d.population, d.geom, rc.geom
 ORDER BY ego_daily_pax DESC, area_covered_pct DESC;
"""

SQL_Q2 = """
SELECT rs.station_id,
       rs.name AS station,
       rl.line_code,
       d.name AS district,
       COALESCE(rr.avg_daily_pax::int, 0) AS ego_daily_pax,
       count(bs.stop_id) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 300)) AS bus_stops_300m,
       count(bs.stop_id) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 500)) AS bus_stops_500m,
       COALESCE(sum(bs.route_count) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 500)), 0) AS total_bus_routes_500m,
       round(avg(bs.dist_to_station_m) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 500))::numeric, 1) AS avg_feeder_dist_m,
       round(ST_Y(ST_Transform(rs.geom, 4326))::numeric, 6) AS lat,
       round(ST_X(ST_Transform(rs.geom, 4326))::numeric, 6) AS lon
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  LEFT JOIN ridership_record rr ON rr.station_id = rs.station_id AND rr.data_source = 'EGO_OFFICIAL'
  LEFT JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500)
 GROUP BY rs.station_id, rs.name, rl.line_code, d.name, rr.avg_daily_pax, rs.geom
 ORDER BY total_bus_routes_500m DESC, bus_stops_500m DESC;
"""

SQL_Q3 = """
SELECT rl.line_code,
       rl.line_name,
       rl.mode,
       count(DISTINCT rs.station_id) AS stations,
       round(sum(rr.avg_daily_pax))::int AS total_daily_pax,
       round(avg(rr.avg_daily_pax))::int AS avg_pax_per_station,
       round(avg(rr.avg_daily_trips)::numeric, 1) AS avg_daily_trips,
       round(avg(rr.pax_per_trip)::numeric, 1) AS avg_pax_per_trip
  FROM rail_line rl
  JOIN rail_station rs ON rs.line_id = rl.line_id
  JOIN ridership_record rr ON rr.station_id = rs.station_id
                          AND rr.data_source = 'EGO_OFFICIAL'
 GROUP BY rl.line_id, rl.line_code, rl.line_name, rl.mode
 ORDER BY total_daily_pax DESC;
"""

SQL_Q4 = """
SELECT rs.station_id,
       rs.name AS station,
       rl.line_code,
       d.name AS district,
       cp.eval_period,
       cp.avg_daily_pax,
       cp.pax_per_trip,
       cp.bus_stops_500m,
       cp.bus_routes_500m,
       cp.priority_score,
       cp.priority_tier,
       round(ST_Y(ST_Transform(rs.geom, 4326))::numeric, 6) AS lat,
       round(ST_X(ST_Transform(rs.geom, 4326))::numeric, 6) AS lon
  FROM capacity_priority cp
  JOIN rail_station rs ON rs.station_id = cp.station_id
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
 WHERE cp.eval_period = %s
 ORDER BY cp.priority_score DESC;
"""

SQL_Q5 = """
SELECT rs.station_id,
       rs.name AS station,
       rl.line_code,
       d.name AS district,
       rs.has_elevator,
       count(bs.stop_id) AS bus_stops_500m,
       round(min(bs.elevation_m)::numeric, 1) AS min_elev_m,
       round(max(bs.elevation_m)::numeric, 1) AS max_elev_m,
       round((max(bs.elevation_m) - min(bs.elevation_m))::numeric, 1) AS elev_relief_m,
       round(ST_Y(ST_Transform(rs.geom, 4326))::numeric, 6) AS lat,
       round(ST_X(ST_Transform(rs.geom, 4326))::numeric, 6) AS lon
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500)
                  AND bs.elevation_m IS NOT NULL
 GROUP BY rs.station_id, rs.name, rl.line_code, d.name, rs.has_elevator, rs.geom
HAVING count(bs.stop_id) >= 3
 ORDER BY elev_relief_m DESC;
"""

SQL_Q6 = """
SELECT d.district_id,
       d.name AS district,
       d.population,
       count(bs.stop_id) AS total_ego_bus_stops,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m <= 500) AS within_500m,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m <= 1000) AS within_1000m,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m > 1000) AS beyond_1000m_gap,
       round(100.0 * count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m > 1000) / count(bs.stop_id), 1) AS gap_pct,
       round(avg(bs.dist_to_station_m)::numeric, 0) AS avg_dist_to_rail_m,
       round(ST_Y(ST_Transform(ST_PointOnSurface(d.geom), 4326))::numeric, 6) AS lat,
       round(ST_X(ST_Transform(ST_PointOnSurface(d.geom), 4326))::numeric, 6) AS lon
  FROM bus_stop bs
  LEFT JOIN district d ON d.district_id = bs.district_id
 WHERE d.name IS NOT NULL
 GROUP BY d.district_id, d.name, d.population, d.geom
HAVING count(bs.stop_id) >= 50
 ORDER BY beyond_1000m_gap DESC;
"""

GEO_DISTRICTS = """
WITH rail_catchment AS (
    SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, 1000))) AS geom FROM rail_station
),
district_pax AS (
    SELECT rs.district_id, sum(rr.avg_daily_pax)::int AS ego_daily_pax
      FROM rail_station rs
      JOIN ridership_record rr ON rr.station_id = rs.station_id AND rr.data_source = 'EGO_OFFICIAL'
     GROUP BY rs.district_id
),
district_stops AS (
    SELECT district_id,
           count(*) AS bus_stops,
           round(100.0 * count(*) FILTER (WHERE dist_to_station_m > 1000) / NULLIF(count(*), 0), 1) AS gap_pct,
           round(avg(dist_to_station_m)::numeric, 0) AS avg_dist_m
      FROM bus_stop
     GROUP BY district_id
)
SELECT json_build_object(
    'type', 'FeatureCollection',
    'features', COALESCE(json_agg(json_build_object(
        'type', 'Feature',
        'geometry', ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Transform(d.geom, 4326), 0.0008))::json,
        'properties', json_build_object(
            'name', d.name,
            'population', d.population,
            'rail_stations', COALESCE(st.cnt, 0),
            'ego_daily_pax', COALESCE(dp.ego_daily_pax, 0),
            'area_covered_pct', round((100.0 * ST_Area(ST_Intersection(d.geom, rc.geom)) / ST_Area(d.geom))::numeric, 2),
            'bus_stops', COALESCE(ds.bus_stops, 0),
            'gap_pct', COALESCE(ds.gap_pct, 100),
            'avg_dist_m', COALESCE(ds.avg_dist_m, 0)
        )
    )), '[]'::json)
)
FROM district d
CROSS JOIN rail_catchment rc
LEFT JOIN (SELECT district_id, count(*) AS cnt FROM rail_station GROUP BY district_id) st ON st.district_id = d.district_id
LEFT JOIN district_pax dp ON dp.district_id = d.district_id
LEFT JOIN district_stops ds ON ds.district_id = d.district_id;
"""

GEO_STATIONS = """
WITH elev AS (
    SELECT rs.station_id,
           round((max(bs.elevation_m) - min(bs.elevation_m))::numeric, 1) AS elev_relief_m
      FROM rail_station rs
      JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500) AND bs.elevation_m IS NOT NULL
     GROUP BY rs.station_id
)
SELECT json_build_object(
    'type', 'FeatureCollection',
    'features', COALESCE(json_agg(json_build_object(
        'type', 'Feature',
        'geometry', ST_AsGeoJSON(ST_Transform(rs.geom, 4326))::json,
        'properties', json_build_object(
            'station_id', rs.station_id,
            'name', rs.name,
            'line_code', rl.line_code,
            'line_name', rl.line_name,
            'district', COALESCE(d.name, '-'),
            'has_elevator', rs.has_elevator,
            'is_transfer_hub', rs.is_transfer_hub,
            'avg_daily_pax', COALESCE(cp.avg_daily_pax, 0),
            'pax_per_trip', COALESCE(cp.pax_per_trip, 0),
            'bus_stops_500m', COALESCE(cp.bus_stops_500m, 0),
            'bus_routes_500m', COALESCE(cp.bus_routes_500m, 0),
            'priority_score', COALESCE(cp.priority_score, 0),
            'priority_tier', COALESCE(cp.priority_tier, 'LOW'),
            'elev_relief_m', COALESCE(e.elev_relief_m, 0)
        )
    )), '[]'::json)
)
FROM rail_station rs
JOIN rail_line rl ON rl.line_id = rs.line_id
LEFT JOIN district d ON d.district_id = rs.district_id
LEFT JOIN capacity_priority cp ON cp.station_id = rs.station_id AND cp.eval_period = %s
LEFT JOIN elev e ON e.station_id = rs.station_id;
"""

GEO_CATCHMENT = """
SELECT json_build_object(
    'type', 'FeatureCollection',
    'features', COALESCE(json_agg(json_build_object(
        'type', 'Feature',
        'geometry', ST_AsGeoJSON(ST_Transform(ST_Buffer(rs.geom, %s), 4326))::json,
        'properties', json_build_object(
            'name', rs.name,
            'line_code', rl.line_code,
            'radius_m', %s
        )
    )), '[]'::json)
)
FROM rail_station rs
JOIN rail_line rl ON rl.line_id = rs.line_id;
"""

GEO_BUS_STOPS = """
SELECT json_build_object(
    'type', 'FeatureCollection',
    'features', COALESCE(json_agg(json_build_object(
        'type', 'Feature',
        'geometry', ST_AsGeoJSON(ST_Transform(bs.geom, 4326))::json,
        'properties', json_build_object(
            'n', COALESCE(bs.location_text, 'Durak ' || COALESCE(bs.stop_code, bs.stop_id::text)),
            'd', round(bs.dist_to_station_m::numeric, 0),
            'r', COALESCE(bs.route_count, 0),
            'e', CASE WHEN bs.elevation_m IS NOT NULL THEN round(bs.elevation_m::numeric, 0) ELSE NULL END
        )
    )), '[]'::json)
)
FROM bus_stop bs;
"""

SQL_TEXTS = {
    "q1": SQL_Q1.strip(),
    "q2": SQL_Q2.strip(),
    "q3": SQL_Q3.strip(),
    "q4": SQL_Q4.strip(),
    "q5": SQL_Q5.strip(),
    "q6": SQL_Q6.strip(),
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stdout.write(f"[API] {self.address_string()} - {fmt % args}\n")

    def send_json(self, payload, status=200):
        body = json.dumps(payload, default=json_default, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if path in ("/", "/index.html"):
                html_path = os.path.join(BASE_DIR, "index.html")
                with open(html_path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if path == "/api/summary":
                rows = query_db(SQL_SUMMARY)
                self.send_json(rows[0] if rows else {})
                return

            if path == "/api/q1":
                self.send_json({"sql": SQL_TEXTS["q1"], "rows": query_db(SQL_Q1)})
                return
            if path == "/api/q2":
                self.send_json({"sql": SQL_TEXTS["q2"], "rows": query_db(SQL_Q2)})
                return
            if path == "/api/q3":
                self.send_json({"sql": SQL_TEXTS["q3"], "rows": query_db(SQL_Q3)})
                return
            if path == "/api/q4":
                period = qs.get("period", ["2024-BASE"])[0]
                if period not in VALID_PERIODS:
                    period = "2024-BASE"
                self.send_json({"sql": SQL_TEXTS["q4"], "period": period, "rows": query_db(SQL_Q4, (period,))})
                return
            if path == "/api/q5":
                self.send_json({"sql": SQL_TEXTS["q5"], "rows": query_db(SQL_Q5)})
                return
            if path == "/api/q6":
                self.send_json({"sql": SQL_TEXTS["q6"], "rows": query_db(SQL_Q6)})
                return

            if path == "/api/geo/districts":
                self.send_json(query_geojson(GEO_DISTRICTS))
                return
            if path == "/api/geo/stations":
                period = qs.get("period", ["2024-BASE"])[0]
                if period not in VALID_PERIODS:
                    period = "2024-BASE"
                self.send_json(query_geojson(GEO_STATIONS, (period,)))
                return
            if path == "/api/geo/catchment":
                radius = int(qs.get("radius", ["1000"])[0])
                radius = 500 if radius == 500 else 1000
                self.send_json(query_geojson(GEO_CATCHMENT, (radius, radius)))
                return
            if path == "/api/geo/bus_stops":
                self.send_json(query_geojson(GEO_BUS_STOPS))
                return

            self.send_json({"error": "Not found"}, status=404)
        except Exception as e:
            self.send_json({"error": str(e)}, status=500)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print("=" * 64)
    print(f" Ankara Rail Transit v3 Dashboard running at http://localhost:{PORT}")
    print(f" Connected DB: {DB_CFG['dbname']} @ {DB_CFG['host']}:{DB_CFG['port']}")
    print(" Press Ctrl+C to stop.")
    print("=" * 64)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
        server.server_close()
