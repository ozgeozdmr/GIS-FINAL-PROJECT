"""
Ankara Overpass API Durak Tamamlama + EGO Zirve Saat (07:00-09:00) Çıkarımı
===========================================================================
1. OSM Overpass API üzerinden Ankara geneli (Yenikent & dış ilçeler dahil)
   otobüs duraklarını çeker ve v5 bus_stop katmanıyla tekilleştirip birleştirir.
2. transit-tr-main/android-legacy/assets/ego-times/*.json (665 EGO hattı)
   dosyalarından GERÇEK hafta içi kalkış saatlerini ve sabah/akşam zirve
   sefer aralıklarını (headway) çıkarır.
"""

import os
import re
import json
import glob
import urllib.request
import urllib.parse
import warnings

import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import Point
from scipy.spatial import cKDTree

warnings.filterwarnings("ignore")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
V5_GPKG = os.path.abspath(os.path.join(BASE_DIR, "..", "v5_population", "data", "ankara_rail_v5.gpkg"))
EGO_TIMES_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "..", "..", "transit-tr-main", "transit-tr-main", "android-legacy", "assets", "ego-times"))

OUT_OSM_JSON = os.path.join(BASE_DIR, "osm_ankara_bus_stops.json")
OUT_OSM_GPKG = os.path.join(BASE_DIR, "osm_ankara_bus_stops.gpkg")
OUT_MERGED_GPKG = os.path.join(BASE_DIR, "merged_bus_stops_v6.gpkg")
OUT_PEAK_CSV = os.path.join(BASE_DIR, "ego_peak_headways.csv")

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

# Ankara merkez + Yenikent + dış ilçeler (Gölbaşı, Çubuk, Akyurt, Kahramankazan, Elmadağ)
BBOX = "39.65,32.35,40.25,33.25"


def fetch_overpass_stops():
    query = f"""
[out:json][timeout:60];
(
  node["highway"="bus_stop"]({BBOX});
  node["public_transport"="platform"]["bus"="yes"]({BBOX});
);
out body;
"""
    encoded = urllib.parse.urlencode({"data": query}).encode("utf-8")
    for url in OVERPASS_ENDPOINTS:
        print(f"Overpass sorgulanıyor: {url}")
        try:
            req = urllib.request.Request(
                url,
                data=encoded,
                headers={"User-Agent": "AnkaraRailTransitGIS-Academic/1.0"},
            )
            with urllib.request.urlopen(req, timeout=65) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                elems = data.get("elements", [])
                if elems:
                    with open(OUT_OSM_JSON, "w", encoding="utf-8") as f:
                        json.dump(elems, f, ensure_ascii=False)
                    print(f"  -> BAŞARILI: {len(elems)} OSM durak düğümü kaydedildi.")
                    return elems
        except Exception as e:
            print(f"  -> Hata ({url}): {e}")
    return []


def parse_hhmm(val):
    if not isinstance(val, str):
        return None
    m = re.match(r"^\s*(\d{1,2}):(\d{2})", val)
    if not m:
        return None
    h, mn = int(m.group(1)), int(m.group(2))
    if 0 <= h <= 23 and 0 <= mn <= 59:
        return h * 60 + mn
    return None


def extract_ego_peak_headways():
    files = sorted(glob.glob(os.path.join(EGO_TIMES_DIR, "*.json")))
    print(f"\nEGO hareket saatleri işleniyor: {len(files)} JSON dosyası...")
    rows = []
    for fp in files:
        try:
            with open(fp, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            continue
        days = d.get("days", [])
        wk_raw = days[0] if len(days) > 0 and isinstance(days[0], list) else []
        wk_mins = sorted({m for m in (parse_hhmm(x) for x in wk_raw) if m is not None})

        # Sabah zirve: 07:00-09:00 (420..540) | Kullanıcının Yenikent penceresi: 07:00-08:30 (420..510)
        am_peak = [m for m in wk_mins if 420 <= m <= 540]
        am_yk = [m for m in wk_mins if 420 <= m <= 510]
        pm_peak = [m for m in wk_mins if 1020 <= m <= 1140]  # 17:00-19:00

        def avg_headway(lst):
            if len(lst) < 2:
                return np.nan
            diffs = np.diff(lst)
            return round(float(np.mean(diffs)), 1)

        stops_list = d.get("stops", [])
        rows.append({
            "route_code": str(d.get("code", "")).strip(),
            "route_name": str(d.get("name", "")).strip(),
            "origin": str(d.get("origin", "")).strip(),
            "destination": str(d.get("destination", "")).strip(),
            "duration_min": d.get("duration_minutes", np.nan),
            "stop_count": len(stops_list),
            "weekday_trips_exact": len(wk_mins),
            "am_peak_0700_0900_trips": len(am_peak),
            "am_peak_0700_0830_trips": len(am_yk),
            "am_peak_headway_min": avg_headway(am_peak),
            "pm_peak_1700_1900_trips": len(pm_peak),
            "pm_peak_headway_min": avg_headway(pm_peak),
            "am_times_0700_0900": ", ".join(f"{m//60:02d}:{m%60:02d}" for m in am_peak),
            "first_stop_code": str(stops_list[0].get("code", "")) if stops_list else "",
            "first_stop_name": str(stops_list[0].get("name", "")) if stops_list else "",
        })

    df = pd.DataFrame(rows)
    df.to_csv(OUT_PEAK_CSV, index=False, encoding="utf-8-sig")
    print(f"  -> {len(df)} hat için zirve saat ve sefer aralıkları kaydedildi: {OUT_PEAK_CSV}")

    # Yenikent özeti
    yk = df[df["route_name"].str.upper().str.contains("YENİKENT|YENIKENT", na=False)]
    if len(yk):
        print("\n=== YENİKENT HATLARI GERÇEK SABAH ZİRVE (07:00–09:00) ARALIKLARI ===")
        print(yk[[
            "route_code", "route_name", "duration_min", "am_peak_0700_0830_trips",
            "am_peak_headway_min", "am_times_0700_0900"
        ]].to_string(index=False))
    return df


def merge_osm_with_v5(elems):
    print("\nv5 bus_stop ile OSM durakları birleştiriliyor...")
    v5_stops = gpd.read_file(V5_GPKG, layer="bus_stop")
    stations = gpd.read_file(V5_GPKG, layer="rail_station")
    districts = gpd.read_file(V5_GPKG, layer="district")

    for g in (v5_stops, stations, districts):
        if g.crs is None or g.crs.to_epsg() != 32636:
            g.to_crs(epsg=32636, inplace=True)

    if not elems:
        print("  -> OSM verisi alınamadı, sadece v5 durakları kullanılacak.")
        return

    osm_rows = []
    for e in elems:
        lat, lon = e.get("lat"), e.get("lon")
        if lat is None or lon is None:
            continue
        tags = e.get("tags", {})
        osm_rows.append({
            "osm_id": int(e["id"]),
            "name": tags.get("name", ""),
            "ref": tags.get("ref", ""),
            "operator": tags.get("operator", ""),
            "geometry": Point(lon, lat),
        })

    osm_gdf = gpd.GeoDataFrame(osm_rows, crs="EPSG:4326").to_crs(epsg=32636)
    osm_gdf.to_file(OUT_OSM_GPKG, driver="GPKG")

    # v5 duraklarına 35 m'den uzak olan YENİ OSM duraklarını seç (çift kayıt önleme)
    v5_xy = np.column_stack([v5_stops.geometry.x.values, v5_stops.geometry.y.values])
    osm_xy = np.column_stack([osm_gdf.geometry.x.values, osm_gdf.geometry.y.values])
    tree_v5 = cKDTree(v5_xy)
    dists_to_v5, _ = tree_v5.query(osm_xy, k=1)

    new_osm = osm_gdf[dists_to_v5 > 35.0].copy()

    # Yeni OSM duraklarını kendi içinde de 25 m tekilleştir (karşı yön değil aynı durak çiftlerini azalt)
    new_osm["source"] = "OSM_OVERPASS"
    new_osm["stop_code"] = new_osm["ref"].where(new_osm["ref"].astype(str).str.len() > 0, "OSM-" + new_osm["osm_id"].astype(str))
    new_osm["location_text"] = new_osm["name"].where(new_osm["name"].astype(str).str.len() > 0, "OSM Otobüs Durağı")
    new_osm["route_count"] = 0
    new_osm["elevation_m"] = np.nan

    # En yakın raylı istasyon mesafesi
    st_xy = np.column_stack([stations.geometry.x.values, stations.geometry.y.values])
    tree_st = cKDTree(st_xy)
    d_st, idx_st = tree_st.query(np.column_stack([new_osm.geometry.x.values, new_osm.geometry.y.values]), k=1)
    new_osm["nearest_station_id"] = stations.iloc[idx_st]["station_id"].values
    new_osm["dist_to_station_m"] = np.round(d_st, 1)

    # İlçe eşleştirme (spatial join)
    new_osm = gpd.sjoin(new_osm, districts[["district_id", "geometry"]], how="left", predicate="within").drop(columns=["index_right"], errors="ignore")

    v5_prep = v5_stops[["stop_code", "location_text", "route_count", "elevation_m", "district_id", "nearest_station_id", "dist_to_station_m", "geometry"]].copy()
    v5_prep["source"] = "EGO_V5"
    v5_prep["stop_id"] = v5_stops["stop_id"].values

    new_prep = new_osm[["stop_code", "location_text", "route_count", "elevation_m", "district_id", "nearest_station_id", "dist_to_station_m", "geometry", "source"]].copy()
    new_prep["stop_id"] = np.arange(100001, 100001 + len(new_prep))

    merged = gpd.GeoDataFrame(pd.concat([v5_prep, new_prep], ignore_index=True), crs="EPSG:32636")
    merged.to_file(OUT_MERGED_GPKG, driver="GPKG")

    # Yenikent bbox kontrolü
    m_wgs = merged.to_crs(epsg=4326)
    yk = m_wgs[(m_wgs.geometry.y.between(39.96, 40.06)) & (m_wgs.geometry.x.between(32.45, 32.60))]
    print(f"  -> v5 EGO durağı: {len(v5_prep)} | Eklenen yeni OSM durağı (>35m): {len(new_prep)} | TOPLAM: {len(merged)}")
    print(f"  -> Yenikent bölgesinde (39.96–40.06N, 32.45–32.60E) bulunan durak: {len(yk)} ({(yk['source']=='OSM_OVERPASS').sum()} OSM)")
    print(f"  -> Kaydedildi: {OUT_MERGED_GPKG}")


def main():
    elems = fetch_overpass_stops()
    merge_osm_with_v5(elems)
    extract_ego_peak_headways()


if __name__ == "__main__":
    main()
