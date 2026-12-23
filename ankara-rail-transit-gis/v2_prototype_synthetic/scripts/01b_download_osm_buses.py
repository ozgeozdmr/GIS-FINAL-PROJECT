"""Download real OSM Ankara bus stops around the rail transit network (EPSG:32636)."""
import os
import requests
import geopandas as gpd
from shapely.geometry import Point

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE, "data")
BUS_OUT = os.path.join(DATA_DIR, "osm_ankara_bus_stops.gpkg")

OVERPASS_URLS = [
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
]

# Focused central Ankara bbox covering M1, M2, M3, M4 and Ankaray corridors
BUS_QUERY = """
[out:json][timeout:45];
node["highway"="bus_stop"](39.86,32.62,40.01,32.92);
out body;
"""

def main():
    last_err = None
    els = None
    for url in OVERPASS_URLS:
        try:
            print(f"Querying {url} ...")
            r = requests.post(url, data={"data": BUS_QUERY}, timeout=55, headers={"User-Agent": "AnkaraRailGIS-GMT352/1.0"})
            r.raise_for_status()
            data = r.json()
            if data.get("elements"):
                els = data["elements"]
                print(f"  OK: {len(els)} bus stops")
                break
        except Exception as e:
            print(f"  Failed ({url}): {e}")
            last_err = e
    if not els:
        raise RuntimeError(f"Overpass bus query failed: {last_err}")

    rows = []
    for el in els:
        tags = el.get("tags", {})
        rows.append({
            "osm_id": int(el["id"]),
            "name": (tags.get("name") or f"EGO Stop {el['id']}")[:120],
            "stop_ref": (tags.get("ref") or "")[:30] or None,
            "shelter": tags.get("shelter") == "yes",
            "lat": float(el["lat"]),
            "lon": float(el["lon"]),
            "geometry": Point(float(el["lon"]), float(el["lat"])),
        })
    gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326").to_crs(32636)
    gdf.to_file(BUS_OUT, layer="bus_stops", driver="GPKG")
    print(f"Saved {len(gdf)} real OSM bus stops to {BUS_OUT}")

if __name__ == "__main__":
    main()
