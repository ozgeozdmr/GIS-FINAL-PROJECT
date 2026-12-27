"""
v4 Step 0 - Extract the verified v3 official EGO station baseline into small, self-contained CSVs.

Why: The raw September 2024 Ankaray Excel file is not redistributed in this repository, but the
already-cleaned official values (54 stations: 43 Metro Oct-2024 + 11 Ankaray Sep-2024) are bundled
inside ../v3_official_ego/data/ankara_rail_v3.gpkg. This script reads that GeoPackage (read-only)
and writes:
  data/ego_station_baseline_2024.csv  (54 rows - official EGO pax/trips + station attributes + coords)
  data/service_alert_v3.csv           (260 rows - synthetic operational incidents reused from v3)
"""
import os
import sqlite3
import warnings

warnings.filterwarnings("ignore")
import pandas as pd
import geopandas as gpd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
V3_GPKG = os.path.join(os.path.dirname(BASE), "v3_official_ego", "data", "ankara_rail_v3.gpkg")

OUT_STATIONS = os.path.join(DATA, "ego_station_baseline_2024.csv")
OUT_ALERTS = os.path.join(DATA, "service_alert_v3.csv")


def main():
    if not os.path.exists(V3_GPKG):
        if os.path.exists(OUT_STATIONS) and os.path.exists(OUT_ALERTS):
            print("v3 GeoPackage not found; using already bundled baseline CSVs in data/.")
            return
        raise SystemExit(f"Missing {V3_GPKG} and no bundled baseline CSVs.")

    st = gpd.read_file(V3_GPKG, layer="rail_station")
    ll = st.to_crs(4326)
    st["longitude"] = ll.geometry.x.round(7)
    st["latitude"] = ll.geometry.y.round(7)
    st["x_32636"] = st.geometry.x.round(3)
    st["y_32636"] = st.geometry.y.round(3)

    con = sqlite3.connect(V3_GPKG)
    rr = pd.read_sql(
        "SELECT station_id, obs_month, avg_daily_pax, avg_daily_trips "
        "FROM ridership_record WHERE data_source = 'EGO_OFFICIAL'", con)
    alerts = pd.read_sql("SELECT * FROM service_alert ORDER BY alert_id", con)
    con.close()

    cols = ["station_id", "osm_id", "name", "line_code", "ego_address", "ego_district",
            "is_transfer_hub", "has_elevator", "has_tactile_paving", "platform_capacity",
            "latitude", "longitude", "x_32636", "y_32636"]
    base = pd.DataFrame(st[cols]).merge(rr, on="station_id", how="left").sort_values("station_id")
    assert len(base) == 54, len(base)
    base.to_csv(OUT_STATIONS, index=False, encoding="utf-8")
    alerts.to_csv(OUT_ALERTS, index=False, encoding="utf-8")
    print(f"Wrote {OUT_STATIONS} ({len(base)} rows) and {OUT_ALERTS} ({len(alerts)} rows)")


if __name__ == "__main__":
    main()
