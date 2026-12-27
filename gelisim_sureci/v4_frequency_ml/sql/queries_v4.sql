-- =============================================================================
--  Ankara Rail Transit Station Analysis (v4 - Frequency, Seasonality & ML)
--  GMT 352 Final Project  |  PostgreSQL 15+ / PostGIS 3.x  (CRS: EPSG:32636)
--  Run: psql -U postgres -d ankara_rail_v4 -f sql/queries_v4.sql > sql/queries_v4_output.txt
-- =============================================================================

\echo '========================================================================='
\echo 'Q1: SDG 11.2.1 Proxy - District Rail Catchment (1,000 m) & REAL EGO Pax'
\echo '========================================================================='
SELECT d.name AS district,
       d.population,
       count(DISTINCT rs.station_id) AS rail_stations,
       COALESCE(round(sum(rr.avg_daily_pax)), 0)::int AS ego_daily_pax,
       round((ST_Area(d.geom) / 1e6)::numeric, 2) AS district_km2,
       round((ST_Area(ST_Intersection(d.geom, (SELECT ST_Union(ST_Buffer(geom, 1000)) FROM rail_station))) / 1e6)::numeric, 2) AS covered_km2,
       round((ST_Area(ST_Intersection(d.geom, (SELECT ST_Union(ST_Buffer(geom, 1000)) FROM rail_station))) / ST_Area(d.geom) * 100)::numeric, 2) AS area_covered_pct
  FROM district d
  LEFT JOIN rail_station rs ON rs.district_id = d.district_id
  LEFT JOIN ridership_record rr ON rr.station_id = rs.station_id AND rr.data_source = 'EGO_OFFICIAL'
 GROUP BY d.district_id, d.name, d.population, d.geom
HAVING count(DISTINCT rs.station_id) > 0 OR d.name = 'Mamak'
 ORDER BY ego_daily_pax DESC;

\echo ''
\echo '========================================================================='
\echo 'Q2: Multi-Modal Integration - REAL EGO Bus Stops & Routes within 500 m'
\echo '========================================================================='
SELECT rs.name AS station,
       rl.line_code,
       d.name AS district,
       round(rr.avg_daily_pax)::int AS ego_daily_pax,
       count(bs.stop_id) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 300)) AS bus_stops_300m,
       count(bs.stop_id) AS bus_stops_500m,
       COALESCE(sum(bs.route_count), 0)::int AS total_bus_routes_500m,
       round(avg(ST_Distance(bs.geom, rs.geom))::numeric, 1) AS avg_feeder_dist_m
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  LEFT JOIN ridership_record rr ON rr.station_id = rs.station_id AND rr.data_source = 'EGO_OFFICIAL'
  LEFT JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500)
 GROUP BY rs.station_id, rs.name, rl.line_code, d.name, rr.avg_daily_pax
 ORDER BY total_bus_routes_500m DESC, ego_daily_pax DESC
 LIMIT 15;

\echo ''
\echo '========================================================================='
\echo 'Q3: OFFICIAL EGO Rail Line Ridership & Efficiency (v4 with A1 Timetable Proxy)'
\echo '========================================================================='
SELECT rl.line_code,
       rl.line_name,
       rl.mode,
       rl.osm_length_km,
       count(rs.station_id) AS stations,
       round(sum(rr.avg_daily_pax))::int AS total_daily_pax,
       round(avg(rr.avg_daily_pax))::int AS avg_pax_per_station,
       round(avg(rr.avg_daily_trips)::numeric, 1) AS avg_daily_trips,
       round(avg(rr.pax_per_trip)::numeric, 1) AS avg_pax_per_trip,
       string_agg(DISTINCT rr.trips_source, ',') AS trips_source
  FROM rail_line rl
  JOIN rail_station rs ON rs.line_id = rl.line_id
  JOIN ridership_record rr ON rr.station_id = rs.station_id AND rr.data_source = 'EGO_OFFICIAL'
 GROUP BY rl.line_id, rl.line_code, rl.line_name, rl.mode, rl.osm_length_km
 ORDER BY total_daily_pax DESC;

\echo ''
\echo '========================================================================='
\echo 'Q4: Capacity Prioritization - v3 (A1 NULL) vs v4 (A1 Timetable Proxy)'
\echo '========================================================================='
WITH v3 AS (
    SELECT station_id, avg_daily_pax, pax_per_trip, priority_score, priority_tier,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE-V3'
),
v4 AS (
    SELECT station_id, avg_daily_pax, pax_per_trip, bus_stops_500m, bus_routes_500m,
           priority_score, priority_tier,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE'
)
SELECT rs.name AS station,
       rl.line_code,
       v4.avg_daily_pax,
       v3.pax_per_trip AS ppt_v3,
       v4.pax_per_trip AS ppt_v4,
       v3.priority_score AS score_v3,
       v4.priority_score AS score_v4,
       round((v4.priority_score - v3.priority_score)::numeric, 2) AS score_delta,
       v3.rk AS rank_v3,
       v4.rk AS rank_v4,
       (v3.rk - v4.rk) AS rank_gain,
       v4.priority_tier AS tier_v4
  FROM v4
  JOIN v3 ON v3.station_id = v4.station_id
  JOIN rail_station rs ON rs.station_id = v4.station_id
  JOIN rail_line rl ON rl.line_id = rs.line_id
 ORDER BY v4.priority_score DESC
 LIMIT 20;

\echo ''
\echo '========================================================================='
\echo 'Q4b: A1 Ankaray Stations Recovery Summary (v3 -> v4)'
\echo '========================================================================='
WITH v3 AS (
    SELECT station_id, pax_per_trip, priority_score, priority_tier,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE-V3'
),
v4 AS (
    SELECT station_id, avg_daily_pax, pax_per_trip, priority_score, priority_tier,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE'
)
SELECT rs.name AS station,
       v4.avg_daily_pax,
       v4.pax_per_trip AS ppt_v4,
       v3.priority_score AS score_v3,
       v4.priority_score AS score_v4,
       (v3.rk - v4.rk) AS rank_gain,
       v3.priority_tier || ' -> ' || v4.priority_tier AS tier_change
  FROM v4
  JOIN v3 ON v3.station_id = v4.station_id
  JOIN rail_station rs ON rs.station_id = v4.station_id
  JOIN rail_line rl ON rl.line_id = rs.line_id
 WHERE rl.line_code = 'A1'
 ORDER BY v4.priority_score DESC;

\echo ''
\echo '========================================================================='
\echo 'Q5: Elevation-Aware Feeder Access (Real EGO Yukseklik within 500 m)'
\echo '========================================================================='
SELECT rs.name AS station,
       rl.line_code,
       d.name AS district,
       rs.has_elevator,
       rs.osm_wheelchair,
       count(bs.stop_id) AS bus_stops_500m,
       min(bs.elevation_m) AS min_elev_m,
       max(bs.elevation_m) AS max_elev_m,
       round((max(bs.elevation_m) - min(bs.elevation_m))::numeric, 1) AS elev_relief_m
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500) AND bs.elevation_m IS NOT NULL
 GROUP BY rs.station_id, rs.name, rl.line_code, d.name, rs.has_elevator, rs.osm_wheelchair
 ORDER BY elev_relief_m DESC
 LIMIT 12;

\echo ''
\echo '========================================================================='
\echo 'Q6: City-Wide First/Last-Mile Gap (ALL 6,957 REAL EGO Bus Stops)'
\echo '========================================================================='
SELECT d.name AS district,
       d.population,
       count(bs.stop_id) AS total_ego_bus_stops,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m <= 500) AS within_500m,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m <= 1000) AS within_1000m,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m > 1000) AS beyond_1000m_gap,
       round((count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m > 1000)::numeric / NULLIF(count(bs.stop_id), 0) * 100), 1) AS gap_pct,
       round(avg(bs.dist_to_station_m)::numeric, 0)::int AS avg_dist_to_rail_m
  FROM district d
  JOIN bus_stop bs ON bs.district_id = d.district_id
 GROUP BY d.district_id, d.name, d.population
HAVING count(bs.stop_id) >= 80
 ORDER BY beyond_1000m_gap DESC
 LIMIT 12;

\echo ''
\echo '========================================================================='
\echo 'Q7: Frequency-Aware Feeder Access within 500 m (Scheduled EGO Trips)'
\echo '========================================================================='
SELECT rs.name AS station,
       rl.line_code,
       d.name AS district,
       count(DISTINCT bs.stop_id) AS bus_stops_500m,
       count(rf.route_token) AS route_occurrences,
       count(rf.route_token) FILTER (WHERE rf.match_type <> 'UNMATCHED') AS matched_routes,
       round(COALESCE(sum(rf.weekday_trips), 0)::numeric, 0)::int AS weekday_feeder_trips,
       round(COALESCE(sum(rf.avg_daily_trips), 0)::numeric, 0)::int AS avg_daily_feeder_trips
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  LEFT JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500)
  LEFT JOIN v_bus_stop_route_freq rf ON rf.stop_id = bs.stop_id
 GROUP BY rs.station_id, rs.name, rl.line_code, d.name
 ORDER BY weekday_feeder_trips DESC
 LIMIT 15;

\echo ''
\echo '========================================================================='
\echo 'Q8: 2024 Official EGO Monthly Mode-Level Ridership & Shares (11/12 files)'
\echo '    NOTE: Oct 2024 mode-level file absent; Apr/May 2024 flagged anomalies'
\echo '========================================================================='
WITH m AS (
    SELECT obs_month,
           mode_group,
           sum(total_monthly_pax)::bigint AS pax
      FROM monthly_mode_ridership
     WHERE total_monthly_pax IS NOT NULL
     GROUP BY obs_month, mode_group
)
SELECT to_char(obs_month, 'YYYY-MM') AS month,
       sum(pax) FILTER (WHERE mode_group = 'BUS_EGO')       AS bus_ego,
       sum(pax) FILTER (WHERE mode_group = 'METRO')         AS metro,
       sum(pax) FILTER (WHERE mode_group = 'ANKARAY')       AS ankaray,
       sum(pax) FILTER (WHERE mode_group = 'SUBURBAN_RAIL') AS tcdd,
       sum(pax) FILTER (WHERE mode_group = 'PRIVATE_BUS')   AS ota_oha,
       sum(pax)                                              AS total_all_modes,
       round((sum(pax) FILTER (WHERE mode_group IN ('METRO','ANKARAY'))::numeric
              / NULLIF(sum(pax), 0) * 100), 1)              AS rail_share_pct
  FROM m
 GROUP BY obs_month
 ORDER BY obs_month;

\echo ''
\echo '========================================================================='
\echo 'Q8b: OSM Rail Station Accessibility Tag Audit (wheelchair=*)'
\echo '========================================================================='
SELECT osm_wheelchair, count(*) AS stations
  FROM rail_station
 GROUP BY osm_wheelchair
 ORDER BY stations DESC;
