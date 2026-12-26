"""
Ankara Rail Transit Station Analysis (v5 - Population-based SDG 11.2.1)

Loads into PostgreSQL/PostGIS database `ankara_rail_v5` (schema: sql/schema_v5.sql):
  - 25 real OSM Ankara districts                      (data/osm_ankara_districts.gpkg)
  - 5 rail lines + OSM route geometries               (data/osm_ankara_rail_lines.geojson)
  - 54 official EGO stations (Oct-2024 Metro + Sep-2024 Ankaray)
                                                      (data/ego_station_baseline_2024.csv, from v3)
  - 6,957 real EGO bus stops (improved UTF-8 repair)  (data/bus_stops.gpkg)
  - 164,727 WorldPop 2020 Constrained 100 m cells     (data/worldpop_ankara_2020_100m.tif, CC BY 4.0)
  - 665 real EGO timetables                           (data/ego_timetables.csv)
  - 12 official 2024 monthly mode-level EGO files     (data/raw_ego/2024 * AYI EGO TOPLU ...xlsx)
  - 529 clean station ridership rows: 54 EGO_OFFICIAL + 475 EGO_SCALED_SEASONAL (Apr/May 2024 excluded)
  - A1 (Ankaray) avg_daily_trips filled from A1-D + A1-G timetables (EGO_TIMETABLE_PROXY)
  - 260 synthetic service alerts (shifted from 2026 to 2024, is_synthetic=TRUE, trigger-guarded)
  - 432 capacity_priority rows (8 periods x 54 stations)
"""
import os
import glob
import math
import unicodedata
import warnings
from datetime import date

warnings.filterwarnings("ignore")
import pandas as pd
import geopandas as gpd
import psycopg2
from psycopg2.extras import execute_values
import numpy as np
import rasterio
from pyproj import Transformer
from shapely.geometry import MultiLineString
from shapely.ops import unary_union, linemerge

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
RAW = os.path.join(DATA, "raw_ego")

DISTRICTS_GPKG = os.path.join(DATA, "osm_ankara_districts.gpkg")
STATIONS_GPKG = os.path.join(DATA, "osm_ankara_rail_stations.gpkg")
BUS_GPKG = os.path.join(DATA, "bus_stops.gpkg")
WORLDPOP_TIF = os.path.join(DATA, "worldpop_ankara_2020_100m.tif")
LINES_GEOJSON = os.path.join(DATA, "osm_ankara_rail_lines.geojson")
BASELINE_CSV = os.path.join(DATA, "ego_station_baseline_2024.csv")
ALERTS_CSV = os.path.join(DATA, "service_alert_v3.csv")
TIMETABLE_CSV = os.path.join(DATA, "ego_timetables.csv")

MONTHS_TR = {"OCAK": 1, "SUBAT": 2, "MART": 3, "NISAN": 4, "MAYIS": 5, "HAZIRAN": 6,
             "TEMMUZ": 7, "AGUSTOS": 8, "EYLUL": 9, "EKIM": 10, "KASIM": 11, "ARALIK": 12}
DAYS_2024 = {m: (date(2024 + (m == 12), m % 12 + 1, 1) - date(2024, m, 1)).days for m in range(1, 13)}

MODE_GROUP = {
    "EGO": "BUS_EGO", "METRO": "METRO", "ANKARAY": "ANKARAY", "TELEFERIK": "CABLE_CAR",
    "TCDD TASIMACILIK": "SUBURBAN_RAIL", "OTOPARK": "PARKING",
    "OTA SEHIRICI": "PRIVATE_BUS", "OHA SEHIRICI": "PRIVATE_BUS",
}

LINES = [
    ("M1", "Kızılay – Batıkent Metro", "metro", 14.66, 1200, 4.5),
    ("M2", "Kızılay – Koru Metro", "metro", 16.59, 1200, 5.0),
    ("M3", "Batıkent – OSB Törekent Metro", "metro", 15.36, 1200, 6.0),
    ("M4", "Atatürk Kültür Merkezi – Şehitler (Keçiören) Metro", "metro", 12.50, 1080, 6.0),
    ("A1", "AŞTİ – Dikimevi (Ankaray)", "light_rail", 8.53, 750, 4.0),
]
LINE_WAY_NAMES = {
    "M1": {"M1", "M1 Line 1", "M1 Line 2"}, "M2": {"M2", "M2 Line 1", "M2 Line 2"},
    "M3": {"M3", "M3 Line 1", "M3 Line 2"}, "M4": {"M4", "M4 Line 1", "M4 Line 2"},
    "A1": {"Ankaray Line 1", "Ankaray Line 2"},
}


def fold(s: str) -> str:
    s = unicodedata.normalize("NFC", str(s)).upper().strip()
    for a, b in [("İ", "I"), ("Ş", "S"), ("Ğ", "G"), ("Ü", "U"), ("Ö", "O"), ("Ç", "C"), ("Â", "A"), ("Î", "I")]:
        s = s.replace(a, b)
    return " ".join(s.split())


def fix_mojibake(val):
    """Repair UTF-8 text that was decoded as cp1252/latin-1 (e.g. 'Ã‡ankaya' -> 'Çankaya')."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    s = str(val).strip()
    for enc in ("cp1252", "latin1"):
        try:
            return s.encode(enc).decode("utf-8")
        except Exception:
            continue
    return s


def none_if_nan(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def connect_db():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("PGDATABASE", "ankara_rail_v5"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
    )


def load_monthly_files():
    # Filenames contain Turkish characters (NFC/NFD variants) -> match on folded ASCII names
    files = sorted(f for f in glob.glob(os.path.join(RAW, "2024*.xlsx"))
                   if "TOPLU TASIMA" in fold(os.path.basename(f)))
    if not files:
        raise SystemExit(f"No monthly mode-level EGO files found in {RAW}")
    if len(files) < 12:
        print(f"    [NOTE] Found {len(files)}/12 monthly mode-level EGO files "
              f"(Oct 2024 mode-level xlsx not present; only real files are loaded into monthly_mode_ridership).")
    rows, checks = [], []
    for f in files:
        name = os.path.basename(f)
        month = MONTHS_TR[fold(name).split()[1]]
        df = pd.read_excel(f, header=None).iloc[1:]
        total_reported = None
        s = 0
        for _, r in df.iterrows():
            label = unicodedata.normalize("NFC", str(r.iloc[0]).strip())
            raw_v = r.iloc[1]
            val = None
            if raw_v is not None and str(raw_v).strip() not in ("-", "", "nan"):
                val = int(float(raw_v))
            if fold(label) == "TOPLAM":
                total_reported = val
                continue
            grp = MODE_GROUP.get(fold(label), "REGIONAL")
            is_anom = month in (4, 5)
            rows.append((date(2024, month, 1), label, grp, val, is_anom, "EGO_OFFICIAL", name[:120]))
            s += val or 0
        checks.append((month, s, total_reported))
    return rows, checks


def build_line_geoms():
    gdf = gpd.read_file(LINES_GEOJSON).to_crs(32636)
    gdf = gdf[gdf.geometry.geom_type.isin(["LineString", "MultiLineString"])]
    out = {}
    for code, names in LINE_WAY_NAMES.items():
        ref = "A" if code == "A1" else code
        rel = gdf[(gdf.get("type") == "route") & (gdf.get("ref") == ref)]
        ways = gdf[gdf["name"].isin(names) & gdf["railway"].isin(["subway", "light_rail"])
                   & gdf["service"].isna()]
        geoms = list(rel.geometry) + list(ways.geometry)
        if not geoms:
            out[code] = (None, None)
            continue
        merged = linemerge(unary_union(geoms))
        if merged.geom_type == "LineString":
            merged = MultiLineString([merged])
        out[code] = (merged.wkb, round(merged.length / 1000.0, 2))
    return out


def main():
    conn = connect_db()
    conn.autocommit = False
    cur = conn.cursor()

    print("1/8 Loading 25 real OSM Ankara districts...")
    districts = gpd.read_file(DISTRICTS_GPKG).to_crs(32636)
    execute_values(cur, "INSERT INTO district(osm_id, name, population, geom) VALUES %s", [
        (int(r["osm_id"]), r["name"],
         None if none_if_nan(r["population"]) is None else int(r["population"]), r.geometry.wkb)
        for _, r in districts.iterrows()
    ], template="(%s, %s, %s, ST_Multi(ST_MakeValid(ST_GeomFromWKB(%s, 32636))))")

    print("2/8 Loading 5 rail lines + OSM route geometries...")
    geoms = build_line_geoms()
    for code, name, mode, km, cap, hw in LINES:
        wkb, osm_km = geoms.get(code, (None, None))
        cur.execute(
            """INSERT INTO rail_line(line_code, line_name, mode, length_km, train_capacity,
                                     peak_headway_min, osm_length_km, geom)
               VALUES (%s,%s,%s,%s,%s,%s,%s, CASE WHEN %s IS NULL THEN NULL
                                                  ELSE ST_Multi(ST_GeomFromWKB(%s, 32636)) END)""",
            (code, name, mode, km, cap, hw, osm_km, wkb, wkb))
        print(f"    {code}: OSM mapped track length {osm_km} km")
    cur.execute("SELECT line_code, line_id FROM rail_line")
    line_map = dict(cur.fetchall())

    print("3/8 Loading 54 official EGO stations (baseline from v3, IDs preserved)...")
    base = pd.read_csv(BASELINE_CSV).sort_values("station_id")
    osm_st = gpd.read_file(STATIONS_GPKG)
    wc_by_osm = {int(r["osm_id"]): str(r.get("wheelchair") or "unknown") for _, r in osm_st.iterrows()}
    for _, r in base.iterrows():
        cur.execute(
            """INSERT INTO rail_station(station_id, osm_id, name, line_id, ego_address, ego_district,
                                        is_transfer_hub, has_elevator, has_tactile_paving, osm_wheelchair,
                                        platform_capacity, latitude, longitude, geom)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, ST_SetSRID(ST_MakePoint(%s,%s), 32636))""",
            (int(r.station_id), int(r.osm_id), r["name"], line_map[r.line_code], r.ego_address,
             r.ego_district, bool(r.is_transfer_hub), bool(r.has_elevator), bool(r.has_tactile_paving),
             wc_by_osm.get(int(r.osm_id), "unknown"), int(r.platform_capacity),
             float(r.latitude), float(r.longitude), float(r.x_32636), float(r.y_32636)))
    cur.execute("SELECT setval('rail_station_station_id_seq', (SELECT max(station_id) FROM rail_station))")
    conn.commit()

    print("4/8 Loading 6,957 REAL EGO bus stops (triggers: district + KNN nearest station)...")
    buses = gpd.read_file(BUS_GPKG).to_crs(32636)
    b_rows, stop_tokens, seen = [], [], set()
    for idx, b in buses.iterrows():
        code = fix_mojibake(b["adi"]) or f"STOP_{idx}"
        if code in seen:
            code = f"{code}_{idx}"
        seen.add(code)
        hatlar = fix_mojibake(b["hatlar"]) or ""
        toks = sorted({h.strip()[:30] for h in hatlar.split(",") if h.strip()})
        stop_tokens.append((code[:30], toks))
        elev = none_if_nan(b["yukseklik"])
        b_rows.append((code[:30], fix_mojibake(b["yeri"]),
                       None if elev is None else float(elev), b.geometry.wkb))
    execute_values(cur, """INSERT INTO bus_stop(stop_code, location_text, elevation_m, geom)
                           VALUES %s""", b_rows,
                   template="(%s, %s, %s, ST_GeomFromWKB(%s, 32636))", page_size=500)
    conn.commit()

    print("4b/9 Loading WorldPop 2020 Constrained 100 m population grid (CC BY 4.0)...")
    with rasterio.open(WORLDPOP_TIF) as src:
        arr = src.read(1)
        nodata = src.nodata
        rows_idx, cols_idx = np.where((arr != nodata) & (arr > 0))
        vals = arr[rows_idx, cols_idx].astype(float)
        xs_ll, ys_ll = rasterio.transform.xy(src.transform, rows_idx, cols_idx, offset="center")
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:32636", always_xy=True)
    xs_utm, ys_utm = transformer.transform(np.asarray(xs_ll), np.asarray(ys_ll))
    pop_rows = [
        (round(float(v), 3), float(x), float(y))
        for v, x, y in zip(vals, xs_utm, ys_utm)
    ]
    execute_values(
        cur,
        """INSERT INTO population_grid(pop_count, geom) VALUES %s""",
        pop_rows,
        template="(%s, ST_SetSRID(ST_MakePoint(%s, %s), 32636))",
        page_size=2000,
    )
    cur.execute("""
        UPDATE population_grid pg
           SET district_id = d.district_id
          FROM district d
         WHERE ST_Intersects(d.geom, pg.geom)
    """)
    cur.execute("ANALYZE population_grid;")
    print(f"    Loaded {len(pop_rows):,} populated pixels; total = {vals.sum():,.1f}")
    conn.commit()

    print("5/8 Loading 665 real EGO timetables (transit_schedule)...")
    tt = pd.read_csv(TIMETABLE_CSV)
    execute_values(cur, """INSERT INTO transit_schedule(route_code, route_name, service_mode, origin, destination,
                               duration_min, stop_count, weekday_trips, sat_trips, sun_trips, avg_daily_trips, source_url)
                           VALUES %s""", [
        (r.route_code, none_if_nan(r.route_name), r.service_mode, none_if_nan(r.origin), none_if_nan(r.destination),
         None if none_if_nan(r.duration_min) is None else int(r.duration_min), int(r.stop_count),
         int(r.weekday_trips), int(r.sat_trips), int(r.sun_trips), float(r.avg_daily_trips), none_if_nan(r.source_url))
        for r in tt.itertuples()])
    a1 = tt[tt.route_code.isin(["A1-D", "A1-G"])]
    a1_proxy = round(float(a1.avg_daily_trips.sum()), 1)
    print(f"    A1 proxy trips/day (A1-D + A1-G weekly-weighted) = {a1_proxy}")

    print("5b/9 Populating normalized bus_route & stop_route tables (EXACT/BASE_CODE/UNMATCHED)...")
    bus_sched = tt[tt["service_mode"] == "BUS"]
    exact_codes = set(bus_sched["route_code"].astype(str))
    base_to_code = {}
    for rc in sorted(exact_codes):
        base_to_code.setdefault(rc.split("-", 1)[0], rc)
    all_tokens = sorted({t for _, toks in stop_tokens for t in toks})
    br_rows = []
    for tok in all_tokens:
        base_c = tok.split("-", 1)[0]
        if tok in exact_codes:
            br_rows.append((tok, base_c, tok, "EXACT"))
        elif base_c in base_to_code:
            br_rows.append((tok, base_c, base_to_code[base_c], "BASE_CODE"))
        else:
            br_rows.append((tok, base_c, None, "UNMATCHED"))
    execute_values(cur, """INSERT INTO bus_route(route_token, base_code, matched_route_code, match_type)
                           VALUES %s""", br_rows, page_size=500)
    cur.execute("SELECT stop_code, stop_id FROM bus_stop")
    code_to_id = dict(cur.fetchall())
    sr_rows = [(code_to_id[sc], tok) for sc, toks in stop_tokens for tok in toks]
    execute_values(cur, "INSERT INTO stop_route(stop_id, route_token) VALUES %s", sr_rows, page_size=2000)
    cur.execute("SELECT match_type, count(*) FROM bus_route GROUP BY match_type ORDER BY match_type")
    print("    bus_route match_type counts:", dict(cur.fetchall()), f"| stop_route rows: {len(sr_rows):,}")
    conn.commit()

    print("6/8 Loading official 2024 monthly mode-level EGO files...")
    m_rows, checks = load_monthly_files()
    execute_values(cur, """INSERT INTO monthly_mode_ridership(obs_month, transport_mode, mode_group,
                               total_monthly_pax, is_anomaly, data_source, source_file) VALUES %s""", m_rows)
    for month, s, tot in checks:
        flag = "ANOMALY (excluded from seasonality/scaling/scores)" if month in (4, 5) else ("OK" if tot is None or s == tot else f"MISMATCH (reported {tot})")
        print(f"    2024-{month:02d}: sum of modes = {s:,} {flag}")

    monthly = pd.DataFrame(m_rows, columns=["obs_month", "mode", "grp", "pax", "is_anomaly", "src", "file"])
    monthly_clean = monthly[~monthly["is_anomaly"]]
    present_months = sorted({m.month for m in monthly_clean.obs_month})

    def daily(grp, m):
        sub = monthly_clean[(monthly_clean.grp == grp) & (monthly_clean.obs_month == date(2024, m, 1))]
        if sub.empty:
            return None
        return sub.pax.sum() / DAYS_2024[m]

    def baseline_daily(grp, bm):
        d = daily(grp, bm)
        if d is not None:
            return d
        # Fallback if baseline month mode-level file is absent (e.g. Oct 2024): midpoint of adjacent months
        prev_d, next_d = daily(grp, bm - 1), daily(grp, bm + 1)
        print(f"    [NOTE] {grp} baseline month 2024-{bm:02d} absent in mode-level files; "
              f"using Sep/Nov midpoint daily avg for scaling denominator only.")
        return (prev_d + next_d) / 2.0

    idx = {}
    for g, bm in (("METRO", 10), ("ANKARAY", 9)):
        bd = float(baseline_daily(g, bm))
        idx[g] = {m: float(daily(g, m)) / bd for m in present_months if daily(g, m) is not None}
    print("    Seasonality index (daily avg) METRO vs Oct :", {m: round(v, 3) for m, v in idx["METRO"].items()})
    print("    Seasonality index (daily avg) ANKARAY vs Sep:", {m: round(v, 3) for m, v in idx["ANKARAY"].items()})

    print("7/8 Station ridership: 54 EGO_OFFICIAL + EGO_SCALED_SEASONAL (Apr/May 2024 anomalies excluded)...")
    r_rows = []
    for r in base.itertuples():
        is_a1 = r.line_code == "A1"
        grp = "ANKARAY" if is_a1 else "METRO"
        base_m = 9 if is_a1 else 10
        trips = none_if_nan(r.avg_daily_trips)
        if trips is not None:
            trips = float(trips)
            t_src = "EGO_OFFICIAL"
        elif is_a1:
            trips, t_src = float(a1_proxy), "EGO_TIMETABLE_PROXY"
        else:
            t_src = None
        for m in range(1, 13):
            if m == base_m:
                r_rows.append((int(r.station_id), date(2024, m, 1), round(float(r.avg_daily_pax), 1),
                               trips, 1.0, False, "EGO_OFFICIAL", t_src))
            elif m in idx[grp]:
                k = float(idx[grp][m])
                r_rows.append((int(r.station_id), date(2024, m, 1), round(float(r.avg_daily_pax) * k, 1),
                               trips, round(k, 4), False, "EGO_SCALED_SEASONAL", t_src))
    execute_values(cur, """INSERT INTO ridership_record(station_id, obs_month, avg_daily_pax, avg_daily_trips,
                               seasonal_index, is_anomaly, data_source, trips_source) VALUES %s""", r_rows, page_size=500)

    def shift_to_2024(ts):
        if ts is None or (isinstance(ts, float) and math.isnan(ts)):
            return None
        s = str(ts).strip()
        return s.replace("2026-", "2024-", 1) if s.startswith("2026-") else s

    alerts = pd.read_csv(ALERTS_CSV)
    execute_values(cur, """INSERT INTO service_alert(station_id, alert_type, severity, status, reported_at,
                               resolved_at, is_synthetic, action_note) VALUES %s""", [
        (int(a.station_id), a.alert_type, int(a.severity), a.status, shift_to_2024(a.reported_at),
         shift_to_2024(none_if_nan(a.resolved_at)), True, none_if_nan(a.action_note)) for a in alerts.itertuples()])
    conn.commit()

    print("8/8 Computing capacity_priority (8 periods x 54 stations)...")
    # (period, start, end, official_only, use_proxy, use_ppt, include_alerts)
    periods = [
        ("2024-BASE-V3",     "2024-09-01", "2024-10-31", True,  False, True,  False),  # A1 pax/trip NULL
        ("2024-BASE",        "2024-09-01", "2024-10-31", True,  True,  True,  False),  # main score (no synthetic alerts)
        ("2024-BASE-NO-PPT", "2024-09-01", "2024-10-31", True,  True,  False, False),  # ranking without pax_per_trip
        ("2024-BASE-ALERTS", "2024-09-01", "2024-10-31", True,  True,  True,  True),   # separate scenario w/ synthetic alerts
        ("2024-Q1",          "2024-01-01", "2024-03-31", False, True,  True,  False),
        ("2024-Q2",          "2024-04-01", "2024-06-30", False, True,  True,  False),  # NOTE: June 2024 only (Apr/May excluded)
        ("2024-Q3",          "2024-07-01", "2024-09-30", False, True,  True,  False),
        ("2024-Q4",          "2024-10-01", "2024-12-31", False, True,  True,  False),
    ]
    for p, ps, pe, off, prox, ppt, inc_a in periods:
        cur.execute("SELECT compute_capacity_priorities(%s, %s::date, %s::date, %s, %s, %s, %s)",
                    (p, ps, pe, off, prox, ppt, inc_a))
    conn.commit()

    print("\n=== TABLE ROW COUNTS (ankara_rail_v5) ===")
    ref = ("district", "rail_line", "rail_station")
    for t in ["district", "rail_line", "rail_station", "bus_stop", "bus_route", "stop_route",
              "population_grid", "transit_schedule", "monthly_mode_ridership",
              "ridership_record", "service_alert", "capacity_priority"]:
        cur.execute(f"SELECT count(*) FROM {t}")
        print(f"  {t:<24s} {cur.fetchone()[0]:>6d}  ({'reference (real)' if t in ref else 'data/transactional'})")
    cur.close()
    conn.close()
    print("\nDone! ankara_rail_v5 populated successfully.")


if __name__ == "__main__":
    main()
