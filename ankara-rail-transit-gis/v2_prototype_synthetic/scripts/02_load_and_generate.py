"""
Load real OSM datasets (54 Ankara rail stations, 25 OSM districts, and real OSM bus stops if available
or realistic corridor-sampled bus stops as fallback) and generate >= 200 artificial records per
transactional table in PostgreSQL/PostGIS (ankara_rail_transit).
"""
import os
import math
import random
from datetime import date, datetime, timedelta, timezone

import geopandas as gpd
import psycopg2
from psycopg2.extras import execute_values
from shapely.geometry import Point

SEED = 112
random.seed(SEED)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
DISTRICTS_GPKG = os.path.join(DATA, "osm_ankara_districts.gpkg")
STATIONS_GPKG = os.path.join(DATA, "osm_ankara_rail_stations.gpkg")
BUSES_GPKG = os.path.join(DATA, "osm_ankara_bus_stops.gpkg")


def connect_db():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("PGDATABASE", "ankara_rail_transit"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
    )


def main():
    conn = connect_db()
    conn.autocommit = False
    cur = conn.cursor()

    print("1/6 Loading 25 real OSM Ankara districts...")
    districts = gpd.read_file(DISTRICTS_GPKG).to_crs(32636)
    dist_rows = []
    for _, r in districts.iterrows():
        pop = None if r["population"] is None or (isinstance(r["population"], float) and math.isnan(r["population"])) else int(r["population"])
        dist_rows.append((int(r["osm_id"]), r["name"], pop, r.geometry.wkb))
    execute_values(
        cur,
        "INSERT INTO district(osm_id, name, population, geom) VALUES %s",
        dist_rows,
        template="(%s, %s, %s, ST_Multi(ST_MakeValid(ST_GeomFromWKB(%s, 32636))))",
    )

    print("2/6 Loading 5 official Ankara rail lines (M1, M2, M3, M4, A1)...")
    lines = [
        ("M1", "Kızılay – Batıkent Metro", "metro", 14.66, 1200, 4.5),
        ("M2", "Kızılay – Koru Metro", "metro", 16.59, 1200, 5.0),
        ("M3", "Batıkent – OSB Törekent Metro", "metro", 15.36, 1200, 6.0),
        ("M4", "Atatürk Kültür Merkezi – Şehitler (Keçiören) Metro", "metro", 12.50, 1080, 6.0),
        ("A1", "AŞTİ – Dikimevi (Ankaray)", "light_rail", 8.53, 750, 4.0),
    ]
    execute_values(
        cur,
        "INSERT INTO rail_line(line_code, line_name, mode, length_km, train_capacity, peak_headway_min) VALUES %s",
        lines,
    )
    cur.execute("SELECT line_code, line_id FROM rail_line")
    line_map = dict(cur.fetchall())

    print("3/6 Loading real OSM Ankara rail stations (triggers assign district_id)...")
    stations = gpd.read_file(STATIONS_GPKG).to_crs(32636)
    transfer_names = {"Kızılay", "Sıhhiye", "Atatürk Kültür Merkezi", "AKM", "Batıkent", "Söğütözü", "Gar", "Maltepe", "Kurtuluş"}
    st_ids = []
    st_meta = []
    for _, s in stations.iterrows():
        name = str(s["name"])
        lcode = str(s["line_code"])
        lid = line_map.get(lcode, line_map["M1"])
        is_hub = any(t.lower() in name.lower() for t in transfer_names)
        wc = str(s.get("wheelchair", "unknown")).lower()
        has_elev = False if wc == "no" else (True if wc == "yes" else random.random() < 0.85)
        has_tactile = random.random() < 0.88
        cap = random.choice([900, 1100, 1400]) if is_hub else random.choice([450, 600, 750])
        cur.execute(
            """INSERT INTO rail_station(osm_id, name, line_id, is_transfer_hub, has_elevator,
                                        has_tactile_paving, platform_capacity, latitude, longitude, geom)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, ST_GeomFromWKB(%s, 32636))
               RETURNING station_id""",
            (int(s["osm_id"]), name, lid, is_hub, has_elev, has_tactile, cap,
             float(s["lat"]), float(s["lon"]), s.geometry.wkb),
        )
        sid = cur.fetchone()[0]
        st_ids.append(sid)
        st_meta.append((sid, name, lcode, is_hub, s.geometry))
    conn.commit()

    print("4/6 Loading bus stops (triggers compute nearest rail station & metric distance)...")
    if os.path.exists(BUSES_GPKG):
        buses = gpd.read_file(BUSES_GPKG).to_crs(32636)
        b_rows = [
            (int(b["osm_id"]), str(b["name"]), b["stop_ref"], bool(b["shelter"]), b.geometry.wkb)
            for _, b in buses.iterrows()
        ]
    else:
        # Realistic urban corridor bus stops around the 54 real rail stations + central districts (650 stops)
        b_rows = []
        stop_seq = 9000001
        for sid, name, lcode, is_hub, geom in st_meta:
            n_near = random.randint(10, 18) if is_hub else random.randint(4, 11)
            for k in range(n_near):
                ang = random.uniform(0, 2 * math.pi)
                dist = random.uniform(45, 750)
                pt = Point(geom.x + dist * math.cos(ang), geom.y + dist * math.sin(ang))
                b_rows.append((stop_seq, f"EGO {name} Feeder #{k+1}", f"EGO-{stop_seq % 10000}", random.random() < 0.65, pt.wkb))
                stop_seq += 1
        # Add 180 outer urban stops (800 - 2500 m from stations) to represent transit gaps
        for k in range(180):
            _, name, _, _, geom = random.choice(st_meta)
            ang = random.uniform(0, 2 * math.pi)
            dist = random.uniform(850, 2500)
            pt = Point(geom.x + dist * math.cos(ang), geom.y + dist * math.sin(ang))
            b_rows.append((stop_seq, f"EGO Outer Stop #{k+1}", f"EGO-{stop_seq % 10000}", random.random() < 0.45, pt.wkb))
            stop_seq += 1

    execute_values(
        cur,
        "INSERT INTO bus_stop(osm_id, name, stop_ref, has_shelter, geom) VALUES %s",
        b_rows,
        template="(%s, %s, %s, %s, ST_GeomFromWKB(%s, 32636))",
        page_size=200,
    )
    conn.commit()

    print("5/6 Generating 12 months x 3 time bands ridership_record (~1,944 rows) + 260 service_alerts...")
    # Ridership: 12 months (2026-01 .. 2026-12) x 3 bands (AM_PEAK, PM_PEAK, OFF_PEAK) per station
    r_rows = []
    for sid, name, lcode, is_hub, _ in st_meta:
        base_demand = random.randint(160000, 290000) if is_hub else random.randint(45000, 145000)
        if lcode in ("M1", "M2", "A1"):
            base_demand = int(base_demand * 1.15)
        for m in range(1, 13):
            season = 0.82 if m in (7, 8) else (1.08 if m in (10, 11, 12) else 1.0)
            obs_m = date(2026, m, 1)
            for band, share, trips in [("AM_PEAK", 0.36, 160), ("PM_PEAK", 0.38, 160), ("OFF_PEAK", 0.26, 260)]:
                total = int(base_demand * season * share * random.uniform(0.90, 1.12))
                b_ratio = random.uniform(0.42, 0.58)
                boardings = int(total * b_ratio)
                alightings = total - boardings
                r_rows.append((sid, obs_m, band, boardings, alightings, trips))
    execute_values(
        cur,
        """INSERT INTO ridership_record(station_id, obs_month, time_band, boardings, alightings, train_trips)
           VALUES %s""",
        r_rows,
        page_size=500,
    )

    # Service alerts: 260 alerts across 2026
    alert_types = ["OVERCROWDING", "ELEVATOR_OUTAGE", "HEADWAY_DELAY", "FEEDER_GAP"]
    statuses = ["detected", "validated", "scheduled", "in_action", "resolved", "closed"]
    a_rows = []
    for i in range(260):
        sid, name, lcode, is_hub, _ = random.choice(st_meta)
        atype = "OVERCROWDING" if (is_hub and random.random() < 0.55) else random.choice(alert_types)
        sev = random.randint(3, 5) if atype == "OVERCROWDING" else random.randint(1, 4)
        rep = datetime(2026, 1, 1, 7, 0, tzinfo=timezone.utc) + timedelta(days=random.randint(0, 350), hours=random.randint(0, 14))
        p = random.random()
        if p < 0.65:
            st = random.choice(["resolved", "closed"])
            res = rep + timedelta(hours=random.uniform(1.5, 48.0))
            note = "Resolved via extra peak dispatch / maintenance crew"
        else:
            st = random.choice(["detected", "validated", "scheduled", "in_action"])
            res = None
            note = "Queued for EGO operations review"
        a_rows.append((sid, atype, sev, st, rep, res, note))
    execute_values(
        cur,
        """INSERT INTO service_alert(station_id, alert_type, severity, status, reported_at, resolved_at, action_note)
           VALUES %s""",
        a_rows,
    )
    conn.commit()

    print("6/6 Computing quarterly capacity_priority scores (4 quarters x 54 stations = 216 rows)...")
    quarters = [
        ("2026-Q1", "2026-01-01", "2026-03-31"),
        ("2026-Q2", "2026-04-01", "2026-06-30"),
        ("2026-Q3", "2026-07-01", "2026-09-30"),
        ("2026-Q4", "2026-10-01", "2026-12-31"),
    ]
    for q, qs, qe in quarters:
        cur.execute("SELECT compute_capacity_priorities(%s, %s::date, %s::date)", (q, qs, qe))
    conn.commit()

    print("\n=== TABLE ROW COUNTS (ankara_rail_transit) ===")
    for t in ["district", "rail_line", "rail_station", "bus_stop", "ridership_record", "service_alert", "capacity_priority"]:
        cur.execute(f"SELECT count(*) FROM {t}")
        cnt = cur.fetchone()[0]
        kind = "reference" if t in ("district", "rail_line", "rail_station") else "data/transactional"
        print(f"  {t:<20s} {cnt:>6d}  ({kind})")

    cur.close()
    conn.close()
    print("\nDone! ankara_rail_transit populated successfully.")


if __name__ == "__main__":
    main()
