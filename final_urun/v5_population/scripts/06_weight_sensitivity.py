"""
Phase 2 weight sensitivity test (±10) on the Top 10 stations in capacity_priority (2024-BASE).
Weights 45 (Demand) / 25 (Load Intensity pax/trip) / 15 (Feeder Gap max) are ASSUMPTIONS.
"""
import os
import warnings
warnings.filterwarnings("ignore")
import pandas as pd
import psycopg2

conn = psycopg2.connect(
    host=os.environ.get("PGHOST", "localhost"),
    port=int(os.environ.get("PGPORT", "5432")),
    dbname=os.environ.get("PGDATABASE", "ankara_rail_v5"),
    user=os.environ.get("PGUSER", "postgres"),
    password=os.environ.get("PGPASSWORD", ""),
)

df = pd.read_sql("""
    SELECT rs.station_id, rs.name, rl.line_code,
           cp.avg_daily_pax, COALESCE(cp.pax_per_trip, 0)::float AS ppt, cp.bus_stops_500m
      FROM capacity_priority cp
      JOIN rail_station rs ON rs.station_id = cp.station_id
      JOIN rail_line rl ON rl.line_id = rs.line_id
     WHERE cp.eval_period = '2024-BASE'
""", conn)
conn.close()

df["dem_n"] = df["avg_daily_pax"] / df["avg_daily_pax"].max()
df["ppt_n"] = df["ppt"] / df["ppt"].max()
df["gap_n"] = df["bus_stops_500m"].apply(lambda b: 1.0 if b < 5 else (8.0 / 15.0 if b < 12 else 2.0 / 15.0))


def top10(wd, wp, wg):
    s = df["dem_n"] * wd + df["ppt_n"] * wp + df["gap_n"] * wg
    sub = df.assign(score=s).sort_values("score", ascending=False).head(10)
    return [f"{r.name} ({r.line_code})" for r in sub.itertuples()], sub["station_id"].tolist()


base_names, base_ids = top10(45, 25, 15)
base_set = set(base_ids)
print("=== BASE TOP 10 (weights: Demand=45, Load/PPT=25, FeederGap=15) ===")
for i, nm in enumerate(base_names, 1):
    print(f"  {i:>2d}. {nm}")

scenarios = [
    ("Demand -10 (35/25/15)", 35, 25, 15),
    ("Demand +10 (55/25/15)", 55, 25, 15),
    ("PPT -10    (45/15/15)", 45, 15, 15),
    ("PPT +10    (45/35/15)", 45, 35, 15),
    ("Gap -10    (45/25/5)",  45, 25, 5),
    ("Gap +10    (45/25/25)", 45, 25, 25),
]
print("\n=== ±10 WEIGHT SENSITIVITY ON TOP 10 ===")
for label, wd, wp, wg in scenarios:
    names, ids = top10(wd, wp, wg)
    s = set(ids)
    overlap = len(base_set & s)
    entered = [nm for nm, sid in zip(names, ids) if sid not in base_set]
    left = [nm for nm, sid in zip(base_names, base_ids) if sid not in s]
    print(f"  {label:<24s} | overlap={overlap}/10 | +{entered} | -{left}")
