"""Download Ankara Rail Transit Stations (Metro M1-M4, Ankaray) and Bus Stops from OSM (EPSG:32636)."""
import os
import shutil
import requests
import geopandas as gpd
from shapely.geometry import Point

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE, "data")
os.makedirs(DATA_DIR, exist_ok=True)

# Reuse already-downloaded OSM Ankara districts if available (bundled with v3 in this repo)
EXISTING_DISTRICTS = os.path.join(os.path.dirname(BASE), "v3_official_ego", "data", "osm_ankara_districts.gpkg")
DISTRICTS_OUT = os.path.join(DATA_DIR, "osm_ankara_districts.gpkg")
if os.path.exists(EXISTING_DISTRICTS) and not os.path.exists(DISTRICTS_OUT):
    shutil.copy2(EXISTING_DISTRICTS, DISTRICTS_OUT)

OVERPASS_URLS = [
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Query 1: Metro & Ankaray stations inside Ankara bounding box (fast, avoids slow area lookup)
STATION_QUERY = """
[out:json][timeout:45];
(
  node["railway"="station"]["station"="subway"](39.75,32.50,40.15,33.10);
  node["railway"="station"]["subway"="yes"](39.75,32.50,40.15,33.10);
  node["railway"="station"]["light_rail"="yes"](39.75,32.50,40.15,33.10);
  node["railway"="station"]["network"~"EGO|Ankara|Ankaray|Metro",i](39.75,32.50,40.15,33.10);
);
out body;
"""

# Query 2: Bus stops inside central Ankara urban area (39.80..40.06, 32.55..33.02)
BUS_QUERY = """
[out:json][timeout:60];
(
  node["highway"="bus_stop"](39.80,32.55,40.06,33.02);
);
out body;
"""

# Official Ankara rail line station mapping (M1, M2, M3, M4, Ankaray) for clean line assignment
LINE_STATIONS = {
    "A1": {"AŞTİ", "Emek", "Bahçelievler", "Beşevler", "Anadolu", "Tandoğan", "Maltepe", "Demirtepe", "Kızılay", "Kolej", "Kurtuluş", "Dikimevi"},
    "M1": {"Kızılay", "Sıhhiye", "Ulus", "Atatürk Kültür Merkezi", "AKM", "Akköprü", "İvedik", "Yenimahalle", "Demetevler", "Hastane", "Macunköy", "OSTİM", "Batıkent"},
    "M2": {"Kızılay", "Necatibey", "Milli Kütüphane", "Söğütözü", "MTA", "ODTÜ", "Bilkent", "Tarım Bakanlığı", "Tarım Bakanlığı - Danıştay", "Beytepe", "Ümitköy", "Çayyolu", "Koru"},
    "M3": {"Batıkent", "Batı Merkez", "Mesa", "Botanik", "İstanbul Yolu", "Eryaman 1-2", "Eryaman 5", "Devlet Mahallesi", "Harikalar Diyarı", "Fatih", "GOP", "OSB-Törekent", "OSB - Törekent"},
    "M4": {"Atatürk Kültür Merkezi", "AKM", "Gar", "Adliye", "Kızılay", "ASKİ", "Dışkapı", "Meteoroloji", "Belediye", "Mecidiye", "Kuyubaşı", "Dutluk", "Şehitler", "Şehitler (Gazino)"},
}

def infer_line(name: str, tags: dict) -> str:
    ref = str(tags.get("ref", "") + " " + tags.get("line", "") + " " + tags.get("network", "")).upper()
    if "ANKARAY" in ref or "A1" in ref:
        return "A1"
    for code in ("M4", "M3", "M2", "M1"):
        if code in ref:
            return code
    for code, names in LINE_STATIONS.items():
        if name in names:
            return code
    return "M1"

def overpass_post(query: str):
    last_err = None
    for url in OVERPASS_URLS:
        try:
            print(f"Querying {url} ...")
            r = requests.post(url, data={"data": query}, timeout=60, headers={"User-Agent": "AnkaraRailGIS-GMT352/1.0"})
            r.raise_for_status()
            data = r.json()
            if data.get("elements"):
                print(f"  OK: {len(data['elements'])} elements")
                return data["elements"]
        except Exception as e:
            print(f"  Failed ({url}): {e}")
            last_err = e
    raise RuntimeError(f"Overpass failed: {last_err}")

def main():
    st_els = overpass_post(STATION_QUERY)
    st_rows = []
    seen_names = set()
    for el in st_els:
        tags = el.get("tags", {})
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        # Skip Başkentray / TCDD commuter rail if tagged only as train without subway/light_rail
        if tags.get("operator", "").upper() == "TCDD" and tags.get("subway") != "yes" and tags.get("station") != "subway":
            continue
        line_code = infer_line(name, tags)
        key = (name.lower(), line_code)
        if key in seen_names:
            continue
        seen_names.add(key)
        st_rows.append({
            "osm_id": int(el["id"]),
            "name": name,
            "line_code": line_code,
            "wheelchair": tags.get("wheelchair", "unknown"),
            "lat": float(el["lat"]),
            "lon": float(el["lon"]),
            "geometry": Point(float(el["lon"]), float(el["lat"])),
        })

    st_gdf = gpd.GeoDataFrame(st_rows, crs="EPSG:4326").to_crs(32636)
    st_out = os.path.join(DATA_DIR, "osm_ankara_rail_stations.gpkg")
    st_gdf.to_file(st_out, layer="rail_stations", driver="GPKG")
    print(f"Saved {len(st_gdf)} rail stations to {st_out}")
    print(st_gdf["line_code"].value_counts().to_string())

    bus_els = overpass_post(BUS_QUERY)
    bus_rows = []
    for el in bus_els:
        tags = el.get("tags", {})
        bus_rows.append({
            "osm_id": int(el["id"]),
            "name": (tags.get("name") or f"Stop {el['id']}")[:120],
            "stop_ref": (tags.get("ref") or "")[:30] or None,
            "shelter": tags.get("shelter") == "yes",
            "lat": float(el["lat"]),
            "lon": float(el["lon"]),
            "geometry": Point(float(el["lon"]), float(el["lat"])),
        })
    bus_gdf = gpd.GeoDataFrame(bus_rows, crs="EPSG:4326").to_crs(32636)
    bus_out = os.path.join(DATA_DIR, "osm_ankara_bus_stops.gpkg")
    bus_gdf.to_file(bus_out, layer="bus_stops", driver="GPKG")
    print(f"Saved {len(bus_gdf)} bus stops to {bus_out}")

if __name__ == "__main__":
    main()
