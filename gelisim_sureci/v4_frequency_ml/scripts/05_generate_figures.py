"""
v4 Figures Generator - Produces 5 publication-ready 300 DPI figures in v4_frequency_ml/figures/.

  fig1_sdg_catchment_map.png  (25 districts, OSM rail lines, 1,000 m buffers, Mamak gap callout)
  fig2_q4_v3_vs_v4.png        (fair A1 Ankaray recovery: v3 vs v4 scores & rank gains)
  fig3_elevation_relief.png   (top 12 stations by real EGO elev_relief_m; Kuyubaşı no-elevator flagged)
  fig4_kmeans_clusters.png    (spatial map + standardized archetype profile)
  fig5_2024_seasonality.png   (official 2024 monthly mode totals & seasonality indices, Apr/May noted)
"""
import os
import warnings

warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.lines import Line2D
from sklearn.preprocessing import StandardScaler

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GPKG = os.path.join(BASE, "data", "ankara_rail_v4.gpkg")
CLUSTERS_CSV = os.path.join(BASE, "data", "station_clusters.csv")
FIG_DIR = os.path.join(BASE, "figures")
os.makedirs(FIG_DIR, exist_ok=True)

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#cbd5e1",
    "axes.linewidth": 0.8,
    "figure.facecolor": "#ffffff",
    "axes.facecolor": "#f8fafc",
})

LINE_COLORS = {"M1": "#dc2626", "M2": "#ea580c", "M3": "#2563eb", "M4": "#7c3aed", "A1": "#16a34a"}
ARCH_COLORS = {
    "Mega Transfer Hub": "#dc2626",
    "High-Freq Feeder Hub": "#f59e0b",
    "Steep-Terrain Feeder": "#7c3aed",
    "Standard / Suburban": "#0ea5e9",
}


def fig1_sdg_catchment():
    districts = gpd.read_file(GPKG, layer="district")
    lines = gpd.read_file(GPKG, layer="rail_line")
    stations = gpd.read_file(GPKG, layer="rail_station")
    buf1k = gpd.read_file(GPKG, layer="station_catchment_1000m")

    # Zoom to urban core extent covering all rail + Mamak
    urban = districts[districts["name"].isin([
        "Çankaya", "Yenimahalle", "Keçiören", "Etimesgut", "Altındağ", "Sincan", "Mamak", "Pursaklar", "Gölbaşı"
    ])]
    xmin, ymin, xmax, ymax = urban.total_bounds
    pad_x, pad_y = 6000, 6000

    fig, (ax_main, ax_ins) = plt.subplots(1, 2, figsize=(13, 6.2), gridspec_kw={"width_ratios": [1.55, 1]})

    # Main urban map
    districts.plot(ax=ax_main, color="#f1f5f9", edgecolor="#94a3b8", linewidth=0.7, zorder=1)
    mamak = districts[districts["name"] == "Mamak"]
    mamak.plot(ax=ax_main, color="#fee2e2", edgecolor="#b91c1c", linewidth=1.6, hatch="///", alpha=0.85, zorder=2)
    buf1k.dissolve().plot(ax=ax_main, color="#38bdf8", alpha=0.38, edgecolor="#0284c7", linewidth=0.7, zorder=3)
    for _, row in lines.iterrows():
        gpd.GeoSeries([row.geometry]).plot(ax=ax_main, color=LINE_COLORS.get(row["line_code"], "#334155"), linewidth=2.2, zorder=4)
    stations.plot(ax=ax_main, color="#0f172a", markersize=18, edgecolor="white", linewidth=0.5, zorder=5)

    xmin_m, xmax_m = 458000, 508000
    ymin_m, ymax_m = 4408000, 4438000
    ax_main.set_xlim(xmin_m, xmax_m)
    ax_main.set_ylim(ymin_m, ymax_m)
    ax_main.set_title("Urban Rail 1,000 m Catchments & Mamak Equity Gap", fontsize=12, fontweight="bold", pad=12)
    ax_main.set_xlabel("Easting (m, EPSG:32636)", fontsize=9)
    ax_main.set_ylabel("Northing (m, EPSG:32636)", fontsize=9)
    ax_main.tick_params(labelsize=8)

    # Annotate districts only if inside zoomed map bounds (with padding so no clipping or legend overlap)
    pad = 2200
    for name, offset in [("Çankaya", (1000, -1800)), ("Yenimahalle", (-3000, 2000)), ("Keçiören", (-1000, 1200)),
                         ("Etimesgut", (2500, 9500)), ("Sincan", (1500, 1500)), ("Altındağ", (1500, 1200))]:
        r = districts[districts["name"] == name]
        if len(r):
            c = r.geometry.centroid.iloc[0]
            tx = min(max(c.x + offset[0], xmin_m + pad), xmax_m - pad)
            ty = min(max(c.y + offset[1], ymin_m + pad), ymax_m - pad)
            if xmin_m <= c.x <= xmax_m and ymin_m <= c.y <= ymax_m:
                ax_main.text(tx, ty, name, fontsize=8, fontweight="bold", color="#334155",
                             ha="center", va="center", clip_on=True,
                             bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.80))
    mc = mamak.geometry.centroid.iloc[0]
    ax_main.annotate("MAMAK\n682,279 pop. | 0 stations\n0.31% spillover (1.08 km²)\n98.4% bus stops > 1 km",
                     xy=(492000, 4419500), xytext=(499000, 4412500),
                     fontsize=7.6, fontweight="bold", color="#7f1d1d", ha="center",
                     bbox=dict(boxstyle="round,pad=0.35", fc="#fef2f2", ec="#b91c1c", lw=1.1),
                     arrowprops=dict(arrowstyle="->", color="#b91c1c", lw=1.2))

    # Legend
    handles = [
        mpatches.Patch(fc="#38bdf8", alpha=0.45, ec="#0284c7", label="1,000 m rail buffer (SDG 11.2.1)"),
        mpatches.Patch(fc="#fee2e2", ec="#b91c1c", hatch="///", label="Mamak (0 stations inside)"),
    ] + [Line2D([0], [0], color=c, lw=2.5, label=f"Line {k}") for k, c in LINE_COLORS.items()]
    ax_main.legend(handles=handles, loc="lower left", fontsize=7.5, frameon=True, facecolor="white", framealpha=0.92)

    # Right inset: full 25 districts overview
    districts.plot(ax=ax_ins, color="#e2e8f0", edgecolor="#64748b", linewidth=0.5)
    mamak.plot(ax=ax_ins, color="#fca5a5", edgecolor="#b91c1c", linewidth=0.9)
    buf1k.dissolve().plot(ax=ax_ins, color="#0284c7", alpha=0.6)
    rect = mpatches.Rectangle((458000, 4408000), 50000, 30000, fill=False, ec="#0f172a", lw=1.4, ls="--")
    ax_ins.add_patch(rect)
    ax_ins.set_title("All 25 Ankara Districts (Overview)", fontsize=11, fontweight="bold", pad=10)
    ax_ins.set_xticks([]); ax_ins.set_yticks([])
    ax_ins.text(0.5, -0.04, "Sources: OSM (ODbL 1.0) & Official EGO Baseline (Sep/Oct 2024)",
                transform=ax_ins.transAxes, ha="center", fontsize=7.5, color="#475569")

    fig.suptitle("Figure 1 — UN SDG 11.2.1 Rail Catchment Coverage (Ankara, EPSG:32636)", fontsize=13.5, fontweight="bold", y=0.98)
    fig.tight_layout(rect=[0, 0.02, 1, 0.94])
    fig.savefig(os.path.join(FIG_DIR, "fig1_sdg_catchment_map.png"), dpi=300)
    plt.close(fig)


def fig2_q4_v3_vs_v4():
    st = gpd.read_file(GPKG, layer="rail_station")
    st["label"] = st["name"].str.replace("15 Temmuz Kızılay Millî İrade", "Kızılay") + " (" + st["line_code"] + ")"
    top = st.sort_values("priority_score_v4", ascending=False).head(15).iloc[::-1]

    fig, ax = plt.subplots(figsize=(10.5, 6.4))
    y = np.arange(len(top))
    h = 0.36
    ax.barh(y - h / 2, top["priority_score_v3"], h, color="#94a3b8", label="v3 score (A1 trips NULL → omitted)")
    colors_v4 = ["#16a34a" if lc == "A1" else "#2563eb" for lc in top["line_code"]]
    ax.barh(y + h / 2, top["priority_score_v4"], h, color=colors_v4, label="v4 score (A1 EGO timetable proxy)")

    for i, (_, r) in enumerate(top.iterrows()):
        delta = r["priority_score_v4"] - r["priority_score_v3"]
        if delta > 0.01:
            ax.text(r["priority_score_v4"] + 0.9, i + h / 2, f"+{delta:.1f}  (A1 recovered)", va="center",
                    fontsize=7.8, fontweight="bold", color="#15803d")
        else:
            ax.text(r["priority_score_v4"] + 0.9, i + h / 2, f"{r['priority_score_v4']:.1f}", va="center",
                    fontsize=7.4, color="#1e3a8a")

    ax.axvline(50, color="#dc2626", ls="--", lw=1, alpha=0.7)
    ax.axvline(30, color="#d97706", ls="--", lw=1, alpha=0.7)
    ax.text(50.5, -0.55, "CRITICAL ≥ 50", fontsize=7.5, color="#dc2626", fontweight="bold")
    ax.text(30.5, -0.55, "HIGH ≥ 30", fontsize=7.5, color="#d97706", fontweight="bold")

    ax.set_yticks(y)
    ax.set_yticklabels(top["label"], fontsize=8.8)
    ax.set_xlim(0, 86)
    ax.set_xlabel("Capacity Priority Score (0–100)", fontsize=10)
    ax.set_title("Figure 2 — Q4 Capacity Prioritization: v3 vs v4 (Fair A1 Ankaray Recovery)", fontsize=12.5, fontweight="bold", pad=12)
    legend_handles = [
        mpatches.Patch(color="#94a3b8", label="v3 score (A1 pax/trip NULL)"),
        mpatches.Patch(color="#2563eb", label="v4 score (Metro M1–M4, EGO official)"),
        mpatches.Patch(color="#16a34a", label="v4 score (Ankaray A1, timetable proxy)"),
    ]
    ax.legend(handles=legend_handles, loc="lower right", fontsize=8.5, frameon=True, facecolor="white")
    ax.grid(axis="x", linestyle=":", alpha=0.5)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG_DIR, "fig2_q4_v3_vs_v4.png"), dpi=300)
    plt.close(fig)


def fig3_elevation_relief():
    st = gpd.read_file(GPKG, layer="rail_station")
    bs = gpd.read_file(GPKG, layer="bus_stop")
    bs_e = bs.dropna(subset=["elevation_m"])

    rows = []
    for _, s in st.iterrows():
        near = bs_e[bs_e.geometry.distance(s.geometry) <= 500]
        if len(near):
            rows.append({
                "label": f"{s['name']} ({s['line_code']})",
                "min_m": near["elevation_m"].min(),
                "max_m": near["elevation_m"].max(),
                "relief": near["elevation_m"].max() - near["elevation_m"].min(),
                "has_elevator": bool(s["has_elevator"]),
            })
    df = pd.DataFrame(rows).sort_values("relief", ascending=False).head(12).iloc[::-1]

    fig, ax = plt.subplots(figsize=(10, 5.8))
    y = np.arange(len(df))
    colors = ["#dc2626" if not e else "#0284c7" for e in df["has_elevator"]]
    ax.barh(y, df["relief"], color=colors, height=0.62, edgecolor="white")
    for i, (_, r) in enumerate(df.iterrows()):
        tag = f"  {r['relief']:.0f} m  ({r['min_m']:.0f}–{r['max_m']:.0f} m)"
        if not r["has_elevator"]:
            tag += "  ⚠ NO ELEVATOR"
        ax.text(r["relief"] + 0.4, i, tag, va="center", fontsize=8,
                fontweight="bold" if not r["has_elevator"] else "normal",
                color="#b91c1c" if not r["has_elevator"] else "#1e293b")

    ax.set_yticks(y)
    ax.set_yticklabels(df["label"], fontsize=9)
    ax.set_xlim(0, 80)
    ax.set_xlabel("Elevation Relief Within 500 m (max − min EGO bus stop elevation, m)", fontsize=9.5)
    ax.set_title("Figure 3 — Q5 Elevation-Aware Feeder Access (Top 12 Stations by Relief)", fontsize=12.5, fontweight="bold", pad=12)
    handles = [
        mpatches.Patch(color="#0284c7", label="Station has elevator"),
        mpatches.Patch(color="#dc2626", label="No elevator (high Law 5378 barrier risk)"),
    ]
    ax.legend(handles=handles, loc="lower right", fontsize=8.5, frameon=True, facecolor="white")
    ax.grid(axis="x", linestyle=":", alpha=0.5)
    fig.text(0.5, 0.01, "Note: Point-based EGO bus-stop elevation relief (yukseklik) ≠ continuous DEM slope.", ha="center", fontsize=7.6, color="#64748b")
    fig.tight_layout(rect=[0, 0.03, 1, 1])
    fig.savefig(os.path.join(FIG_DIR, "fig3_elevation_relief.png"), dpi=300)
    plt.close(fig)


def fig4_kmeans_clusters():
    districts = gpd.read_file(GPKG, layer="district")
    lines = gpd.read_file(GPKG, layer="rail_line")
    cl = gpd.read_file(GPKG, layer="station_clusters")

    feats = ["avg_daily_pax", "bus_stops_500m", "bus_routes_500m", "weekday_feeder_trips", "elev_relief_m", "priority_score"]
    f_labels = ["Daily\nPax", "Bus Stops\n(500m)", "Bus Routes\n(500m)", "Weekday\nTrips", "Elev.\nRelief (m)", "Priority\nScore"]
    scaler = StandardScaler()
    z = pd.DataFrame(scaler.fit_transform(cl[feats].fillna(0)), columns=feats)
    z["archetype"] = cl["archetype"].values
    prof = z.groupby("archetype")[feats].mean()

    fig, (ax_map, ax_bar) = plt.subplots(1, 2, figsize=(13.2, 5.8), gridspec_kw={"width_ratios": [1.15, 1]})

    districts.plot(ax=ax_map, color="#f1f5f9", edgecolor="#cbd5e1", linewidth=0.6)
    lines.plot(ax=ax_map, color="#94a3b8", linewidth=1.3, alpha=0.75)
    for arch, col in ARCH_COLORS.items():
        sub = cl[cl["archetype"] == arch]
        if len(sub):
            sub.plot(ax=ax_map, color=col, markersize=48 if arch == "Mega Transfer Hub" else 30,
                     edgecolor="white", linewidth=0.6, label=f"{arch} (n={len(sub)})", zorder=4)
    ax_map.set_xlim(460000, 496000)
    ax_map.set_ylim(4411000, 4432000)
    ax_map.set_title("Spatial Distribution of Station Archetypes", fontsize=11.5, fontweight="bold")
    ax_map.set_xlabel("Easting (m, EPSG:32636)", fontsize=8.5)
    ax_map.set_ylabel("Northing (m, EPSG:32636)", fontsize=8.5)
    ax_map.tick_params(labelsize=7.5)
    ax_map.legend(loc="lower left", fontsize=7.8, frameon=True, facecolor="white")

    # Right: grouped bar of standardized centroids
    x = np.arange(len(feats))
    w = 0.19
    archs = [a for a in ARCH_COLORS if a in prof.index]
    for i, arch in enumerate(archs):
        ax_bar.bar(x + (i - 1.5) * w, prof.loc[arch].values, w, color=ARCH_COLORS[arch], label=arch)
    ax_bar.axhline(0, color="#334155", lw=0.8)
    ax_bar.set_xticks(x)
    ax_bar.set_xticklabels(f_labels, fontsize=8)
    ax_bar.set_ylabel("Standardized Mean (z-score)", fontsize=9)
    ax_bar.set_title("Cluster Centroid Profiles (Standardized)", fontsize=11.5, fontweight="bold")
    ax_bar.grid(axis="y", linestyle=":", alpha=0.5)
    ax_bar.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=2, fontsize=7.8,
                  frameon=True, facecolor="white", edgecolor="#cbd5e1")

    fig.suptitle("Figure 4 — AI/ML K-Means (k=4, seed=352) Ankara Rail Station Typology", fontsize=13.5, fontweight="bold", y=0.98)
    fig.tight_layout(rect=[0, 0.06, 1, 0.93])
    fig.savefig(os.path.join(FIG_DIR, "fig4_kmeans_clusters.png"), dpi=300)
    plt.close(fig)


def fig5_2024_seasonality():
    import sqlite3
    con = sqlite3.connect(GPKG)
    df = pd.read_sql("SELECT obs_month, mode_group, total_monthly_pax FROM monthly_mode_ridership WHERE total_monthly_pax IS NOT NULL", con)
    con.close()
    piv = df.groupby(["obs_month", "mode_group"])["total_monthly_pax"].sum().unstack(fill_value=0)
    months = pd.to_datetime(piv.index)
    labels = [m.strftime("%b") for m in months]
    days = np.array([m.days_in_month for m in months])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))

    x = np.arange(len(labels))
    for grp, col, lbl in [
        ("BUS_EGO", "#0284c7", "EGO Bus"),
        ("METRO", "#dc2626", "Metro (M1–M4)"),
        ("ANKARAY", "#16a34a", "Ankaray (A1)"),
        ("PRIVATE_BUS", "#f59e0b", "ÖTA / ÖHA"),
        ("SUBURBAN_RAIL", "#7c3aed", "TCDD Başkentray"),
    ]:
        if grp in piv.columns:
            ax1.plot(x, piv[grp].values / 1e6, marker="o", lw=2, color=col, label=lbl)
    ax1.set_xticks(x); ax1.set_xticklabels(labels, fontsize=8.5)
    ax1.set_ylabel("Monthly Passengers (millions)", fontsize=9.5)
    ax1.set_title("Official 2024 Monthly Ridership by Mode", fontsize=11.5, fontweight="bold")
    ax1.grid(True, linestyle=":", alpha=0.5)
    ax1.set_ylim(0, ax1.get_ylim()[1] * 1.10)
    ax1.legend(loc="upper right", fontsize=7.8, frameon=True, facecolor="white")
    # Highlight Apr & May anomalies clearly away from plotted data markers
    if "Apr" in labels:
        ai = labels.index("Apr")
        ax1.axvspan(ai - 0.35, ai + 0.35, color="#fecaca", alpha=0.45, zorder=0)
        ax1.text(ai, ax1.get_ylim()[1] * 0.90, "Apr\nanomaly", ha="center", va="center", fontsize=6.8, color="#991b1b")
    if "May" in labels:
        mi = labels.index("May")
        ax1.axvspan(mi - 0.35, mi + 0.35, color="#fed7aa", alpha=0.35, zorder=0)
        ax1.text(mi, 15.2, "May\nlow rail", ha="center", va="center", fontsize=6.8, color="#9a3412",
                 bbox=dict(boxstyle="round,pad=0.18", fc="#fff7ed", ec="#fdba74", lw=0.7, alpha=0.92))

    # Right: daily-average seasonality index (excl. Apr anomaly visually noted)
    sep_i = labels.index("Sep")
    nov_i = labels.index("Nov")
    metro_d = piv["METRO"].values / days
    ank_d = piv["ANKARAY"].values / days
    metro_base = (metro_d[sep_i] + metro_d[nov_i]) / 2.0
    ank_base = ank_d[sep_i]
    ax2.bar(x - 0.18, metro_d / metro_base, 0.36, color="#dc2626", alpha=0.88, label="Metro (vs Sep/Nov midpoint)")
    ax2.bar(x + 0.18, ank_d / ank_base, 0.36, color="#16a34a", alpha=0.88, label="Ankaray (vs Sep 2024)")
    ax2.axhline(1.0, color="#334155", ls="--", lw=1)
    ax2.set_xticks(x); ax2.set_xticklabels(labels, fontsize=8.5)
    ax2.set_ylim(0, 1.52)
    ax2.set_ylabel("Daily-Average Seasonality Index (baseline = 1.00)", fontsize=9.5)
    ax2.set_title("Rail Seasonality Index (11/12 Official Files)", fontsize=11.5, fontweight="bold")
    ax2.grid(axis="y", linestyle=":", alpha=0.5)
    ax2.legend(loc="upper left", fontsize=7.9, frameon=True, facecolor="white")

    fig.suptitle("Figure 5 — 2024 Multi-Modal Ridership & Rail Seasonality (Oct 2024 Mode File Absent)", fontsize=13, fontweight="bold", y=0.98)
    fig.text(0.5, 0.01, "Source: Official EGO 2024 monthly mode-level Excel files (11/12 present). Apr 2024 (706k total) & May 2024 rail values flagged as source-file anomalies.",
             ha="center", fontsize=7.6, color="#64748b")
    fig.tight_layout(rect=[0, 0.03, 1, 0.93])
    fig.savefig(os.path.join(FIG_DIR, "fig5_2024_seasonality.png"), dpi=300)
    plt.close(fig)


def main():
    fig1_sdg_catchment(); print("  saved fig1_sdg_catchment_map.png")
    fig2_q4_v3_vs_v4();   print("  saved fig2_q4_v3_vs_v4.png")
    fig3_elevation_relief(); print("  saved fig3_elevation_relief.png")
    fig4_kmeans_clusters();  print("  saved fig4_kmeans_clusters.png")
    fig5_2024_seasonality(); print("  saved fig5_2024_seasonality.png")


if __name__ == "__main__":
    main()
