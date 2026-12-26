-- =============================================================================
--  Ankara Rail Transit Station Analysis  |  GMT 352 Final Project
--  queries.sql  –  6 Spatial & Analytical Queries (PostGIS 3.x)
--  Run:  psql -U postgres -d ankara_rail_transit -f sql/queries.sql
-- =============================================================================

\echo '========================================================================='
\echo 'Q1: SDG 11.2.1 Proxy - District Rail Catchment Coverage (1,000 m Buffer)'
\echo '    (UN-Habitat high-capacity transit threshold = 1 km)'
\echo '========================================================================='
WITH rail_catchment AS (
    SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(geom, 1000))) AS geom
      FROM rail_station
)
SELECT d.name                                                          AS district,
       d.population,
       count(rs.station_id)                                            AS rail_stations,
       round((ST_Area(d.geom) / 1e6)::numeric, 2)                      AS district_km2,
       round((ST_Area(ST_Intersection(d.geom, rc.geom)) / 1e6)::numeric, 2) AS covered_km2,
       round((100.0 * ST_Area(ST_Intersection(d.geom, rc.geom))
             / ST_Area(d.geom))::numeric, 2)                           AS area_covered_pct
  FROM district d
  CROSS JOIN rail_catchment rc
  LEFT JOIN rail_station rs ON rs.district_id = d.district_id
 WHERE ST_Intersects(d.geom, rc.geom)
 GROUP BY d.district_id, d.name, d.population, d.geom, rc.geom
 ORDER BY rail_stations DESC, area_covered_pct DESC;

\echo ''
\echo '========================================================================='
\echo 'Q2: Multi-Modal Accessibility - Bus Stops within 300 m and 500 m per Station'
\echo '========================================================================='
SELECT rs.name                                                         AS station,
       rl.line_code,
       d.name                                                          AS district,
       rs.is_transfer_hub,
       count(bs.stop_id) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 300)) AS bus_stops_300m,
       count(bs.stop_id) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 500)) AS bus_stops_500m,
       round(avg(bs.dist_to_station_m) FILTER (WHERE ST_DWithin(bs.geom, rs.geom, 500))::numeric, 1)
                                                                       AS avg_feeder_dist_m
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  LEFT JOIN bus_stop bs ON ST_DWithin(bs.geom, rs.geom, 500)
 GROUP BY rs.station_id, rs.name, rl.line_code, d.name, rs.is_transfer_hub
 ORDER BY bus_stops_500m DESC, bus_stops_300m DESC
 LIMIT 15;

\echo ''
\echo '========================================================================='
\echo 'Q3: Peak Passenger Density & Load Factor by Rail Line (2026 Annual)'
\echo '========================================================================='
SELECT rl.line_code,
       rl.line_name,
       rl.mode,
       count(DISTINCT rs.station_id)                                   AS stations,
       round(avg(rr.boardings + rr.alightings) FILTER (WHERE rr.time_band IN ('AM_PEAK','PM_PEAK')))::int
                                                                       AS avg_monthly_peak_pax,
       round(avg(rr.load_factor) FILTER (WHERE rr.time_band IN ('AM_PEAK','PM_PEAK'))::numeric, 3)
                                                                       AS avg_peak_load_factor,
       round(max(rr.load_factor)::numeric, 3)                          AS max_load_factor
  FROM rail_line rl
  JOIN rail_station rs ON rs.line_id = rl.line_id
  JOIN ridership_record rr ON rr.station_id = rs.station_id
 GROUP BY rl.line_id, rl.line_code, rl.line_name, rl.mode
 ORDER BY avg_peak_load_factor DESC;

\echo ''
\echo '========================================================================='
\echo 'Q4: Q4-2026 Station Capacity Prioritization Top 15 (CRITICAL / HIGH)'
\echo '========================================================================='
SELECT rs.name                                                         AS station,
       rl.line_code,
       d.name                                                          AS district,
       cp.avg_daily_pax,
       cp.peak_load_factor,
       cp.bus_stops_500m,
       cp.open_alerts,
       cp.priority_score,
       cp.priority_tier
  FROM capacity_priority cp
  JOIN rail_station rs ON rs.station_id = cp.station_id
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
 WHERE cp.eval_quarter = '2026-Q4'
 ORDER BY cp.priority_score DESC
 LIMIT 15;

\echo ''
\echo '========================================================================='
\echo 'Q5: Accessibility Equity - Stations Lacking Elevator or Tactile Paving'
\echo '========================================================================='
SELECT rs.name                                                         AS station,
       rl.line_code,
       d.name                                                          AS district,
       rs.has_elevator,
       rs.has_tactile_paving,
       cp.avg_daily_pax,
       cp.priority_tier
  FROM rail_station rs
  JOIN rail_line rl ON rl.line_id = rs.line_id
  LEFT JOIN district d ON d.district_id = rs.district_id
  LEFT JOIN capacity_priority cp ON cp.station_id = rs.station_id AND cp.eval_quarter = '2026-Q4'
 WHERE rs.has_elevator = FALSE OR rs.has_tactile_paving = FALSE
 ORDER BY cp.avg_daily_pax DESC NULLS LAST;

\echo ''
\echo '========================================================================='
\echo 'Q6: First/Last-Mile Gap - Bus Stops > 1,000 m from Nearest Rail Station'
\echo '========================================================================='
SELECT d.name                                                          AS district,
       count(bs.stop_id)                                               AS total_bus_stops,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m <= 500)    AS within_500m,
       count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m > 1000)    AS beyond_1000m_gap,
       round(100.0 * count(bs.stop_id) FILTER (WHERE bs.dist_to_station_m > 1000)
             / count(bs.stop_id), 1)                                   AS gap_pct,
       round(avg(bs.dist_to_station_m)::numeric, 1)                    AS avg_dist_to_rail_m
  FROM bus_stop bs
  LEFT JOIN district d ON d.district_id = bs.district_id
 GROUP BY d.name
 ORDER BY beyond_1000m_gap DESC;
