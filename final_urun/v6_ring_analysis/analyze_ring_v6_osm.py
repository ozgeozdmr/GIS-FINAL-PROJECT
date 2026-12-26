"""
Ankara Ring (Besleyici/Tampon) Sefer Analizi — v6.1 (Overpass OSM + Gerçek EGO Zirve Saatleri)
===============================================================================================
Veri:
  - merged_bus_stops_v6.gpkg (9.325 durak = 6.957 EGO v5 + 2.368 yeni OSM Overpass durağı)
  - ego_peak_headways.csv (665 EGO hattı gerçek 07:00–09:00 / 17:00–19:00 sefer aralıkları)
  - ankara_rail_v5.gpkg (rail_station, rail_line, district, stop_route, bus_route)
  - worldpop_ankara_2020_100m.tif (WorldPop 2020, CC BY 4.0)
"""

import os
import re
import math
import warnings
from collections import Counter

import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.mask import mask
from shapely.geometry import LineString, box, mapping
from shapely.ops import unary_union
import matplotlib.pyplot as plt
import folium

warnings.filterwarnings("ignore")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
V5_DATA = os.path.abspath(os.path.join(BASE_DIR, "..", "v5_population", "data"))
V5_GPKG = os.path.join(V5_DATA, "ankara_rail_v5.gpkg")
WORLDPOP_TIF = os.path.join(V5_DATA, "worldpop_ankara_2020_100m.tif")

MERGED_STOPS_GPKG = os.path.join(BASE_DIR, "merged_bus_stops_v6.gpkg")
PEAK_CSV = os.path.join(BASE_DIR, "ego_peak_headways.csv")

OUT_CSV = os.path.join(BASE_DIR, "ring_candidates_top20_v6_osm.csv")
OUT_HTML = os.path.join(BASE_DIR, "ring_analysis_map_v6_osm.html")
OUT_PNG = os.path.join(BASE_DIR, "ring_candidates_summary_v6_osm.png")

GRID_SIZE_M = 2000
ROAD_DETOUR_FACTOR = 1.30
AVG_FEEDER_SPEED_KMH = 22.0
TURNAROUND_MIN = 5.0


def extract_neighborhood(texts):
    tokens = []
    for t in texts:
        if not isinstance(t, str) or t.strip() in ("", "-", "OSM Otobüs Durağı"):
            continue
        m = re.search(r"([A-Za-zÇĞİÖŞÜçğıöşü0-9\s\.\-]+?\s+Mh\.)", t)
        if m:
            name = re.sub(r"\s+", " ", m.group(1)).replace("Mh.Mh.", "Mh.").strip()
            if len(name) >= 4:
                tokens.append(name)
        else:
            part = t.split(".")[0].strip()
            if len(part) >= 4 and not part.isdigit():
                tokens.append(part)
    return Counter(tokens).most_common(1)[0][0] if tokens else "Karma / Dış Bölge"


def minmax_norm(series, invert=False):
    s = series.astype(float).copy()
    mn, mx = s.min(), s.max()
    if math.isclose(mx, mn):
        return pd.Series(50.0, index=s.index)
    norm = (s - mn) / (mx - mn) * 100.0
    return 100.0 - norm if invert else norm


def dist_efficiency_score(dist_km):
    if 2.0 <= dist_km <= 7.0:
        return 100.0
    if 1.5 <= dist_km < 2.0:
        return 75.0 + (dist_km - 1.5) * 50.0
    if 7.0 < dist_km <= 14.0:
        return max(30.0, 100.0 - (dist_km - 7.0) * 10.0)
    return 25.0


def compute_pop(geom_utm, src, raster_crs):
    g_proj = gpd.GeoSeries([geom_utm], crs="EPSG:32636").to_crs(raster_crs).iloc[0]
    try:
        arr, _ = mask(src, [mapping(g_proj)], crop=True, filled=True, nodata=0)
        vals = arr[0]
        return float(vals[vals > 0].sum())
    except Exception:
        return 0.0


def main():
    stops = gpd.read_file(MERGED_STOPS_GPKG)
    stations = gpd.read_file(V5_GPKG, layer="rail_station")
    rail_lines = gpd.read_file(V5_GPKG, layer="rail_line")
    districts = gpd.read_file(V5_GPKG, layer="district")
    stop_route = gpd.read_file(V5_GPKG, layer="stop_route")
    bus_route = gpd.read_file(V5_GPKG, layer="bus_route")
    peak_df = pd.read_csv(PEAK_CSV)
    peak_df["route_code"] = peak_df["route_code"].astype(str).str.strip()

    for g in (stops, stations, rail_lines, districts):
        if g.crs is None or g.crs.to_epsg() != 32636:
            g.to_crs(epsg=32636, inplace=True)

    # Durak -> Hat -> Gerçek Sabah Zirve (07:00–09:00) sefer sayısı & süresi
    br_clean = bus_route.assign(
        route_token=bus_route["route_token"].astype(str).str.strip(),
        matched_route_code=bus_route["matched_route_code"].astype(str).str.strip(),
    )
    sr_m = (
        stop_route.assign(route_token=stop_route["route_token"].astype(str).str.strip())
        .merge(br_clean[["route_token", "matched_route_code"]], on="route_token", how="left")
        .merge(
            peak_df[["route_code", "weekday_trips_exact", "am_peak_0700_0900_trips", "duration_min"]],
            left_on="matched_route_code",
            right_on="route_code",
            how="left",
        )
    )
    stop_freq = sr_m.groupby("stop_id").agg(
        matched_routes=("route_code", lambda s: s.dropna().nunique()),
        am_peak_trips=("am_peak_0700_0900_trips", "sum"),
        weekday_trips=("weekday_trips_exact", "sum"),
        avg_duration_min=("duration_min", "mean"),
    ).reset_index()

    stops = stops.merge(stop_freq, on="stop_id", how="left")
    stops["matched_routes"] = stops["matched_routes"].fillna(0).astype(int)
    stops["am_peak_trips"] = stops["am_peak_trips"].fillna(np.nan)
    stops["weekday_trips"] = stops["weekday_trips"].fillna(np.nan)

    dist_map = districts.set_index("district_id")["name"].to_dict()
    st_info = stations.set_index("station_id")[["name", "line_code", "geometry"]].to_dict("index")
    stops["district_name"] = stops["district_id"].map(dist_map).fillna("Dış / Bilinmiyor")

    # 1.5 - 14 km arası tüm raylı sistem dışı duraklar (Yenikent artık dahil!)
    gap = stops[(stops["dist_to_station_m"] >= 1500) & (stops["dist_to_station_m"] <= 14000)].copy()
    gap["gx"] = (gap.geometry.x // GRID_SIZE_M).astype(int)
    gap["gy"] = (gap.geometry.y // GRID_SIZE_M).astype(int)
    gap["cell_id"] = gap["gx"].astype(str) + "_" + gap["gy"].astype(str)
    valid_cells = set(gap["cell_id"].value_counts()[lambda s: s >= 4].index)
    clustered = gap[gap["cell_id"].isin(valid_cells)].copy()
    print(f"Toplam durak: {len(stops)} | 1.5–14 km aday durak: {len(gap)} | 2×2 km hücre sayısı: {clustered['cell_id'].nunique()}")

    # WorldPop nüfus + metrikler
    records = []
    with rasterio.open(WORLDPOP_TIF) as src:
        r_crs = src.crs
        for cid, grp in clustered.groupby("cell_id"):
            gx_i, gy_i = int(grp["gx"].iloc[0]), int(grp["gy"].iloc[0])
            cell_poly = box(gx_i * GRID_SIZE_M, gy_i * GRID_SIZE_M, (gx_i + 1) * GRID_SIZE_M, (gy_i + 1) * GRID_SIZE_M)
            centroid = unary_union(grp.geometry.tolist()).centroid
            pop_val = compute_pop(cell_poly, src, r_crs)
            if pop_val < 5000:
                continue

            target_st_id = int(grp["nearest_station_id"].mode().iloc[0])
            target_st = st_info[target_st_id]
            target_geom = target_st["geometry"]
            straight_km = centroid.distance(target_geom) / 1000.0
            road_km = straight_km * ROAD_DETOUR_FACTOR
            one_way_min = (road_km / AVG_FEEDER_SPEED_KMH) * 60.0
            round_trip_min = one_way_min * 2.0 + TURNAROUND_MIN * 2.0

            d_name = grp["district_name"].mode().iloc[0]
            n_name = extract_neighborhood(grp["location_text"].tolist())
            osm_new = int((grp["source"] == "OSM_OVERPASS").sum())
            am_mean = grp["am_peak_trips"].dropna().mean()
            am_mean = float(am_mean) if pd.notna(am_mean) else 0.0
            dur_mean = grp["avg_duration_min"].dropna().mean()
            dur_mean = float(dur_mean) if pd.notna(dur_mean) else 0.0

            grp_routes = (
                sr_m[sr_m["stop_id"].isin(grp["stop_id"])]["route_code"]
                .dropna().value_counts().head(4).index.tolist()
            )

            records.append({
                "cell_id": cid,
                "district": d_name,
                "neighborhood": n_name,
                "corridor_label": f"{n_name} → {target_st['name']} ({target_st['line_code']})",
                "target_station": target_st["name"],
                "target_line": target_st["line_code"],
                "pop_worldpop": int(round(pop_val)),
                "stop_count": int(len(grp)),
                "osm_added_stops": osm_new,
                "avg_am_peak_0700_0900_trips": round(am_mean, 1),
                "avg_route_duration_min": round(dur_mean, 1),
                "straight_dist_km": round(straight_km, 2),
                "est_road_dist_km": round(road_km, 2),
                "est_one_way_min": round(one_way_min, 1),
                "est_round_trip_min": round(round_trip_min, 1),
                "sample_existing_routes": ", ".join(grp_routes),
                "origin_x": centroid.x,
                "origin_y": centroid.y,
                "dest_x": target_geom.x,
                "dest_y": target_geom.y,
            })

    cand = pd.DataFrame(records)
    cand["s_pop"] = minmax_norm(cand["pop_worldpop"])
    cand["s_gap"] = minmax_norm(cand["avg_am_peak_0700_0900_trips"], invert=True)
    cand["s_dur"] = minmax_norm(cand["avg_route_duration_min"])
    cand["s_dist"] = cand["straight_dist_km"].apply(dist_efficiency_score)
    cand["s_stops"] = minmax_norm(cand["stop_count"])

    # Gerçek sabah zirve sefer açığı ağırlığı %30, nüfus %30, uzun hat riski %20, mesafe %10, durak yoğunluğu %10
    cand["ring_priority_score"] = (
        0.30 * cand["s_pop"]
        + 0.30 * cand["s_gap"]
        + 0.20 * cand["s_dur"]
        + 0.10 * cand["s_dist"]
        + 0.10 * cand["s_stops"]
    ).round(1)

    cand = (
        cand.sort_values("ring_priority_score", ascending=False)
        .drop_duplicates(subset=["district", "neighborhood", "target_station"], keep="first")
        .reset_index(drop=True)
    )
    cand["rank"] = cand.index + 1

    cand["rec_headway_min"] = cand["pop_worldpop"].apply(lambda p: 15 if p >= 60000 else (20 if p >= 30000 else 25))
    cand["min_vehicles"] = cand.apply(lambda r: int(math.ceil(r["est_round_trip_min"] / r["rec_headway_min"])), axis=1)
    cand["rec_window"] = "Hafta içi 07:00–09:00 / 17:00–19:00"

    top20 = cand.head(20).copy()
    cols = [
        "rank", "corridor_label", "district", "ring_priority_score", "pop_worldpop",
        "stop_count", "osm_added_stops", "avg_am_peak_0700_0900_trips", "avg_route_duration_min",
        "straight_dist_km", "est_road_dist_km", "est_one_way_min", "est_round_trip_min",
        "rec_headway_min", "min_vehicles", "rec_window", "sample_existing_routes"
    ]
    top20[cols].to_csv(OUT_CSV, index=False, encoding="utf-8-sig")

    print("\n=== TOP 15 RİNG KORİDORU (v6.1: 9.325 Durak + Gerçek 07:00–09:00 Sefer Aralığı) ===")
    print(top20[[
        "rank", "corridor_label", "district", "ring_priority_score", "pop_worldpop",
        "stop_count", "osm_added_stops", "avg_am_peak_0700_0900_trips",
        "straight_dist_km", "est_one_way_min", "rec_headway_min", "min_vehicles"
    ]].head(15).to_string(index=False))

    # 300 DPI Grafik
    fig, axes = plt.subplots(1, 2, figsize=(15, 7.2), dpi=300)
    top12 = top20.head(12).iloc[::-1]
    colors = ["#c0392b" if s >= 65 else "#e67e22" if s >= 55 else "#2980b9" for s in top12["ring_priority_score"]]
    axes[0].barh(top12["corridor_label"], top12["ring_priority_score"], color=colors)
    axes[0].set_title("En Öncelikli 12 Ring Koridoru (v6.1)\n(9.325 Durak + Gerçek Sabah Zirve Açığı)", fontsize=11, fontweight="bold")
    axes[0].set_xlabel("Ring Öncelik Skoru (0–100)")
    axes[0].set_xlim(0, 100)
    for i, (_, r) in enumerate(top12.iterrows()):
        axes[0].text(r["ring_priority_score"] + 1.0, i, f"{r['ring_priority_score']:.1f}", va="center", fontsize=8.5)
    axes[0].grid(axis="x", linestyle="--", alpha=0.4)

    sc = axes[1].scatter(
        cand["avg_am_peak_0700_0900_trips"],
        cand["pop_worldpop"] / 1000.0,
        s=cand["stop_count"] * 3.8,
        c=cand["ring_priority_score"],
        cmap="RdYlBu_r",
        alpha=0.82,
        edgecolors="#2c3e50",
        linewidth=0.5,
    )
    for _, r in top20.head(8).iterrows():
        axes[1].annotate(
            f"#{int(r['rank'])} {r['neighborhood']}",
            (r["avg_am_peak_0700_0900_trips"], r["pop_worldpop"] / 1000.0),
            fontsize=7.5, xytext=(4, 4), textcoords="offset points",
        )
    axes[1].set_title("Nüfus vs. Gerçek Sabah Zirve Seferi (07:00–09:00)\n(Balon = toplam durak sayısı, EGO+OSM)", fontsize=11, fontweight="bold")
    axes[1].set_xlabel("Durak Başı Ortalama 07:00–09:00 Sefer Sayısı")
    axes[1].set_ylabel("Hücre WorldPop Nüfusu (Bin Kişi)")
    axes[1].grid(True, linestyle="--", alpha=0.4)
    fig.colorbar(sc, ax=axes[1], label="Ring Öncelik Skoru")

    fig.suptitle("Ankara Tampon/Besleyici Ring Analizi — v6.1 (OSM Overpass + EGO 665 Tarife)", fontsize=13, fontweight="bold", y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(OUT_PNG, dpi=300)
    plt.close()

    # Folium Harita
    m = folium.Map(location=[39.935, 32.80], zoom_start=11, tiles="CartoDB positron")
    fg_rail = folium.FeatureGroup(name="Raylı Sistem (M1–M4, A1)", show=True)
    lcol = {"M1": "#e74c3c", "M2": "#f39c12", "M3": "#2980b9", "M4": "#9b59b6", "A1": "#16a085"}
    for _, r in rail_lines.to_crs(epsg=4326).iterrows():
        lc = r.get("line_code", "M1")
        folium.GeoJson(
            r.geometry.__geo_interface__,
            style_function=lambda _, c=lcol.get(lc, "#34495e"): {"color": c, "weight": 4, "opacity": 0.85},
            tooltip=f"Raylı Hat: {lc}",
        ).add_to(fg_rail)
    for _, r in stations.to_crs(epsg=4326).iterrows():
        folium.CircleMarker(
            [r.geometry.y, r.geometry.x], radius=4, color="#111", weight=1,
            fill=True, fill_color=lcol.get(r["line_code"], "#2c3e50"), fill_opacity=0.95,
            tooltip=f"{r['name']} ({r['line_code']})",
        ).add_to(fg_rail)
    fg_rail.add_to(m)

    # Yeni eklenen OSM durakları (örnek katman)
    fg_osm = folium.FeatureGroup(name="OSM Overpass ile Eklenen Yeni Duraklar (2.368)", show=False)
    for _, r in stops[stops["source"] == "OSM_OVERPASS"].to_crs(epsg=4326).iterrows():
        folium.CircleMarker(
            [r.geometry.y, r.geometry.x], radius=2.2, color="#27ae60", fill=True,
            fill_color="#27ae60", fill_opacity=0.65,
            tooltip=f"OSM: {r['location_text']} ({r['stop_code']})",
        ).add_to(fg_osm)
    fg_osm.add_to(m)

    # Top 15 önerilen ring koridorları
    fg_rings = folium.FeatureGroup(name="Önerilen Ring Koridorları (Top 15 — v6.1)", show=True)
    top15 = top20.head(15).copy()
    t_lines = gpd.GeoDataFrame(
        top15,
        geometry=[LineString([(r["origin_x"], r["origin_y"]), (r["dest_x"], r["dest_y"])]) for _, r in top15.iterrows()],
        crs="EPSG:32636",
    ).to_crs(epsg=4326)
    t_pts = gpd.GeoDataFrame(
        top15, geometry=gpd.points_from_xy(top15["origin_x"], top15["origin_y"]), crs="EPSG:32636"
    ).to_crs(epsg=4326)

    for (_, lr), (_, pr) in zip(t_lines.iterrows(), t_pts.iterrows()):
        s = lr["ring_priority_score"]
        c = "#c0392b" if s >= 65 else "#e67e22" if s >= 55 else "#2980b9"
        popup = f"""<div style='font-family:Segoe UI,sans-serif;font-size:12px;min-width:250px;'>
          <b>#{int(lr['rank'])} — {lr['corridor_label']}</b><br>
          <span style='color:{c};font-weight:bold;'>Skor: {s:.1f} / 100</span><hr style='margin:4px 0;'>
          <b>İlçe:</b> {lr['district']}<br>
          <b>WorldPop Nüfusu:</b> {int(lr['pop_worldpop']):,}<br>
          <b>Durak Sayısı:</b> {int(lr['stop_count'])} (+{int(lr['osm_added_stops'])} yeni OSM)<br>
          <b>07:00–09:00 Durak Ort. Sefer:</b> {lr['avg_am_peak_0700_0900_trips']}<br>
          <b>Mevcut Ort. Hat Süresi:</b> {lr['avg_route_duration_min']} dk<br>
          <b>Mesafe (kuş uçuşu / yol):</b> {lr['straight_dist_km']} / {lr['est_road_dist_km']} km<br>
          <b>Tek Yön / Tur (tahm.):</b> {lr['est_one_way_min']} / {lr['est_round_trip_min']} dk<br>
          <b>Önerilen Plan:</b> {int(lr['rec_headway_min'])} dk aralık · Min. {int(lr['min_vehicles'])} araç<br>
          <b>Mevcut Hatlar:</b> {lr['sample_existing_routes']}
        </div>"""
        folium.PolyLine([(lat, lon) for lon, lat in lr.geometry.coords], color=c, weight=3.8, dash_array="8, 5",
                        opacity=0.9, popup=folium.Popup(popup, max_width=320),
                        tooltip=f"#{int(lr['rank'])} {lr['corridor_label']} ({s:.1f})").add_to(fg_rings)
        folium.CircleMarker([pr.geometry.y, pr.geometry.x], radius=max(6, min(13, math.sqrt(lr["pop_worldpop"]) / 28)),
                            color=c, weight=2, fill=True, fill_color=c, fill_opacity=0.65,
                            popup=folium.Popup(popup, max_width=320),
                            tooltip=f"#{int(lr['rank'])} {lr['neighborhood']}").add_to(fg_rings)
    fg_rings.add_to(m)

    # Yenikent Belediye -> OSB-Törekent (gerçek 572/504/573 sabah zirve verileriyle)
    osb_ll = stations[stations["name"].str.contains("OSB", case=False)].to_crs(epsg=4326).iloc[0]
    yk_pts = stops.to_crs(epsg=4326)
    yk_pts = yk_pts[(yk_pts.geometry.y.between(39.96, 40.06)) & (yk_pts.geometry.x.between(32.45, 32.60))]
    fg_yk = folium.FeatureGroup(name="Yenikent Belediye → OSB Metro (Referans + Gerçek Duraklar)", show=True)
    for _, r in yk_pts.iterrows():
        folium.CircleMarker([r.geometry.y, r.geometry.x], radius=2.5,
                            color="#111" if r["source"] == "EGO_V5" else "#27ae60",
                            fill=True, fill_opacity=0.7,
                            tooltip=f"Yenikent ({r['source']}): {r['location_text']}").add_to(fg_yk)
    folium.PolyLine(
        [[39.9978, 32.5175], [osb_ll.geometry.y, osb_ll.geometry.x]],
        color="#111111", weight=4.5, opacity=0.95,
        popup=folium.Popup(
            """<div style='font-family:Segoe UI,sans-serif;font-size:12px;min-width:260px;'>
            <b>Referans Öneri: Yenikent Belediye → OSB-Törekent Metro (M3)</b><hr style='margin:4px 0;'>
            <b>Önerilen Plan:</b> Hafta içi 07:00–08:30, 25 dk aralık<br>
            <b>Gerçek 572 Sabah Zirve (07:00–08:30):</b> Sadece <b>2 sefer</b> (07:40, 08:15 · 35 dk aralık · 90 dk dolaşımlı)<br>
            <b>Gerçek 573 (Ümitköy Metro):</b> Sadece <b>1 sefer</b> (07:05 · 140 dk)<br>
            <b>Gerçek 504 (Sıhhiye):</b> 7 sefer (15 dk aralık ama 135 dk yol)<br>
            <b>Yenikent Bölgesindeki Durak:</b> 265 (229 EGO v5 + 36 yeni OSM)
            </div>""", max_width=340),
        tooltip="Yenikent Belediye → OSB Metro (572 şu an 07:00–08:30'da sadece 2 sefer!)",
    ).add_to(fg_yk)
    fg_yk.add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)
    m.save(OUT_HTML)
    print(f"\nTamamlandı!\n  CSV: {OUT_CSV}\n  Harita: {OUT_HTML}\n  Grafik: {OUT_PNG}")


if __name__ == "__main__":
    main()
