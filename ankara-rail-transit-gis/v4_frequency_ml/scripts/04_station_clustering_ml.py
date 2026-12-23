"""
v4 AI/ML Module - Reproducible K-Means (k=4) Station Typology Clustering.

Features (standardized with StandardScaler):
  - avg_daily_pax         (official EGO Sep/Oct 2024 baseline)
  - bus_stops_500m        (real EGO bus stops within 500 m)
  - bus_routes_500m       (sum of route_count within 500 m)
  - weekday_feeder_trips  (scheduled weekday EGO trips within 500 m via Transit TR snapshot)
  - elev_relief_m         (max - min elevation_m among real EGO bus stops within 500 m)
  - priority_score        (v4 2024-BASE capacity priority score with A1 timetable proxy)

Outputs:
  - data/station_clusters.csv
  - appends `station_clusters` point layer into data/ankara_rail_v4.gpkg
"""
import os
import warnings

warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd
import geopandas as gpd
import psycopg2
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

SEED = 352
K = 4

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GPKG = os.path.join(BASE, "data", "ankara_rail_v4.gpkg")
OUT_CSV = os.path.join(BASE, "data", "station_clusters.csv")

FEATURES = [
    "avg_daily_pax",
    "bus_stops_500m",
    "bus_routes_500m",
    "weekday_feeder_trips",
    "elev_relief_m",
    "priority_score",
]

QUERY = """
SELECT rs.station_id,
       rs.name,
       rl.line_code,
       d.name AS district,
       cp.avg_daily_pax::float,
       cp.bus_stops_500m::float,
       cp.bus_routes_500m::float,
       COALESCE((
           SELECT sum(rf.weekday_trips)
             FROM bus_stop bs
             JOIN v_bus_stop_route_freq rf ON rf.stop_id = bs.stop_id
            WHERE ST_DWithin(bs.geom, rs.geom, 500)
       ), 0)::float AS weekday_feeder_trips,
       COALESCE((
           SELECT max(bs.elevation_m) - min(bs.elevation_m)
             FROM bus_stop bs
            WHERE ST_DWithin(bs.geom, rs.geom, 500) AND bs.elevation_m IS NOT NULL
       ), 0)::float AS elev_relief_m,
       cp.priority_score::float AS priority_score,
       cp.priority_tier,
       rs.has_elevator,
       rs.osm_wheelchair,
       rs.geom
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  JOIN capacity_priority cp ON cp.station_id = rs.station_id AND cp.eval_period = '2024-BASE'
 ORDER BY rs.station_id;
"""


def connect_db():
    return psycopg2.connect(
        host=os.environ.get("PGHOST", "localhost"),
        port=int(os.environ.get("PGPORT", "5432")),
        dbname=os.environ.get("PGDATABASE", "ankara_rail_v4"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
    )


def assign_labels(df: pd.DataFrame) -> dict:
    """Give each cluster a human-readable archetype label based on its centroid profile."""
    prof = df.groupby("cluster_raw")[FEATURES].mean()
    labels = {}
    # Highest priority & demand -> Mega Transfer Hub
    mega = prof["priority_score"].idxmax()
    labels[mega] = "Mega Transfer Hub"
    remaining = [c for c in prof.index if c != mega]
    # Among remaining, highest feeder trips -> High-Frequency Feeder Hub
    feeder = prof.loc[remaining, "weekday_feeder_trips"].idxmax()
    labels[feeder] = "High-Freq Feeder Hub"
    remaining = [c for c in remaining if c != feeder]
    # Among remaining, highest elevation relief -> Steep-Terrain Feeder
    steep = prof.loc[remaining, "elev_relief_m"].idxmax()
    labels[steep] = "Steep-Terrain Feeder"
    remaining = [c for c in remaining if c != steep]
    # Final -> Standard / Low-Demand Corridor
    for c in remaining:
        labels[c] = "Standard / Suburban"
    return labels


def main():
    conn = connect_db()
    gdf = gpd.read_postgis(QUERY, conn, geom_col="geom", crs="EPSG:32636")
    conn.close()

    X = gdf[FEATURES].fillna(0).values
    Xs = StandardScaler().fit_transform(X)

    km = KMeans(n_clusters=K, random_state=SEED, n_init=50)
    gdf["cluster_raw"] = km.fit_predict(Xs)
    sil = silhouette_score(Xs, gdf["cluster_raw"])

    label_map = assign_labels(gdf)
    # Stable cluster IDs ordered by archetype importance
    order = ["Mega Transfer Hub", "High-Freq Feeder Hub", "Steep-Terrain Feeder", "Standard / Suburban"]
    rank_map = {name: i + 1 for i, name in enumerate(order)}

    gdf["archetype"] = gdf["cluster_raw"].map(label_map)
    gdf["cluster_id"] = gdf["archetype"].map(rank_map)
    gdf = gdf.drop(columns=["cluster_raw"]).sort_values(["cluster_id", "priority_score"], ascending=[True, False])

    csv_cols = ["station_id", "name", "line_code", "district", "cluster_id", "archetype"] + FEATURES + [
        "priority_tier", "has_elevator", "osm_wheelchair"
    ]
    gdf[csv_cols].to_csv(OUT_CSV, index=False, encoding="utf-8")
    gdf[csv_cols + ["geom"]].to_file(GPKG, layer="station_clusters", driver="GPKG")

    print(f"K-Means (k={K}, seed={SEED}) complete | Silhouette score = {sil:.3f}")
    print("\n=== CLUSTER ARCHETYPES (mean values) ===")
    summary = gdf.groupby(["cluster_id", "archetype"])[FEATURES].agg(["count", "mean"])
    counts = gdf.groupby(["cluster_id", "archetype"]).size().rename("n")
    means = gdf.groupby(["cluster_id", "archetype"])[FEATURES].mean().round(1)
    print(pd.concat([counts, means], axis=1).to_string())
    print(f"\nExported CSV: {OUT_CSV}")
    print(f"Appended GeoPackage layer `station_clusters` -> {GPKG}")


if __name__ == "__main__":
    main()
