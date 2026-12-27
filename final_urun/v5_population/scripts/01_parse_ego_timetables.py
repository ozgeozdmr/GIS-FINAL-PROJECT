"""
v4 Step 1 - Parse real EGO timetables published by ego.gov.tr (snapshot bundled in Transit TR).

Input  : transit-tr-main/android-legacy/assets/ego-times/*.json   (NOT redistributed - too large)
         Location resolved from env TRANSIT_TR_DIR, or a sibling folder `transit-tr-main/` next to
         the repository root.
Output : data/ego_timetables.csv  (one row per unique route_code, deduplicated)

If the Transit TR folder is not available, the bundled data/ego_timetables.csv is used as-is.

avg_daily_trips is the weekly-weighted mean: (5 * weekday + 1 * saturday + 1 * sunday) / 7
"""
import os
import glob
import json
import hashlib

import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(BASE)
OUT_CSV = os.path.join(BASE, "data", "ego_timetables.csv")

CANDIDATES = [
    os.environ.get("TRANSIT_TR_DIR", ""),
    os.path.join(REPO, "transit-tr-main"),
    os.path.join(os.path.dirname(REPO), "transit-tr-main"),
]


def find_ego_times():
    for c in CANDIDATES:
        if not c:
            continue
        p = os.path.join(c, "android-legacy", "assets", "ego-times")
        if os.path.isdir(p):
            return p
    return None


def service_mode(code: str) -> str:
    if code.startswith("A1"):
        return "ANKARAY"
    if code.startswith("M"):
        return "METRO"
    return "BUS"


def main():
    src = find_ego_times()
    if src is None:
        if os.path.exists(OUT_CSV):
            print(f"Transit TR folder not found -> using bundled {os.path.relpath(OUT_CSV, BASE)}")
            return
        raise SystemExit("Transit TR ego-times folder not found and no bundled CSV. Set TRANSIT_TR_DIR.")

    rows, seen_codes, seen_hash, dup = [], set(), set(), 0
    for path in sorted(glob.glob(os.path.join(src, "*.json"))):
        raw = open(path, "rb").read()
        h = hashlib.sha1(raw).hexdigest()
        j = json.loads(raw.decode("utf-8"))
        code = str(j.get("code") or os.path.basename(path)[:-5]).strip()
        if code in seen_codes or h in seen_hash:
            dup += 1
            continue
        seen_codes.add(code)
        seen_hash.add(h)
        days = j.get("days") or [[], [], []]
        days = (days + [[], [], []])[:3]
        wk, sat, sun = (len(set(d)) for d in days)
        rows.append({
            "route_code": code,
            "route_name": j.get("name"),
            "service_mode": service_mode(code),
            "origin": j.get("origin"),
            "destination": j.get("destination"),
            "duration_min": j.get("duration_minutes"),
            "stop_count": len(j.get("stops") or []),
            "weekday_trips": wk,
            "sat_trips": sat,
            "sun_trips": sun,
            "avg_daily_trips": round((5 * wk + sat + sun) / 7.0, 2),
            "source_url": j.get("source"),
        })
    df = pd.DataFrame(rows).sort_values("route_code")
    df.to_csv(OUT_CSV, index=False, encoding="utf-8")
    print(f"Parsed {len(df)} unique EGO timetables ({dup} duplicates skipped) -> {OUT_CSV}")
    a1 = df[df.route_code.str.startswith("A1")]
    print(a1[["route_code", "weekday_trips", "sat_trips", "sun_trips", "avg_daily_trips"]].to_string(index=False))


if __name__ == "__main__":
    main()
