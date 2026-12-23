"""
Ankara Toplu Taşıma - Ring (Besleyici / Tampon) Sefer Aday Alanları Analizi (v6)
=================================================================================
Veri Kaynağı: ankara-rail-transit-gis/v5_population/data/
  - ankara_rail_v5.gpkg (6.957 gerçek EGO durağı, 54 raylı istasyon, 665 EGO tarife,
    31.062 durak-hat eşleşmesi, 25 ilçe)
  - worldpop_ankara_2020_100m.tif (WorldPop 2020 Constrained 100 m nüfus, CC BY 4.0)

Çıktılar (v6_ring_analysis/):
  - ring_candidates_top20.csv        : En yüksek öncelikli 20 ring koridoru
  - long_loop_routes_for_ring.csv    : Tampon metro ringi gerektiren uzun süreli (>=85 dk) hatlar
  - ring_analysis_map.html           : Etkileşimli Folium haritası
  - ring_candidates_summary.png      : 300 DPI sunum grafiği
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
from folium.plugins import MarkerCluster

warnings.filterwarnings("ignore")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
V5_DATA = os.path.abspath(os.path.join(BASE_DIR, "..", "v5_population", "data"))
GPKG = os.path.join(V5_DATA, "ankara_rail_v5.gpkg")
WORLDPOP_TIF = os.path.join(V5_DATA, "worldpop_ankara_2020_100m.tif")

OUT_CSV_CORRIDORS = os.path.join(BASE_DIR, "ring_candidates_top20.csv")
OUT_CSV_LONG = os.path.join(BASE_DIR, "long_loop_routes_for_ring.csv")
OUT_HTML = os.path.join(BASE_DIR, "ring_analysis_map.html")
OUT_PNG = os.path.join(BASE_DIR, "ring_candidates_summary.png")

# Operasyonel varsayımlar (şeffaf ve ayarlanabilir)
ROAD_DETOUR_FACTOR = 1.30   # Kuş uçuşu -> tahmini karayolu mesafesi çarpanı
AVG_FEEDER_SPEED_KMH = 22.0 # Zirve saat içi besleyici/ring ortalama hızı (km/s)
TURNAROUND_MIN = 5.0        # Tek uçta bekleme/dönüş payı (dk)


def extract_neighborhood(texts):
    """Durak yer metinlerinden en sık geçen mahalle/bölge adını çıkarır."""
    tokens = []
    for t in texts:
        if not isinstance(t, str) or t.strip() in ("", "-"):
            continue
        m = re.search(r"([A-Za-zÇĞİÖŞÜçğıöşü0-9\s\.\-]+?\s+Mh\.)", t)
        if m:
            name = re.sub(r"\s+", " ", m.group(1)).strip()
            name = name.replace("Mh.Mh.", "Mh.").strip()
            if len(name) >= 4:
                tokens.append(name)
        else:
            part = t.split(".")[0].strip()
            if len(part) >= 4 and not part.isdigit():
                tokens.append(part)
    if not tokens:
        return "Karma Bölge"
    return Counter(tokens).most_common(1)[0][0]


def minmax_norm(series, invert=False):
    s = series.astype(float).copy()
    mn, mx = s.min(), s.max()
    if math.isclose(mx, mn):
        return pd.Series(50.0, index=s.index)
    norm = (s - mn) / (mx - mn) * 100.0
    return 100.0 - norm if invert else norm


def dist_efficiency_score(dist_km):
    """İdeal tampon/besleyici ring mesafesi: 2.0 - 6.5 km arası en verimli."""
    if 2.0 <= dist_km <= 6.5:
        return 100.0
    if 1.0 <= dist_km < 2.0:
        return 60.0 + (dist_km - 1.0) * 40.0
    if 6.5 < dist_km <= 12.0:
        return max(30.0, 100.0 - (dist_km - 6.5) * 12.7)
    return 25.0


def compute_union_population(geom_utm, src, raster_crs):
    """Verilen UTM geometrisi içindeki WorldPop piksel nüfus toplamını döndürür."""
    g_proj = gpd.GeoSeries([geom_utm], crs="EPSG:32636").to_crs(raster_crs).iloc[0]
    try:
        arr, _ = mask(src, [mapping(g_proj)], crop=True, filled=True, nodata=0)
        vals = arr[0]
        vals = vals[vals > 0]
        return float(vals.sum())
    except Exception:
        return 0.0


def main():
    print("1) v5 GeoPackage katmanları yükleniyor...")
    stops = gpd.read_file(GPKG, layer="bus_stop")
    stations = gpd.read_file(GPKG, layer="rail_station")
    rail_lines = gpd.read_file(GPKG, layer="rail_line")
    districts = gpd.read_file(GPKG, layer="district")
    stop_route = gpd.read_file(GPKG, layer="stop_route")
    bus_route = gpd.read_file(GPKG, layer="bus_route")
    ts = gpd.read_file(GPKG, layer="transit_schedule")

    # Tüm mekansal katmanların EPSG:32636 olduğundan emin ol
    for gdf in (stops, stations, rail_lines, districts):
        if gdf.crs is None or gdf.crs.to_epsg() != 32636:
            gdf.to_crs(epsg=32636, inplace=True)

    # 2) Durak bazlı gerçek sefer sıklığı ve ortalama hat süresi
    print("2) Durak-hat-tarife birleştirmesi yapılıyor...")
    ts_clean = ts.copy()
    ts_clean["route_code"] = ts_clean["route_code"].astype(str).str.strip()
    br_clean = bus_route.copy()
    br_clean["route_token"] = br_clean["route_token"].astype(str).str.strip()
    br_clean["matched_route_code"] = br_clean["matched_route_code"].astype(str).str.strip()

    sr_m = (
        stop_route.assign(route_token=stop_route["route_token"].astype(str).str.strip())
        .merge(br_clean[["route_token", "matched_route_code"]], on="route_token", how="left")
        .merge(
            ts_clean[["route_code", "weekday_trips", "duration_min", "stop_count"]],
            left_on="matched_route_code",
            right_on="route_code",
            how="left",
        )
    )

    stop_freq = sr_m.groupby("stop_id").agg(
        matched_routes=("route_code", lambda s: s.dropna().nunique()),
        weekday_trips=("weekday_trips", "sum"),
        avg_duration_min=("duration_min", "mean"),
        max_duration_min=("duration_min", "max"),
    ).reset_index()

    stops = stops.merge(stop_freq, on="stop_id", how="left")
    stops["matched_routes"] = stops["matched_routes"].fillna(0).astype(int)
    stops["weekday_trips"] = stops["weekday_trips"].fillna(0).astype(float)
    stops["avg_duration_min"] = stops["avg_duration_min"].fillna(0.0)
    stops["max_duration_min"] = stops["max_duration_min"].fillna(0.0)

    # İlçe adı ve en yakın istasyon bilgilerini ekle
    dist_map = districts.set_index("district_id")["name"].to_dict()
    st_info = stations.set_index("station_id")[["name", "line_code", "geometry"]].to_dict("index")
    stops["district_name"] = stops["district_id"].map(dist_map).fillna("Bilinmiyor")
    stops["nearest_station_name"] = stops["nearest_station_id"].map(lambda i: st_info.get(i, {}).get("name", "?"))
    stops["nearest_line_code"] = stops["nearest_station_id"].map(lambda i: st_info.get(i, {}).get("line_code", "?"))

    # 3) Uzun süreli (>= 85 dk) çevre/besleyici hatlar analizi (Yenikent dahil)
    print("3) Uzun süreli (dolaşımlı) EGO hatları analiz ediliyor...")
    long_routes = ts_clean[
        (ts_clean["service_mode"] == "BUS")
        & (ts_clean["duration_min"] >= 85)
        & (ts_clean["weekday_trips"] >= 5)
    ].copy()
    long_routes["is_metro_feeder"] = long_routes["route_name"].fillna("").str.upper().str.contains(
        "METRO|İSTASYON|ISTASYON|OSB|TÖREKENT|KORU|ÜMİTKÖY|BATIKENT|SİH|SIHHİYE", regex=True
    )
    long_routes["is_yenikent"] = long_routes["route_name"].fillna("").str.upper().str.contains("YENİKENT|YENIKENT")
    long_routes = long_routes.sort_values(
        ["is_yenikent", "duration_min", "weekday_trips"], ascending=[False, False, False]
    )
    long_routes[[
        "route_code", "route_name", "duration_min", "stop_count",
        "weekday_trips", "sat_trips", "sun_trips", "is_metro_feeder", "is_yenikent"
    ]].to_csv(OUT_CSV_LONG, index=False, encoding="utf-8-sig")
    print(f"   -> {len(long_routes)} uzun süreli hat kaydedildi ({long_routes['is_yenikent'].sum()} Yenikent hattı).")

    # 4) Raylı sistem dışı (1.5 km - 12 km) durakları 2 km x 2 km mekansal ızgaraya ayır
    # (DBSCAN zincirleme etkisini önler; her hücre gerçek bir mahalle/ring cebi olur)
    GRID_SIZE_M = 2000
    print(f"4) Raylı sisteme uzak duraklar (1.5–12 km) {GRID_SIZE_M/1000:.1f}x{GRID_SIZE_M/1000:.1f} km ızgaraya ayrılıyor...")
    gap = stops[(stops["dist_to_station_m"] >= 1500) & (stops["dist_to_station_m"] <= 12000)].copy()
    gap["gx"] = (gap.geometry.x // GRID_SIZE_M).astype(int)
    gap["gy"] = (gap.geometry.y // GRID_SIZE_M).astype(int)
    gap["cluster_id"] = gap["gx"].astype(str) + "_" + gap["gy"].astype(str)
    counts = gap["cluster_id"].value_counts()
    valid_cells = set(counts[counts >= 4].index)
    clustered = gap[gap["cluster_id"].isin(valid_cells)].copy()
    print(f"   -> {len(gap)} aday duraktan {clustered['cluster_id'].nunique()} mahalle ölçekli hücre oluşturuldu.")

    # Küme özetleri ve WorldPop 2020 nüfus hesabı
    print("5) WorldPop 2020 rasterından hücre nüfusları hesaplanıyor...")
    records = []
    with rasterio.open(WORLDPOP_TIF) as src:
        r_crs = src.crs
        for cid, grp in clustered.groupby("cluster_id"):
            gx_i = int(grp["gx"].iloc[0])
            gy_i = int(grp["gy"].iloc[0])
            cell_poly = box(gx_i * GRID_SIZE_M, gy_i * GRID_SIZE_M, (gx_i + 1) * GRID_SIZE_M, (gy_i + 1) * GRID_SIZE_M)
            centroid = unary_union(grp.geometry.tolist()).centroid
            pop_500m = compute_union_population(cell_poly, src, r_crs)

            # En sık eşleşen raylı sistem istasyonu
            target_st_id = int(grp["nearest_station_id"].mode().iloc[0])
            target_st = st_info[target_st_id]
            target_geom = target_st["geometry"]
            straight_km = centroid.distance(target_geom) / 1000.0
            road_km = straight_km * ROAD_DETOUR_FACTOR
            one_way_min = (road_km / AVG_FEEDER_SPEED_KMH) * 60.0
            round_trip_min = one_way_min * 2.0 + TURNAROUND_MIN * 2.0

            district_name = grp["district_name"].mode().iloc[0]
            neigh_name = extract_neighborhood(grp["location_text"].tolist())
            avg_weekday_trips = grp["weekday_trips"].mean()
            avg_dur = grp["avg_duration_min"].replace(0, np.nan).mean()
            avg_dur = float(avg_dur) if pd.notna(avg_dur) else 0.0

            # En çok geçen hat kodları
            grp_routes = (
                sr_m[sr_m["stop_id"].isin(grp["stop_id"])]["route_code"]
                .dropna()
                .value_counts()
                .head(4)
                .index.tolist()
            )

            records.append({
                "cluster_id": str(cid),
                "district": district_name,
                "neighborhood": neigh_name,
                "corridor_label": f"{neigh_name} → {target_st['name']} ({target_st['line_code']})",
                "target_station": target_st["name"],
                "target_line": target_st["line_code"],
                "stop_count": int(len(grp)),
                "pop_500m_worldpop": int(round(pop_500m)),
                "avg_weekday_trips_per_stop": round(float(avg_weekday_trips), 1),
                "avg_route_duration_min": round(avg_dur, 1),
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
    # Anlamlı yerleşim nüfusu filtresi (en az 5.000 kişi / 4 km²)
    cand = cand[cand["pop_500m_worldpop"] >= 5000].copy()

    # 6) Çok kriterli Ring Öncelik Skoru (0–100)
    cand["s_pop"] = minmax_norm(cand["pop_500m_worldpop"])
    cand["s_gap"] = minmax_norm(cand["avg_weekday_trips_per_stop"], invert=True)
    cand["s_dur"] = minmax_norm(cand["avg_route_duration_min"])
    cand["s_dist"] = cand["straight_dist_km"].apply(dist_efficiency_score)
    cand["s_stops"] = minmax_norm(cand["stop_count"])

    cand["ring_priority_score"] = (
        0.30 * cand["s_pop"]
        + 0.25 * cand["s_gap"]
        + 0.20 * cand["s_dur"]
        + 0.15 * cand["s_dist"]
        + 0.10 * cand["s_stops"]
    ).round(1)

    # Aynı mahalle adının birden fazla hücreden Top 20'yi doldurmaması için
    # her (district, neighborhood, target_station) için en yüksek skorlu hücreyi tut
    cand = (
        cand.sort_values("ring_priority_score", ascending=False)
        .drop_duplicates(subset=["district", "neighborhood", "target_station"], keep="first")
        .reset_index(drop=True)
    )
    cand["rank"] = cand.index + 1

    # Önerilen operasyon planı
    def recommend_headway(row):
        if row["pop_500m_worldpop"] >= 60000:
            return 15
        if row["pop_500m_worldpop"] >= 30000:
            return 20
        return 25

    cand["rec_headway_min"] = cand.apply(recommend_headway, axis=1)
    cand["rec_window"] = "Hafta içi 07:00–09:00 / 17:00–19:00"
    cand["min_vehicles_needed"] = cand.apply(
        lambda r: int(math.ceil(r["est_round_trip_min"] / r["rec_headway_min"])), axis=1
    )

    top20 = cand.head(20).copy()
    export_cols = [
        "rank", "corridor_label", "district", "neighborhood", "target_station", "target_line",
        "ring_priority_score", "pop_500m_worldpop", "stop_count",
        "avg_weekday_trips_per_stop", "avg_route_duration_min",
        "straight_dist_km", "est_road_dist_km", "est_one_way_min", "est_round_trip_min",
        "rec_headway_min", "min_vehicles_needed", "rec_window", "sample_existing_routes"
    ]
    top20[export_cols].to_csv(OUT_CSV_CORRIDORS, index=False, encoding="utf-8-sig")

    print("\n=== TOP 15 RİNG SEFER ADAY KORİDORU ===")
    print(top20[[
        "rank", "corridor_label", "district", "ring_priority_score",
        "pop_500m_worldpop", "avg_weekday_trips_per_stop",
        "straight_dist_km", "est_one_way_min", "rec_headway_min", "min_vehicles_needed"
    ]].head(15).to_string(index=False))

    # 7) 300 DPI Sunum Grafiği
    print("\n6) Özet grafik oluşturuluyor...")
    fig, axes = plt.subplots(1, 2, figsize=(15, 7), dpi=300)
    top12 = top20.head(12).iloc[::-1]

    colors = ["#c0392b" if r >= 65 else "#e67e22" if r >= 55 else "#2980b9" for r in top12["ring_priority_score"]]
    axes[0].barh(top12["corridor_label"], top12["ring_priority_score"], color=colors)
    axes[0].set_title("En Yüksek Öncelikli 12 Ring Sefer Koridoru\n(Ring Öncelik Skoru, 0–100)", fontsize=11, fontweight="bold")
    axes[0].set_xlabel("Öncelik Skoru")
    axes[0].set_xlim(0, 100)
    for i, (_, r) in enumerate(top12.iterrows()):
        axes[0].text(r["ring_priority_score"] + 1.2, i, f"{r['ring_priority_score']:.1f}", va="center", fontsize=8.5)
    axes[0].grid(axis="x", linestyle="--", alpha=0.4)

    sc = axes[1].scatter(
        cand["avg_weekday_trips_per_stop"],
        cand["pop_500m_worldpop"] / 1000.0,
        s=cand["stop_count"] * 4.5,
        c=cand["ring_priority_score"],
        cmap="RdYlBu_r",
        alpha=0.8,
        edgecolors="#2c3e50",
        linewidth=0.5,
    )
    for _, r in top20.head(8).iterrows():
        axes[1].annotate(
            f"#{int(r['rank'])} {r['neighborhood']}",
            (r["avg_weekday_trips_per_stop"], r["pop_500m_worldpop"] / 1000.0),
            fontsize=7.5,
            xytext=(4, 4),
            textcoords="offset points",
        )
    axes[1].set_title("Talep (Nüfus) vs. Mevcut Sefer Sıklığı\n(Balon boyutu = Küme durak sayısı)", fontsize=11, fontweight="bold")
    axes[1].set_xlabel("Durak Başı Ortalama Hafta İçi Sefer Sayısı")
    axes[1].set_ylabel("500 m WorldPop Nüfusu (Bin Kişi)")
    axes[1].grid(True, linestyle="--", alpha=0.4)
    cbar = fig.colorbar(sc, ax=axes[1])
    cbar.set_label("Ring Öncelik Skoru")

    fig.suptitle("Ankara Toplu Taşıma — Veri Odaklı Tampon/Besleyici Ring Analizi (v6, WorldPop + EGO)", fontsize=13, fontweight="bold", y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(OUT_PNG, dpi=300)
    plt.close()

    # 8) Etkileşimli Folium Haritası
    print("7) Etkileşimli Folium haritası oluşturuluyor...")
    m = folium.Map(location=[39.925, 32.83], zoom_start=11, tiles="CartoDB positron")

    # Raylı hatlar katmanı
    fg_rail = folium.FeatureGroup(name="Mevcut Raylı Sistem (M1–M4, A1)", show=True)
    line_colors = {"M1": "#e74c3c", "M2": "#f39c12", "M3": "#2980b9", "M4": "#9b59b6", "A1": "#16a085"}
    rl_wgs = rail_lines.to_crs(epsg=4326)
    for _, row in rl_wgs.iterrows():
        lc = row.get("line_code", "M1")
        folium.GeoJson(
            row.geometry.__geo_interface__,
            style_function=lambda _, col=line_colors.get(lc, "#34495e"): {"color": col, "weight": 4, "opacity": 0.85},
            tooltip=f"Raylı Hat: {lc}",
        ).add_to(fg_rail)

    st_wgs = stations.to_crs(epsg=4326)
    for _, row in st_wgs.iterrows():
        folium.CircleMarker(
            location=[row.geometry.y, row.geometry.x],
            radius=4.5,
            color="#1a252f",
            weight=1,
            fill=True,
            fill_color=line_colors.get(row["line_code"], "#2c3e50"),
            fill_opacity=0.95,
            tooltip=f"{row['name']} ({row['line_code']})",
        ).add_to(fg_rail)
    fg_rail.add_to(m)

    # Önerilen Top 15 Ring Koridoru katmanı
    fg_rings = folium.FeatureGroup(name="Önerilen Ring Koridorları (Top 15)", show=True)
    top15_lines = gpd.GeoDataFrame(
        top20.head(15).copy(),
        geometry=[
            LineString([(r["origin_x"], r["origin_y"]), (r["dest_x"], r["dest_y"])])
            for _, r in top20.head(15).iterrows()
        ],
        crs="EPSG:32636",
    ).to_crs(epsg=4326)

    top15_origins = gpd.GeoDataFrame(
        top20.head(15).copy(),
        geometry=gpd.points_from_xy(top20.head(15)["origin_x"], top20.head(15)["origin_y"]),
        crs="EPSG:32636",
    ).to_crs(epsg=4326)

    for (_, line_row), (_, pt_row) in zip(top15_lines.iterrows(), top15_origins.iterrows()):
        score = line_row["ring_priority_score"]
        col = "#c0392b" if score >= 65 else "#e67e22" if score >= 55 else "#2980b9"
        coords_ll = [(lat, lon) for lon, lat in line_row.geometry.coords]
        popup_html = f"""
        <div style='font-family:Segoe UI,sans-serif;font-size:12px;min-width:240px;'>
          <b>#{int(line_row['rank'])} — {line_row['corridor_label']}</b><br>
          <span style='color:{col};font-weight:bold;'>Ring Öncelik Skoru: {score:.1f} / 100</span><hr style='margin:4px 0;'>
          <b>İlçe:</b> {line_row['district']}<br>
          <b>500 m WorldPop Nüfusu:</b> {int(line_row['pop_500m_worldpop']):,}<br>
          <b>Küme Durak Sayısı:</b> {int(line_row['stop_count'])}<br>
          <b>Mevcut Sefer (durak ort.):</b> {line_row['avg_weekday_trips_per_stop']} / gün<br>
          <b>Mevcut Ort. Hat Süresi:</b> {line_row['avg_route_duration_min']} dk<br>
          <b>Mesafe (kuş uçuşu / yol tahm.):</b> {line_row['straight_dist_km']} / {line_row['est_road_dist_km']} km<br>
          <b>Tahmini Tek Yön / Tur:</b> {line_row['est_one_way_min']} / {line_row['est_round_trip_min']} dk<br>
          <b>Önerilen Sıklık:</b> {int(line_row['rec_headway_min'])} dk (Min. {int(line_row['min_vehicles_needed'])} araç)<br>
          <b>Saat Aralığı:</b> {line_row['rec_window']}<br>
          <b>Mevcut Örnek Hatlar:</b> {line_row['sample_existing_routes']}
        </div>
        """
        folium.PolyLine(
            locations=coords_ll,
            color=col,
            weight=3.8,
            dash_array="8, 6",
            opacity=0.9,
            popup=folium.Popup(popup_html, max_width=320),
            tooltip=f"#{int(line_row['rank'])} {line_row['corridor_label']} (Skor: {score:.1f})",
        ).add_to(fg_rings)

        folium.CircleMarker(
            location=[pt_row.geometry.y, pt_row.geometry.x],
            radius=max(6, min(14, math.sqrt(line_row["pop_500m_worldpop"]) / 28)),
            color=col,
            weight=2,
            fill=True,
            fill_color=col,
            fill_opacity=0.65,
            popup=folium.Popup(popup_html, max_width=320),
            tooltip=f"Ring #{int(line_row['rank'])}: {line_row['neighborhood']} ({int(line_row['pop_500m_worldpop']):,} kişi)",
        ).add_to(fg_rings)
    fg_rings.add_to(m)

    # Yenikent Belediye -> OSB-Törekent Referans Senaryo (kullanıcının önerisi)
    # Not: v5 bus_stops.gpkg Yenikent dış mahalle duraklarını içermediğinden
    # Yenikent Belediye yaklaşık koordinatı (39.9978, 32.5175) referans olarak işaretlenmiştir.
    osb_row = stations[stations["name"].str.contains("OSB", case=False)].to_crs(epsg=4326).iloc[0]
    yenikent_ll = [39.9978, 32.5175]
    osb_ll = [osb_row.geometry.y, osb_row.geometry.x]
    fg_yk = folium.FeatureGroup(name="Referans Senaryo: Yenikent Belediye → OSB Metro", show=True)
    folium.PolyLine(
        locations=[yenikent_ll, osb_ll],
        color="#111111",
        weight=4.5,
        opacity=0.95,
        popup=folium.Popup(
            """<div style='font-family:Segoe UI,sans-serif;font-size:12px;min-width:240px;'>
            <b>Referans Öneri: Yenikent Belediye → OSB-Törekent Metro (M3)</b><hr style='margin:4px 0;'>
            <b>Önerilen Plan:</b> Hafta içi 07:00–08:30, 25 dk aralık<br>
            <b>Mevcut Direkt Metro Beslemesi:</b> 572 (90 dk dolaşımlı, 26 sefer/gün)<br>
            <b>Diğer Uzun Yenikent Hatları:</b> 504 (135 dk), 557 (130 dk), 573 (140 dk), 577 (120 dk)<br>
            <i>Not: v5 bus_stops.gpkg dış mahalle Yenikent duraklarını içermediği için yaklaşık belediye merkezi konumuyla gösterilmiştir.</i>
            </div>""",
            max_width=320,
        ),
        tooltip="Referans Öneri: Yenikent Belediye → OSB Metro (07:00–08:30, 25 dk)",
    ).add_to(fg_yk)
    folium.Marker(
        location=yenikent_ll,
        icon=folium.Icon(color="black", icon="bus", prefix="fa"),
        tooltip="Yenikent Belediye (Referans Başlangıç)",
    ).add_to(fg_yk)
    fg_yk.add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)
    m.save(OUT_HTML)
    print(f"\nTamamlandı!\n  CSV (Top 20): {OUT_CSV_CORRIDORS}\n  CSV (Uzun hatlar): {OUT_CSV_LONG}\n  Harita: {OUT_HTML}\n  Grafik: {OUT_PNG}")


if __name__ == "__main__":
    main()
