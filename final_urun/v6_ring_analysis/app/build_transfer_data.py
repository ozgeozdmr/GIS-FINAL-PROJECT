"""
Ankara Aktarma & Ring Simülasyon Arayüzü — Veri Derleyici
=========================================================
665 gerçek EGO hareket saati (ego-times/*.json) + 9.325 birleşik durak
(merged_bus_stops_v6.gpkg) + 54 raylı istasyon + v6.1 Top 15 ring önerisi
-> tek bir hafif JavaScript veri dosyasına (transit_data.js) dönüştürür.

Bu sayede index.html çift tıklanarak (file://) veya GitHub Pages'te
ek sunucu / CORS sorunu olmadan anında çalışır!
"""

import os
import re
import json
import glob
import warnings

import pandas as pd
import geopandas as gpd

warnings.filterwarnings("ignore")

APP_DIR = os.path.dirname(os.path.abspath(__file__))
V6_DIR = os.path.dirname(APP_DIR)
V5_GPKG = os.path.abspath(os.path.join(V6_DIR, "..", "v5_population", "data", "ankara_rail_v5.gpkg"))
MERGED_GPKG = os.path.join(V6_DIR, "merged_bus_stops_v6.gpkg")
TOP20_CSV = os.path.join(V6_DIR, "ring_candidates_top20_v6_osm.csv")
EGO_TIMES_DIR = os.path.abspath(os.path.join(V6_DIR, "..", "..", "..", "transit-tr-main", "transit-tr-main", "android-legacy", "assets", "ego-times"))

OUT_JS = os.path.join(APP_DIR, "transit_data.js")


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


def main():
    print("1) Durak koordinatları ve raylı istasyonlar yükleniyor...")
    ms = gpd.read_file(MERGED_GPKG).to_crs(epsg=4326)
    coord_map = {}
    for _, r in ms.iterrows():
        c = str(r["stop_code"]).strip()
        if c and c not in coord_map and not c.startswith("OSM-"):
            coord_map[c] = [round(float(r.geometry.y), 5), round(float(r.geometry.x), 5)]

    stations_gdf = gpd.read_file(V5_GPKG, layer="rail_station").to_crs(epsg=4326)
    rail_list = []
    for _, r in stations_gdf.iterrows():
        rail_list.append({
            "n": str(r["name"]),
            "l": str(r["line_code"]),
            "lat": round(float(r.geometry.y), 5),
            "lon": round(float(r.geometry.x), 5),
        })

    print("2) 665 EGO hareket saati dosyası derleniyor...")
    stops = {}
    routes = {}
    files = sorted(glob.glob(os.path.join(EGO_TIMES_DIR, "*.json")))
    for fp in files:
        try:
            with open(fp, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            continue
        code = str(d.get("code", "")).strip()
        if not code:
            continue
        dur = int(d.get("duration_minutes") or 45)
        days_out = []
        raw_days = d.get("days", [])
        for di in range(3):
            lst = raw_days[di] if di < len(raw_days) and isinstance(raw_days[di], list) else []
            mins = sorted({m for m in (parse_hhmm(x) for x in lst) if m is not None})
            days_out.append(mins)

        seq_codes = []
        for s in d.get("stops", []):
            sc = str(s.get("code", "")).strip()
            sn = str(s.get("name", "")).strip()
            if not sc:
                continue
            seq_codes.append(sc)
            if sc not in stops:
                ll = coord_map.get(sc)
                stops[sc] = {
                    "n": sn or sc,
                    "lat": ll[0] if ll else None,
                    "lon": ll[1] if ll else None,
                    "r": [],
                }
            elif (not stops[sc]["n"] or stops[sc]["n"] == sc) and sn:
                stops[sc]["n"] = sn
            if code not in stops[sc]["r"]:
                stops[sc]["r"].append(code)

        if seq_codes:
            routes[code] = {
                "n": str(d.get("name", "")).strip(),
                "d": dur,
                "t": days_out,
                "s": seq_codes,
            }

    print("3) Önerilen ring koridorları (Yenikent + v6.1 Top 15) ekleniyor...")
    top_df = pd.read_csv(TOP20_CSV).head(15)
    rings = [
        {
            "id": "R-YK",
            "label": "Yenikent Belediye → OSB-Törekent Metro (M3)",
            "district": "Sincan / Yenikent",
            "score": 92.0,
            "headway": 25,
            "window": "Hafta içi 07:00–08:30",
            "est_min": 22,
            "note": "Mevcut 572 hattı 07:00–08:30 arasında sadece 2 sefer (07:40, 08:15) ve 90 dk dolaşımlı. Önerilen doğrudan ring ile sabah zirve yükü raylı sisteme aktarılır.",
            "departures": [420, 445, 470, 495, 510],
            "o_lat": 39.9978,
            "o_lon": 32.5175,
            "d_lat": 40.0085,
            "d_lon": 32.5676,
            "existing_compare": "572",
            "is_benchmark": True,
        }
    ]
    # Rail lookup for destination coords & district_id lookup for accurate origin matching
    rail_ll = {r["n"]: [r["lat"], r["lon"]] for r in rail_list}
    districts_gdf = gpd.read_file(V5_GPKG, layer="district")
    dist_name_to_id = {str(r["name"]).strip().lower(): int(r["district_id"]) for _, r in districts_gdf.iterrows()}
    # Load origin coords by filtering within the corridor's own district first
    ms_all = gpd.read_file(MERGED_GPKG).to_crs(epsg=4326)
    for _, row in top_df.iterrows():
        st_name = row["corridor_label"].split("→")[1].split("(")[0].strip()
        d_ll = rail_ll.get(st_name, [39.92, 32.85])
        neigh = row["corridor_label"].split("→")[0].strip().replace(" Mh.", "")
        d_id = dist_name_to_id.get(str(row["district"]).strip().lower())
        pool = ms_all[ms_all["district_id"] == d_id] if d_id is not None else ms_all
        match = pool[pool["location_text"].fillna("").str.contains(neigh, case=False, regex=False)]
        if len(match) == 0:
            match = ms_all[ms_all["location_text"].fillna("").str.contains(neigh, case=False, regex=False)]
        if len(match) > 0:
            o_lat = round(float(match.geometry.y.mean()), 5)
            o_lon = round(float(match.geometry.x.mean()), 5)
        else:
            o_lat, o_lon = d_ll[0] + 0.025, d_ll[1] + 0.025
        rings.append({
            "id": f"R-{int(row['rank']):02d}",
            "label": str(row["corridor_label"]),
            "district": str(row["district"]),
            "score": float(row["ring_priority_score"]),
            "headway": int(row["rec_headway_min"]),
            "window": str(row["rec_window"]),
            "est_min": round(float(row["est_one_way_min"]), 1),
            "note": f"WorldPop: {int(row['pop_worldpop']):,} · 07–09 ort. sefer: {row['avg_am_peak_0700_0900_trips']} · Min. {int(row['min_vehicles'])} araç",
            "departures": list(range(420, 541, int(row["rec_headway_min"]))),
            "o_lat": o_lat,
            "o_lon": o_lon,
            "d_lat": d_ll[0],
            "d_lon": d_ll[1],
            "existing_compare": str(row["sample_existing_routes"]).split(",")[0].strip(),
            "is_benchmark": False,
        })

    # Exact coords for OSB-Törekent from rail_list
    for r in rail_list:
        if "OSB" in r["n"].upper():
            rings[0]["d_lat"], rings[0]["d_lon"] = r["lat"], r["lon"]
            break

    payload = {
        "meta": {
            "stops_total": len(stops),
            "stops_with_coords": sum(1 for v in stops.values() if v["lat"] is not None),
            "routes_total": len(routes),
            "rail_total": len(rail_list),
            "rings_total": len(rings),
        },
        "stops": stops,
        "routes": routes,
        "rail": rail_list,
        "rings": rings,
    }

    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write("window.TRANSIT_DATA = ")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    size_mb = os.path.getsize(OUT_JS) / (1024 * 1024)
    print(f"\nTAMAMLANDI -> {OUT_JS} ({size_mb:.2f} MB)")
    print("Meta:", payload["meta"])


if __name__ == "__main__":
    main()
