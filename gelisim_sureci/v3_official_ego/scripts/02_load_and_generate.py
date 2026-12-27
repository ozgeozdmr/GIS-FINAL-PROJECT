"""
Ankara Rail Transit Station Analysis (v3 – Official EGO Data Integrated)
Loads:
  - 25 real OSM Ankara districts (osm_ankara_districts.gpkg)
  - 54 official EGO rail stations: Oct 2024 Metro (43) + Sep 2024 Ankaray (11)
    matched to real OSM station coordinates (osm_ankara_rail_stations.gpkg)
  - 6,957 REAL EGO bus stops (ego/bus_stops.gpkg) with UTF-8 mojibake cleanup
  - Official EGO Sep/Oct 2024 ridership & daily trips (data_source='EGO_OFFICIAL')
    + scaled monthly series (data_source='SIMULATED') for 2026-Q1..Q4
  - 260 synthetic service_alert rows + computed capacity_priority rows
"""
import os
import math
import shutil
import random
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import geopandas as gpd
import psycopg2
from psycopg2.extras import execute_values

SEED = 352
random.seed(SEED)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)

EGO_DIR = os.path.join(BASE, "data")
SRC_P2_DATA = os.path.join(os.path.dirname(BASE), "v2_prototype_synthetic", "data")

DISTRICTS_GPKG = os.path.join(DATA, "osm_ankara_districts.gpkg")
STATIONS_GPKG = os.path.join(DATA, "osm_ankara_rail_stations.gpkg")
BUS_GPKG = os.path.join(DATA, "bus_stops.gpkg")
METRO_XLSX = os.path.join(EGO_DIR, "2024 EKİM AYI EGO METRO DURAK VERİLERİ.xlsx")
ANKARAY_XLSX = os.path.join(EGO_DIR, "2024 EYLÜL AYI EGO ANKARAY DURAK VERİLERİ.xlsx")

# Copy reference datasets from v2_prototype_synthetic/data/ if not already bundled in data/
for src, dst in [
    (os.path.join(SRC_P2_DATA, "osm_ankara_districts.gpkg"), DISTRICTS_GPKG),
    (os.path.join(SRC_P2_DATA, "osm_ankara_rail_stations.gpkg"), STATIONS_GPKG),
]:
    if os.path.exists(src) and not os.path.exists(dst):
        shutil.copy2(src, dst)


def fix_mojibake(val):
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return None
    s = str(val).strip()
    try:
        return s.encode("latin1").decode("utf-8")
    except Exception:
        return s


def norm(s: str) -> str:
    s = str(s).upper().replace("\n", " ").replace("-", " ").replace("/", " ")
    for a, b in [("İ", "I"), ("I", "I"), ("Ş", "S"), ("Ğ", "G"), ("Ü", "U"), ("Ö", "O"), ("Ç", "C"), ("Â", "A"), ("Î", "I")]:
        s = s.replace(a, b)
    for w in ["ISTASYONU", "15 TEMMUZ", "MILLI IRADE", "MILI IRADE", "1910 ANKARAGUCU"]:
        s = s.replace(w, " ")
    return " ".join(s.split())


# Explicit mapping for tricky EGO Excel names -> OSM station names
EGO_TO_OSM = {
    "BATI MERKEZI": "Batı Merkez",
    "METEROLOJI": "Meteoroloji",
    "GAZINO": "Şehitler",
    "DEVLET MAHALLESI": "Devlet Mahallesi/1910 Ankaragücü",
    "TARIM BAKANLIGI DANISTAY": "Tarım Bakanlığı-Danıştay",
    "ANADOLU ANITKABIR": "Anadolu/Anıtkabir",
    "KIZILAY": "15 Temmuz Kızılay Millî İrade",
    "MILLI KUTUPHANE": "Millî Kütüphane",
    "SIHHIYE": "Sıhhiye",
    "DISKAPI": "Dışkapı",
    "OSB TOREKENT": "OSB-Törekent",
    "HARIKALAR DIYARI": "Harikalar Diyarı",
    "FATIH": "Fatih",
    "ASTI": "AŞTİ",
    "BESEVLER": "Beşevler",
    "BAHCELIEVLER": "Bahçelievler",
    "DIKIMEVI": "Dikimevi",
    "KURTULUS": "Kurtuluş",
    "UCUM": "Ümitköy",
    "UMITKOY": "Ümitköy",
    "CAYYOLU": "Çayyolu",
    "ISTANBUL YOLU": "İstanbul Yolu",
    "BOTANIK": "Botanik",
    "ATATURK KULTUR MERKEZI": "Atatürk Kültür Merkezi",
    "AKKOPRU": "Akköprü",
    "IVEDIK": "İvedik",
    "MACUNKOY": "Macunköy",
    "SOGUTOZU": "Söğütözü",
    "ODTU": "ODTÜ",
    "BILKENT": "Bilkent",
    "ASKI": "ASKİ",
    "BELEDIYE": "Belediye",
    "KUYUBASI": "Kuyubaşı",
    "MECIDIYE": "Mecidiye",
    "OSTIM": "OSTİM",
}

# Correct official Ankara rail line per station name (M1, M2, M3, M4, A1)
OFFICIAL_LINE = {
    "OSB-TÖREKENT": "M3", "GOP": "M3", "FATİH": "M3", "HARİKALAR DİYARI": "M3",
    "DEVLET MAHALLESİ": "M3", "ERYAMAN 5": "M3", "ERYAMAN 1-2": "M3",
    "İSTANBUL YOLU": "M3", "BOTANİK": "M3", "MESA": "M3", "BATI MERKEZİ": "M3",
    "BATIKENT": "M1", "OSTİM": "M1", "MACUNKÖY": "M1", "HASTANE": "M1",
    "DEMETEVLER": "M1", "YENİMAHALLE": "M1", "İVEDİK": "M1", "AKKÖPRÜ": "M1",
    "ULUS": "M1", "SIHHIYE": "M1", "KIZILAY": "M1",
    "NECATİBEY": "M2", "MİLLİ KÜTÜPHANE": "M2", "SÖĞÜTÖZÜ": "M2", "MTA": "M2",
    "ODTÜ": "M2", "BİLKENT": "M2", "TARIM BAKANLIĞI - DANIŞTAY": "M2",
    "BEYTEPE": "M2", "ÜMİTKÖY": "M2", "ÇAYYOLU": "M2", "KORU": "M2",
    "GAZİNO": "M4", "DUTLUK": "M4", "KUYUBAŞI": "M4", "MECİDİYE": "M4",
    "BELEDİYE": "M4", "METEROLOJİ": "M4", "DIŞKAPI": "M4", "ASKİ": "M4",
}


def parse_trips(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    s = str(v).strip().replace(",", ".")
    if s in ("-", "", "nan"):
        return None
    try:
        val = float(s)
        return val if val > 0 else None
    except Exception:
        return None


def connect_db():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("PGDATABASE", "ankara_rail_v3"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
    )


def main():
    missing_xlsx = [p for p in (METRO_XLSX, ANKARAY_XLSX) if not os.path.exists(p)]
    if missing_xlsx:
        print("Raw EGO Excel files not found in data/:")
        for p in missing_xlsx:
            print(f"  - {os.path.basename(p)}")
        print(
            "\nNote: Pre-built GeoPackage files (data/ankara_rail_v3.gpkg and "
            "data/bus_stops.gpkg) and verified SQL outputs (sql/queries_output.txt) "
            "are already bundled for direct QGIS/SQL use."
        )
        print(
            "To rebuild the PostGIS database from scratch, place both official EGO "
            "Excel files in v3_official_ego/data/ and re-run this script."
        )
        return

    conn = connect_db()
    conn.autocommit = False
    cur = conn.cursor()

    print("1/6 Loading 25 real OSM Ankara districts...")
    districts = gpd.read_file(DISTRICTS_GPKG).to_crs(32636)
    dist_rows = [
        (int(r["osm_id"]), r["name"],
         None if r["population"] is None or (isinstance(r["population"], float) and math.isnan(r["population"])) else int(r["population"]),
         r.geometry.wkb)
        for _, r in districts.iterrows()
    ]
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

    print("3/6 Matching & loading 54 official EGO rail stations (43 Metro + 11 Ankaray)...")
    osm_st = gpd.read_file(STATIONS_GPKG).to_crs(32636)
    osm_by_name = {row["name"]: row for _, row in osm_st.iterrows()}
    osm_by_norm = {norm(row["name"]): row for _, row in osm_st.iterrows()}

    def find_osm(ego_name: str):
        n = norm(ego_name)
        if n in EGO_TO_OSM and EGO_TO_OSM[n] in osm_by_name:
            return osm_by_name[EGO_TO_OSM[n]]
        if n in osm_by_norm:
            return osm_by_norm[n]
        for k, row in osm_by_norm.items():
            if n in k or k in n:
                return row
        raise ValueError(f"Could not match EGO station '{ego_name}' (norm='{n}') to OSM!")

    transfer_norm = {"KIZILAY", "SIHHIYE", "ATATURK KULTUR MERKEZI", "BATIKENT", "SOGUTOZU", "MALTEPE", "KURTULUS"}

    ego_metro = pd.read_excel(METRO_XLSX)
    ego_ankaray = pd.read_excel(ANKARAY_XLSX)

    station_entries = []  # (station_id, line_code, is_hub, ego_pax, ego_trips, obs_month)

    # 43 Metro rows (Oct 2024)
    for _, r in ego_metro.iterrows():
        line_raw = str(r.iloc[0]).replace("\n", " ")
        name = str(r.iloc[1]).strip()
        addr = str(r.iloc[2]).strip()
        dist = str(r.iloc[3]).strip()
        trips = parse_trips(r.iloc[4])
        pax = float(r.iloc[5])
        lcode = "M4" if "M4" in line_raw else OFFICIAL_LINE.get(name, "M1")
        if name == "ATATÜRK KÜLTÜR MERKEZİ":
            lcode = "M4" if "M4" in line_raw else "M1"
        osm_row = find_osm(name)
        is_hub = norm(name) in transfer_norm
        wc = str(osm_row.get("wheelchair", "unknown")).lower()
        has_elev = False if wc == "no" else (True if wc == "yes" else random.random() < 0.88)
        has_tact = random.random() < 0.90
        cap = 1400 if is_hub else 750
        cur.execute(
            """INSERT INTO rail_station(osm_id, name, line_id, ego_address, ego_district,
                                        is_transfer_hub, has_elevator, has_tactile_paving,
                                        platform_capacity, latitude, longitude, geom)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, ST_GeomFromWKB(%s, 32636))
               RETURNING station_id""",
            (int(osm_row["osm_id"]), osm_row["name"], line_map[lcode], addr, dist,
             is_hub, has_elev, has_tact, cap, float(osm_row["lat"]), float(osm_row["lon"]),
             osm_row.geometry.wkb),
        )
        sid = cur.fetchone()[0]
        station_entries.append((sid, lcode, is_hub, pax, trips, date(2024, 10, 1)))

    # 11 Ankaray rows (Sep 2024)
    for _, r in ego_ankaray.iterrows():
        name = str(r.iloc[0]).strip()
        addr = str(r.iloc[1]).strip()
        dist = str(r.iloc[2]).strip()
        trips = parse_trips(r.iloc[3])
        pax = float(r.iloc[4])
        osm_row = find_osm(name)
        is_hub = norm(name) in transfer_norm
        wc = str(osm_row.get("wheelchair", "unknown")).lower()
        has_elev = False if wc == "no" else (True if wc == "yes" else random.random() < 0.88)
        has_tact = random.random() < 0.88
        cap = 1100 if is_hub else 650
        cur.execute(
            """INSERT INTO rail_station(osm_id, name, line_id, ego_address, ego_district,
                                        is_transfer_hub, has_elevator, has_tactile_paving,
                                        platform_capacity, latitude, longitude, geom)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, ST_GeomFromWKB(%s, 32636))
               RETURNING station_id""",
            (int(osm_row["osm_id"]), osm_row["name"], line_map["A1"], addr, dist,
             is_hub, has_elev, has_tact, cap, float(osm_row["lat"]), float(osm_row["lon"]),
             osm_row.geometry.wkb),
        )
        sid = cur.fetchone()[0]
        station_entries.append((sid, "A1", is_hub, pax, trips, date(2024, 9, 1)))
    conn.commit()
    print(f"  Matched and inserted {len(station_entries)} official EGO stations (100% matched!)")

    print("4/6 Loading 6,957 REAL EGO bus stops (triggers assign district & nearest rail KNN)...")
    buses = gpd.read_file(BUS_GPKG).to_crs(32636)
    b_rows = []
    seen_codes = set()
    for idx, b in buses.iterrows():
        code = fix_mojibake(b["adi"]) or f"STOP_{idx}"
        if code in seen_codes:
            code = f"{code}_{idx}"
        seen_codes.add(code)
        loc = fix_mojibake(b["yeri"])
        hatlar = fix_mojibake(b["hatlar"]) or ""
        rcnt = len([h for h in hatlar.split(",") if h.strip()])
        elev = b["yukseklik"]
        elev = None if elev is None or (isinstance(elev, float) and math.isnan(elev)) else float(elev)
        b_rows.append((code[:30], loc, hatlar or None, rcnt, elev, b.geometry.wkb))

    execute_values(
        cur,
        """INSERT INTO bus_stop(stop_code, location_text, bus_lines, route_count, elevation_m, geom)
           VALUES %s""",
        b_rows,
        template="(%s, %s, %s, %s, %s, ST_GeomFromWKB(%s, 32636))",
        page_size=500,
    )
    conn.commit()

    print("5/6 Loading OFFICIAL EGO ridership (54 rows) + 2026 simulated monthly series (648 rows) + 260 alerts...")
    r_rows = []
    for sid, lcode, is_hub, pax, trips, obs_m in station_entries:
        # Real official EGO row
        r_rows.append((sid, obs_m, round(pax, 1), trips, "EGO_OFFICIAL"))
        # Scaled 2026 monthly series (12 months) anchored to the real EGO baseline
        for m in range(1, 13):
            season = 0.80 if m in (7, 8) else (1.07 if m in (10, 11, 12) else 1.0)
            sim_pax = round(pax * season * random.uniform(0.93, 1.08), 1)
            sim_trips = round(trips * (0.95 if m in (7, 8) else 1.0), 1) if trips else None
            r_rows.append((sid, date(2026, m, 1), sim_pax, sim_trips, "SIMULATED"))

    execute_values(
        cur,
        """INSERT INTO ridership_record(station_id, obs_month, avg_daily_pax, avg_daily_trips, data_source)
           VALUES %s""",
        r_rows,
        page_size=500,
    )

    alert_types = ["OVERCROWDING", "ELEVATOR_OUTAGE", "HEADWAY_DELAY", "FEEDER_GAP"]
    a_rows = []
    for _ in range(260):
        sid, lcode, is_hub, pax, _, _ = random.choice(station_entries)
        atype = "OVERCROWDING" if (pax > 12000 and random.random() < 0.6) else random.choice(alert_types)
        sev = random.randint(3, 5) if atype == "OVERCROWDING" else random.randint(1, 4)
        rep = datetime(2026, 1, 1, 7, 0, tzinfo=timezone.utc) + timedelta(days=random.randint(0, 350), hours=random.randint(0, 14))
        if random.random() < 0.65:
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

    print("6/6 Computing capacity_priority scores (2024-BASE + 2026-Q1..Q4 = 270 rows)...")
    periods = [
        ("2024-BASE", "2024-09-01", "2024-10-31"),
        ("2026-Q1", "2026-01-01", "2026-03-31"),
        ("2026-Q2", "2026-04-01", "2026-06-30"),
        ("2026-Q3", "2026-07-01", "2026-09-30"),
        ("2026-Q4", "2026-10-01", "2026-12-31"),
    ]
    for p, ps, pe in periods:
        cur.execute("SELECT compute_capacity_priorities(%s, %s::date, %s::date)", (p, ps, pe))
    conn.commit()

    print("\n=== TABLE ROW COUNTS (ankara_rail_v3) ===")
    for t in ["district", "rail_line", "rail_station", "bus_stop", "ridership_record", "service_alert", "capacity_priority"]:
        cur.execute(f"SELECT count(*) FROM {t}")
        cnt = cur.fetchone()[0]
        kind = "reference (real)" if t in ("district", "rail_line", "rail_station") else "data/transactional"
        print(f"  {t:<20s} {cnt:>6d}  ({kind})")

    cur.close()
    conn.close()
    print("\nDone! ankara_rail_v3 populated successfully.")


if __name__ == "__main__":
    main()
