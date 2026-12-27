-- =============================================================================
--  Ankara Rail Transit Station Analysis (v3 – Official EGO Data Integrated)
--  queries.sql  –  6 Spatial & Analytical Queries (PostGIS 3.x)
--  Run:  psql -U postgres -d ankara_rail_v3 -f sql/queries.sql
-- =============================================================================

\echo '========================================================================='
\echo 'Q1: SDG 11.2.1 Proxy - District Rail Catchment (1,000 m) & REAL EGO Pax'
\echo '========================================================================='
WITH rail_catchment AS (
    SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, 1000))) AS geom
      FROM rail_station
),
district_pax AS (
    SELECT rs.district_id,
           sum(rr.avg_daily_pax)::int AS ego_daily_pax
      FROM rail_station rs
      JOIN ridership_record rr ON rr.station_id = rs.station_id
                              AND rr.data_source = 'EGO_OFFICIAL'
     GROUP BY rs.district_id
)
SELECT d.name                                                          AS district,
       d.population,
       count(rs.station_id)                                            AS rail_stations,
       COALESCE(max(dp.ego_daily_pax), 0)                              AS ego_daily_pax,
       round((ST_Area(d.geom) / 1e6)::numeric, 2)                      AS district_km2,
       round((ST_Area(ST_Intersection(d.geom, rc.geom)) / 1e6)::numeric, 2) AS covered_km2,
       round((100.0 * ST_Area(ST_Intersection(d.geom, rc.geom))
             / ST_Area(d.geom))::numeric, 2)                           AS area_covered_pct
  FROM district d
  CROSS JOIN rail_catchment rc
  LEFT JOIN rail_station rs ON rs.district_id = d.district_id
  LEFT JOIN district_pax dp ON dp.district_id = d.district_id
 WHERE ST_Intersects(d.geom, rc.geom)
 GROUP BY d.district_id, d.name, d.population, d.geom, rc.geom
 ORDER BY ego_daily_pax DESC, area_covered_pct DESC;

\echo ''
\echo '========================================================================='
\echo 'Q2: Multi-Modal Integration - REAL EGO Bus Stops & Routes within 500 m'
\echo '========================================================================='
SELECT rs.name                                                         AS station,
       rl.line_code,
       d.name                                                          AS district,
       rr.avg_daily_pax::int                                           AS ego_daily_pax,
       count(bs.stop_id) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 300)) AS bus_stops_300m,
       count(bs.stop_id) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 500)) AS bus_stops_500m,
       COALESCE(sum(bs.route_count) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 500)), 0)
                                                                       AS total_bus_routes_500m,
       round(avg(bs.dist_to_station_m) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 500))::numeric, 1)
                                                                       AS avg_feeder_dist_m
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  LEFT JOIN ridership_record rr ON rr.station_id = rs.station_id AND rr.data_source = 'EGO_OFFICIAL'
  LEFT JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500)
 GROUP BY rs.station_id, rs.name, rl.line_code, d.name, rr.avg_daily_pax
 ORDER BY total_bus_routes_500m DESC, bus_stops_500m DESC
 LIMIT 15;

\echo ''
\echo '========================================================================='
\echo 'Q3: OFFICIAL EGO Rail Line Ridership & Efficiency (Sep/Oct 2024 Data)'
\echo '========================================================================='
SELECT rl.line_code,
       rl.line_name,
       rl.mode,
       count(DISTINCT rs.station_id)                                   AS stations,
       round(sum(rr.avg_daily_pax))::int                               AS total_daily_pax,
       round(avg(rr.avg_daily_pax))::int                               AS avg_pax_per_station,
       round(avg(rr.avg_daily_trips)::numeric, 1)                      AS avg_daily_trips,
       round(avg(rr.pax_per_trip)::numeric, 1)                         AS avg_pax_per_trip
  FROM rail_line rl
  JOIN rail_station rs ON rs.line_id = rl.line_id
  JOIN ridership_record rr ON rr.station_id = rs.station_id
                          AND rr.data_source = 'EGO_OFFICIAL'
 GROUP BY rl.line_id, rl.line_code, rl.line_name, rl.mode
 ORDER BY total_daily_pax DESC;

\echo ''
\echo '========================================================================='
\echo 'Q4: Station Capacity Prioritization Top 15 (2024-BASE Official EGO Pax)'
\echo '========================================================================='
SELECT rs.name                                                         AS station,
       rl.line_code,
       d.name                                                          AS district,
       cp.avg_daily_pax,
       cp.pax_per_trip,
       cp.bus_stops_500m,
       cp.bus_routes_500m,
       cp.priority_score,
       cp.priority_tier
  FROM capacity_priority cp
  JOIN rail_station rs ON rs.station_id = cp.station_id
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
 WHERE cp.eval_period = '2024-BASE'
 ORDER BY cp.priority_score DESC
 LIMIT 15;

\echo ''
\echo '========================================================================='
\echo 'Q5: Elevation-Aware Feeder Access (Real EGO Yukseklik within 500 m)'
\echo '    (Identifies hilly station catchments hardest for walking/disabled)'
\echo '========================================================================='
SELECT rs.name                                                         AS station,
       rl.line_code,
       d.name                                                          AS district,
       rs.has_elevator,
       count(bs.stop_id)                                               AS bus_stops_500m,
       round(min(bs.elevation_m)::numeric, 1)                          AS min_elev_m,
       round(max(bs.elevation_m)::numeric, 1)                          AS max_elev_m,
       round((max(bs.elevation_m) - min(bs.elevation_m))::numeric, 1)  AS elev_relief_m
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500)
                  AND bs.elevation_m IS NOT NULL
 GROUP BY rs.station_id, rs.name, rl.line_code, d.name, rs.has_elevator
HAVING count(bs.stop_id) >= 3
 ORDER BY elev_relief_m DESC
 LIMIT 12;

\echo ''
\echo '========================================================================='
\echo 'Q6: City-Wide First/Last-Mile Gap (ALL 6,957 REAL EGO Bus Stops)'
\echo '========================================================================='
SELECT d.name                                                          AS district,
       d.population,
       count(bs.stop_id)                                               AS total_ego_bus_stops,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m <= 500)    AS within_500m,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m <= 1000)   AS within_1000m,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m > 1000)    AS beyond_1000m_gap,
       round(100.0 * count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m > 1000)
             / count(bs.stop_id), 1)                                   AS gap_pct,
       round(avg(bs.dist_to_station_m)::numeric, 0)                    AS avg_dist_to_rail_m
  FROM bus_stop bs
  LEFT JOIN district d ON d.district_id = bs.district_id
 WHERE d.name IS NOT NULL
 GROUP BY d.name, d.population
HAVING count(bs.stop_id) >= 50
 ORDER BY beyond_1000m_gap DESC
 LIMIT 15;
