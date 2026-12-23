-- =============================================================================
--  Ankara Rail Transit Station Analysis (v5 - Population-based SDG 11.2.1)
--  GMT 352 Final Project  |  PostgreSQL 15+ / PostGIS 3.x  (CRS: EPSG:32636)
--  Run: psql -U postgres -d ankara_rail_v5 -f sql/queries_v5.sql > sql/queries_v5_output.txt
-- =============================================================================

\echo '========================================================================='
\echo 'Q1: SDG 11.2.1 Population Coverage (WorldPop 2020 100m, CC BY 4.0)'
\echo '    Bus = 500 m | Rail = 1,000 m | Combined = Union (Bus 500 m U Rail 1,000 m)'
\echo '    NOTE: Euclidean distance only; no sex/age/disability disaggregation.'
\echo '========================================================================='
WITH cell_cov AS (
    SELECT pg.cell_id,
           pg.district_id,
           pg.pop_count,
           EXISTS (SELECT 1 FROM bus_stop bs     WHERE ST_DWithin(bs.geom, pg.geom, 500))  AS in_bus,
           EXISTS (SELECT 1 FROM rail_station rs WHERE ST_DWithin(rs.geom, pg.geom, 1000)) AS in_rail
      FROM population_grid pg
),
dist_agg AS (
    SELECT d.district_id,
           d.name AS district,
           d.population AS ref_district_pop,
           (SELECT count(*) FROM rail_station rs WHERE rs.district_id = d.district_id) AS rail_stations,
           round(COALESCE(sum(c.pop_count), 0))::int AS wp_total_pop,
           round(COALESCE(sum(c.pop_count) FILTER (WHERE c.in_bus), 0))::int AS bus_cov_pop,
           round(COALESCE(sum(c.pop_count) FILTER (WHERE c.in_rail), 0))::int AS rail_cov_pop,
           round(COALESCE(sum(c.pop_count) FILTER (WHERE c.in_bus OR c.in_rail), 0))::int AS combined_cov_pop
      FROM district d
      LEFT JOIN cell_cov c ON c.district_id = d.district_id
     GROUP BY d.district_id, d.name, d.population
)
SELECT district,
       ref_district_pop,
       wp_total_pop,
       rail_stations,
       bus_cov_pop,
       round((bus_cov_pop::numeric / NULLIF(wp_total_pop, 0) * 100), 2) AS bus_cov_pct,
       rail_cov_pop,
       round((rail_cov_pop::numeric / NULLIF(wp_total_pop, 0) * 100), 2) AS rail_cov_pct,
       combined_cov_pop,
       round((combined_cov_pop::numeric / NULLIF(wp_total_pop, 0) * 100), 2) AS combined_cov_pct
  FROM dist_agg
 ORDER BY combined_cov_pct DESC, wp_total_pop DESC;

\echo ''
\echo '========================================================================='
\echo 'Q1b: Province-Wide SDG 11.2.1 Total & WorldPop vs District Pop Sanity Check'
\echo '========================================================================='
WITH cell_cov AS (
    SELECT pg.pop_count,
           EXISTS (SELECT 1 FROM bus_stop bs     WHERE ST_DWithin(bs.geom, pg.geom, 500))  AS in_bus,
           EXISTS (SELECT 1 FROM rail_station rs WHERE ST_DWithin(rs.geom, pg.geom, 1000)) AS in_rail
      FROM population_grid pg
)
SELECT 'ANKARA PROVINCE' AS scope,
       (SELECT sum(population) FROM district)::int AS ref_district_pop_sum,
       round(sum(pop_count))::int AS wp_total_pop,
       round((sum(pop_count) - (SELECT sum(population) FROM district))
             / NULLIF((SELECT sum(population) FROM district), 0) * 100, 2) AS wp_vs_ref_diff_pct,
       round(sum(pop_count) FILTER (WHERE in_bus))::int AS bus_cov_pop,
       round(sum(pop_count) FILTER (WHERE in_bus) / NULLIF(sum(pop_count), 0) * 100, 2) AS bus_cov_pct,
       round(sum(pop_count) FILTER (WHERE in_rail))::int AS rail_cov_pop,
       round(sum(pop_count) FILTER (WHERE in_rail) / NULLIF(sum(pop_count), 0) * 100, 2) AS rail_cov_pct,
       round(sum(pop_count) FILTER (WHERE in_bus OR in_rail))::int AS combined_cov_pop,
       round(sum(pop_count) FILTER (WHERE in_bus OR in_rail) / NULLIF(sum(pop_count), 0) * 100, 2) AS combined_cov_pct
  FROM cell_cov;

\echo ''
\echo '========================================================================='
\echo 'Q1c: District Population Sanity Check (WorldPop 2020 vs OSM/TUIK District Pop)'
\echo '========================================================================='
SELECT d.name AS district,
       d.population AS ref_pop,
       round(COALESCE(sum(pg.pop_count), 0))::int AS wp_pop,
       round((COALESCE(sum(pg.pop_count), 0) - d.population)
             / NULLIF(d.population, 0) * 100, 2) AS diff_pct
  FROM district d
  LEFT JOIN population_grid pg ON pg.district_id = d.district_id
 GROUP BY d.district_id, d.name, d.population
 ORDER BY abs((COALESCE(sum(pg.pop_count), 0) - d.population) / NULLIF(d.population, 0)) DESC;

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
       COALESCE(sum(rc.route_count), 0)::int AS total_bus_routes_500m,
       round(avg(ST_Distance(bs.geom, rs.geom))::numeric, 1) AS avg_feeder_dist_m
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  LEFT JOIN ridership_record rr ON rr.station_id = rs.station_id AND rr.data_source = 'EGO_OFFICIAL'
  LEFT JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500)
  LEFT JOIN v_bus_stop_route_count rc ON rc.stop_id = bs.stop_id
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
\echo 'Q4: Capacity Prioritization - WITH vs WITHOUT pax/trip & Alert Scenario'
\echo '    NOTE: Weights 45/25/15 are ASSUMPTIONS (see ±10 sensitivity test).'
\echo '    NOTE: EGO per-station trips vary 70-446/line; A1 uses timetable proxy.'
\echo '========================================================================='
WITH base AS (
    SELECT station_id, avg_daily_pax, pax_per_trip, bus_stops_500m,
           priority_score, priority_tier,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE'
),
noppt AS (
    SELECT station_id, priority_score,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE-NO-PPT'
),
with_al AS (
    SELECT station_id, open_alerts, priority_score,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE-ALERTS'
)
SELECT rs.name AS station,
       rl.line_code,
       b.avg_daily_pax,
       b.pax_per_trip AS ppt,
       b.priority_score AS score_main,
       b.rk AS rk_main,
       np.priority_score AS score_no_ppt,
       np.rk AS rk_no_ppt,
       al.open_alerts AS syn_alerts,
       al.priority_score AS score_alerts,
       al.rk AS rk_alerts,
       b.priority_tier AS tier_main
  FROM base b
  JOIN noppt np ON np.station_id = b.station_id
  JOIN with_al al ON al.station_id = b.station_id
  JOIN rail_station rs ON rs.station_id = b.station_id
  JOIN rail_line rl ON rl.line_id = rs.line_id
 ORDER BY b.priority_score DESC
 LIMIT 20;

\echo ''
\echo '========================================================================='
\echo 'Q4b: A1 Ankaray Rank Shift from Filling Missing Trips (NOT service recovery)'
\echo '========================================================================='
WITH v3 AS (
    SELECT station_id, pax_per_trip, priority_score, priority_tier,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE-V3'
),
v5 AS (
    SELECT station_id, avg_daily_pax, pax_per_trip, priority_score, priority_tier,
           rank() OVER (ORDER BY priority_score DESC) AS rk
      FROM capacity_priority WHERE eval_period = '2024-BASE'
)
SELECT rs.name AS station,
       v5.avg_daily_pax,
       v5.pax_per_trip AS ppt_proxy,
       v3.priority_score AS score_null_trips,
       v5.priority_score AS score_proxy_trips,
       (v3.rk - v5.rk) AS rank_shift,
       v3.priority_tier || ' -> ' || v5.priority_tier AS tier_change
  FROM v5
  JOIN v3 ON v3.station_id = v5.station_id
  JOIN rail_station rs ON rs.station_id = v5.station_id
  JOIN rail_line rl ON rl.line_id = rs.line_id
 WHERE rl.line_code = 'A1'
 ORDER BY v5.priority_score DESC;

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
\echo 'Q8: 2024 Official EGO Monthly Mode-Level Ridership (Anomalies Excluded)'
\echo '    NOTE: Oct 2024 absent; Apr/May 2024 flagged is_anomaly=TRUE & excluded.'
\echo '    NOTE: 2024-Q2 contains June 2024 only.'
\echo '========================================================================='
WITH m AS (
    SELECT obs_month,
           mode_group,
           sum(total_monthly_pax)::bigint AS pax
      FROM monthly_mode_ridership
     WHERE total_monthly_pax IS NOT NULL
       AND NOT is_anomaly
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
