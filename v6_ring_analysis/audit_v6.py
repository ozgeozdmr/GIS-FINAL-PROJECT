import os
import json
import math
import pandas as pd
import geopandas as gpd

V6 = os.path.dirname(os.path.abspath(__file__))

print("=== 1. VERİ BÜTÜNLÜĞÜ DENETİMİ ===")
ms = gpd.read_file(os.path.join(V6, "merged_bus_stops_v6.gpkg"))
print(
    f"merged_bus_stops_v6: {len(ms)} | CRS={ms.crs.to_epsg()} | "
    f"null_geom={ms.geometry.isna().sum()} | dup_id={ms.stop_id.duplicated().sum()} | "
    f"null_dist_id={ms.district_id.isna().sum()} | null_st_dist={ms.dist_to_station_m.isna().sum()}"
)
print("  source:", ms["source"].value_counts().to_dict())

pk = pd.read_csv(os.path.join(V6, "ego_peak_headways.csv"))
print(
    f"ego_peak_headways: {len(pk)} | null_dur={pk.duration_min.isna().sum()} | "
    f"dur<=0={(pk.duration_min <= 0).sum()} | zero_wk={(pk.weekday_trips_exact == 0).sum()} | "
    f"dur=[{pk.duration_min.min()}, {pk.duration_min.median()}, {pk.duration_min.max()}]"
)

top = pd.read_csv(os.path.join(V6, "ring_candidates_top20_v6_osm.csv"))
print(
    f"top20_v6_osm: {len(top)} | nulls={int(top.isna().sum().sum())} | "
    f"score=[{top.ring_priority_score.min()}, {top.ring_priority_score.max()}] | "
    f"min_veh<1={(top.min_vehicles < 1).sum()}"
)

print("\n=== 2. TRANSIT_DATA.JS & DEMO TESTİ ===")
with open(os.path.join(V6, "app", "transit_data.js"), encoding="utf-8") as f:
    raw = f.read()
obj = json.loads(raw[len("window.TRANSIT_DATA = "):].rstrip(";\n"))
stops, routes, rail, rings = obj["stops"], obj["routes"], obj["rail"], obj["rings"]
no_dep = sum(1 for r in routes.values() if not r["t"][0])
print(
    f"stops={len(stops)} | coords={sum(1 for s in stops.values() if s['lat'] is not None)} | "
    f"routes={len(routes)} | no_wk_dep={no_dep} | rail={len(rail)} | rings={len(rings)}"
)
bad_rings = [
    r["id"] for r in rings
    if not (39.5 <= r["o_lat"] <= 40.4 and 32.2 <= r["o_lon"] <= 33.4 and 39.5 <= r["d_lat"] <= 40.4 and 32.2 <= r["d_lon"] <= 33.4)
]
print(f"bad_ring_coords={bad_rings}")

def tr_norm(s):
    return (
        (s or "").replace("İ", "i").replace("I", "ı").lower()
        .replace("ı", "i").replace("ğ", "g").replace("ü", "u")
        .replace("ş", "s").replace("ö", "o").replace("ç", "c")
    )

stop_idx = sorted(
    [{"code": c, "norm": tr_norm(s["n"] + " " + c), "lat": s["lat"], "rc": len(s["r"]), "name": s["n"]} for c, s in stops.items()],
    key=lambda x: -x["rc"],
)

import re as _re

def best_stop(q):
    qn = tr_norm(q)
    pat = _re.compile(r"(^|[\s\-/\.])" + _re.escape(qn))
    exact = [x for x in stop_idx if pat.search(x["norm"]) and x["lat"] is not None]
    if exact:
        return exact[0]
    hits = [x for x in stop_idx if qn in x["norm"] and x["lat"] is not None]
    return hits[0] if hits else None

def est_off(rc, idx):
    r = routes[rc]
    return round((r["d"] * idx) / max(1, len(r["s"]) - 1))

def test_pair(label, oc, dc, t_min):
    o = stops.get(oc)
    d = stops.get(dc)
    if not o or not d or o["lat"] is None or d["lat"] is None:
        print(f"  [FAIL] {label}: {oc}, {dc}")
        return
    o_r = o["r"]
    d_set = set(d["r"])
    directs = 0
    for rc in o_r:
        if rc not in d_set:
            continue
        r = routes[rc]
        if oc not in r["s"] or dc not in r["s"]:
            continue
        iO = r["s"].index(oc)
        iD = r["s"].index(dc)
        if iD <= iO:
            continue
        off = est_off(rc, iO)
        if any(t_min <= dep + off <= t_min + 180 for dep in r["t"][0]):
            directs += 1

    seen = set()
    for r1 in o_r:
        rt1 = routes[r1]
        if oc not in rt1["s"]:
            continue
        iO = rt1["s"].index(oc)
        off1 = est_off(r1, iO)
        c1 = [dep + off1 for dep in rt1["t"][0] if t_min <= dep + off1 <= t_min + 180]
        if not c1:
            continue
        tB = c1[0]
        for iT1 in range(iO + 1, len(rt1["s"])):
            tc = rt1["s"][iT1]
            ts = stops.get(tc)
            if not ts or len(ts["r"]) < 2:
                continue
            for r2 in ts["r"]:
                if r2 == r1 or r2 not in d_set or (r1, r2) in seen:
                    continue
                rt2 = routes[r2]
                if tc not in rt2["s"] or dc not in rt2["s"]:
                    continue
                iT2 = rt2["s"].index(tc)
                iD = rt2["s"].index(dc)
                if iD <= iT2:
                    continue
                arrT = tB + max(2, est_off(r1, iT1) - off1)
                off2 = est_off(r2, iT2)
                if any(arrT + 3 <= dep + off2 <= arrT + 45 for dep in rt2["t"][0]):
                    seen.add((r1, r2))
    status = "OK" if (directs + len(seen) > 0) else "WARN"
    print(f"  [{status}] {label}: {o['n']} (#{oc}, {len(o_r)} hat) -> {d['n']} (#{dc}, {len(d_set)} hat) | direct={directs} | 1-transfer={len(seen)}")

test_pair("Demo Yenikent", "50079", "11669", 450)
test_pair("Demo Eryaman (Ahi Mesut)", "50596", "30023", 460)
test_pair("Demo Uregil", "31067", "11622", 440)

print("\n=== 3. RING MESAFE KONTROLÜ ===")
for r in rings:
    dist = 6371 * 2 * math.asin(math.sqrt(
        math.sin(math.radians(r["d_lat"] - r["o_lat"]) / 2) ** 2
        + math.cos(math.radians(r["o_lat"])) * math.cos(math.radians(r["d_lat"]))
        * math.sin(math.radians(r["d_lon"] - r["o_lon"]) / 2) ** 2
    ))
    print(f"  {r['id']} {r['label']}: app_dist={dist:.2f} km")
