-- =============================================================================
--  Ankara Rail Transit Station Analysis (v3 – Official EGO Data Integrated)
--  GMT 352 Final Project  |  PostgreSQL 15+ / PostGIS 3.x  (CRS: EPSG:32636)
--  7 normalised entities supporting UN SDG 11.2.1 (Public Transport Access)
--
--  Run:  psql -U postgres -d ankara_rail_v3 -f sql/schema.sql
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS postgis;
SET client_min_messages = warning;

DROP TABLE IF EXISTS capacity_priority, service_alert, ridership_record,
                     bus_stop, rail_station, rail_line, district CASCADE;

-- 1. DISTRICT (25 real OSM Ankara districts, admin_level=6, ODbL)
CREATE TABLE district (
    district_id     SERIAL PRIMARY KEY,
    osm_id          BIGINT UNIQUE,
    name            VARCHAR(100) NOT NULL UNIQUE,
    population      INTEGER CHECK (population IS NULL OR population >= 0),
    geom            geometry(MultiPolygon, 32636) NOT NULL
);
CREATE INDEX district_geom_gix ON district USING GIST (geom);

-- 2. RAIL_LINE (5 official Ankara rail lines: M1, M2, M3, M4, A1)
CREATE TABLE rail_line (
    line_id          SERIAL PRIMARY KEY,
    line_code        VARCHAR(10) NOT NULL UNIQUE,
    line_name        VARCHAR(120) NOT NULL,
    mode             VARCHAR(20)  NOT NULL CHECK (mode IN ('metro','light_rail')),
    length_km        NUMERIC(5,2) NOT NULL CHECK (length_km > 0),
    train_capacity   INTEGER      NOT NULL CHECK (train_capacity > 0),
    peak_headway_min NUMERIC(4,1) NOT NULL CHECK (peak_headway_min > 0)
);

-- 3. RAIL_STATION (54 official EGO Metro & Ankaray stations, OSM coordinates)
CREATE TABLE rail_station (
    station_id          SERIAL PRIMARY KEY,
    osm_id              BIGINT,
    name                VARCHAR(120) NOT NULL,
    line_id             INTEGER NOT NULL REFERENCES rail_line(line_id),
    district_id         INTEGER REFERENCES district(district_id),     -- auto by trigger
    ego_address         TEXT,                                         -- official EGO Excel
    ego_district        VARCHAR(60),                                  -- official EGO Excel
    is_transfer_hub     BOOLEAN NOT NULL DEFAULT FALSE,
    has_elevator        BOOLEAN NOT NULL DEFAULT TRUE,
    has_tactile_paving  BOOLEAN NOT NULL DEFAULT TRUE,
    platform_capacity   INTEGER NOT NULL CHECK (platform_capacity > 0),
    latitude            NUMERIC(10,7),
    longitude           NUMERIC(10,7),
    geom                geometry(Point, 32636) NOT NULL,
    CONSTRAINT rail_station_uq UNIQUE (name, line_id)
);
CREATE INDEX rail_station_geom_gix ON rail_station USING GIST (geom);
CREATE INDEX rail_station_line_idx ON rail_station (line_id);

-- 4. BUS_STOP (6,957 REAL EGO bus stops from bus_stops.gpkg)
CREATE TABLE bus_stop (
    stop_id            SERIAL PRIMARY KEY,
    stop_code          VARCHAR(30) UNIQUE,                            -- EGO 'adi' code
    location_text      TEXT,                                          -- cleaned UTF-8 'yeri'
    bus_lines          TEXT,                                          -- EGO 'hatlar' CSV
    route_count        SMALLINT NOT NULL DEFAULT 0 CHECK (route_count >= 0),
    elevation_m        NUMERIC(6,1),                                  -- EGO 'yukseklik' (m)
    district_id        INTEGER REFERENCES district(district_id),      -- auto by trigger
    nearest_station_id INTEGER REFERENCES rail_station(station_id),   -- auto by trigger (KNN)
    dist_to_station_m  NUMERIC(8,1) CHECK (dist_to_station_m >= 0),   -- auto ST_Distance
    geom               geometry(Point, 32636) NOT NULL
);
CREATE INDEX bus_stop_geom_gix    ON bus_stop USING GIST (geom);
CREATE INDEX bus_stop_station_idx ON bus_stop (nearest_station_id);
CREATE INDEX bus_stop_dist_idx    ON bus_stop (district_id);

-- 5. RIDERSHIP_RECORD (Real EGO Sep/Oct 2024 baseline + scaled monthly series)
CREATE TABLE ridership_record (
    record_id          BIGSERIAL PRIMARY KEY,
    station_id         INTEGER NOT NULL REFERENCES rail_station(station_id) ON DELETE CASCADE,
    obs_month          DATE    NOT NULL,
    avg_daily_pax      NUMERIC(10,1) NOT NULL CHECK (avg_daily_pax >= 0),
    avg_daily_trips    NUMERIC(7,1) CHECK (avg_daily_trips IS NULL OR avg_daily_trips > 0),
    pax_per_trip       NUMERIC(8,2) GENERATED ALWAYS AS
                       (round((avg_daily_pax / NULLIF(avg_daily_trips, 0))::numeric, 2)) STORED,
    data_source        VARCHAR(20) NOT NULL CHECK (data_source IN ('EGO_OFFICIAL','SIMULATED')),
    CONSTRAINT ridership_uq UNIQUE (station_id, obs_month)
);
CREATE INDEX ridership_station_idx ON ridership_record (station_id, obs_month);
CREATE INDEX ridership_source_idx  ON ridership_record (data_source);

-- 6. SERVICE_ALERT (Operational crowding / accessibility / headway incidents)
CREATE TABLE service_alert (
    alert_id           BIGSERIAL PRIMARY KEY,
    station_id         INTEGER NOT NULL REFERENCES rail_station(station_id) ON DELETE CASCADE,
    alert_type         VARCHAR(25) NOT NULL
                       CHECK (alert_type IN ('OVERCROWDING','ELEVATOR_OUTAGE','HEADWAY_DELAY','FEEDER_GAP')),
    severity           SMALLINT NOT NULL CHECK (severity BETWEEN 1 AND 5),
    status             VARCHAR(15) NOT NULL DEFAULT 'detected'
                       CHECK (status IN ('detected','validated','scheduled','in_action','resolved','closed')),
    reported_at        TIMESTAMPTZ NOT NULL,
    resolved_at        TIMESTAMPTZ,
    action_note        TEXT,
    CONSTRAINT chk_alert_time CHECK (resolved_at IS NULL OR resolved_at >= reported_at)
);
CREATE INDEX service_alert_st_idx ON service_alert (station_id, status);

-- 7. CAPACITY_PRIORITY (Computed station priority scores per period/quarter)
CREATE TABLE capacity_priority (
    priority_id        BIGSERIAL PRIMARY KEY,
    station_id         INTEGER NOT NULL REFERENCES rail_station(station_id) ON DELETE CASCADE,
    eval_period        VARCHAR(12) NOT NULL,                          -- e.g. '2024-BASE', '2026-Q4'
    avg_daily_pax      INTEGER NOT NULL CHECK (avg_daily_pax >= 0),
    pax_per_trip       NUMERIC(8,2),
    bus_stops_500m     INTEGER NOT NULL CHECK (bus_stops_500m >= 0),
    bus_routes_500m    INTEGER NOT NULL CHECK (bus_routes_500m >= 0),
    open_alerts        INTEGER NOT NULL DEFAULT 0,
    priority_score     NUMERIC(6,2) NOT NULL,
    priority_tier      VARCHAR(10) NOT NULL CHECK (priority_tier IN ('CRITICAL','HIGH','MEDIUM','LOW')),
    computed_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT capacity_priority_uq UNIQUE (station_id, eval_period)
);

-- =============================================================================
-- Triggers & Functions
-- =============================================================================

-- Auto-assign district_id on RAIL_STATION insert
CREATE OR REPLACE FUNCTION fn_station_enrich() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    SELECT d.district_id INTO NEW.district_id
      FROM district d
     WHERE ST_Intersects(d.geom, NEW.geom)
     LIMIT 1;
    RETURN NEW;
END $$;

CREATE TRIGGER trg_station_enrich
BEFORE INSERT OR UPDATE OF geom ON rail_station
FOR EACH ROW EXECUTE FUNCTION fn_station_enrich();

-- Auto-assign district_id, nearest rail station & metric distance on BUS_STOP insert
CREATE OR REPLACE FUNCTION fn_bus_stop_enrich() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    SELECT d.district_id INTO NEW.district_id
      FROM district d
     WHERE ST_Intersects(d.geom, NEW.geom)
     LIMIT 1;

    SELECT rs.station_id, round(ST_Distance(NEW.geom, rs.geom)::numeric, 1)
      INTO NEW.nearest_station_id, NEW.dist_to_station_m
      FROM rail_station rs
     ORDER BY rs.geom <-> NEW.geom
     LIMIT 1;
    RETURN NEW;
END $$;

CREATE TRIGGER trg_bus_stop_enrich
BEFORE INSERT OR UPDATE OF geom ON bus_stop
FOR EACH ROW EXECUTE FUNCTION fn_bus_stop_enrich();

-- Compute station capacity priority scores using real EGO ridership + real EGO feeder bus stops
-- Formula (max ~100):
--   Demand Index (0-45) + Load Intensity (0-25) + Feeder Gap Penalty (2-15) + Open Alerts (0-15)
CREATE OR REPLACE FUNCTION compute_capacity_priorities(p_period VARCHAR, p_start DATE, p_end DATE)
RETURNS INTEGER LANGUAGE plpgsql AS $$
DECLARE n INTEGER;
BEGIN
    WITH stats AS (
        SELECT rs.station_id,
               round(COALESCE(avg(rr.avg_daily_pax), 0))::int AS avg_pax,
               round(COALESCE(avg(rr.pax_per_trip), 0)::numeric, 2) AS avg_ppt,
               (SELECT count(*) FROM bus_stop bs WHERE ST_DWithin(bs.geom, rs.geom, 500))::int AS bus_500m,
               (SELECT COALESCE(sum(bs.route_count), 0) FROM bus_stop bs WHERE ST_DWithin(bs.geom, rs.geom, 500))::int AS routes_500m,
               (SELECT count(*) FROM service_alert sa
                 WHERE sa.station_id = rs.station_id
                   AND sa.reported_at >= p_start AND sa.reported_at < p_end + 1
                   AND sa.status NOT IN ('resolved','closed'))::int AS open_alerts
          FROM rail_station rs
          LEFT JOIN ridership_record rr ON rr.station_id = rs.station_id
                                       AND rr.obs_month BETWEEN p_start AND p_end
         GROUP BY rs.station_id
    ),
    scored AS (
        SELECT s.*,
               round((
                   (s.avg_pax::numeric / NULLIF(max(s.avg_pax) OVER (), 0)) * 45.0
                   + (s.avg_ppt / NULLIF(max(s.avg_ppt) OVER (), 0)) * 25.0
                   + (CASE WHEN s.bus_500m < 5 THEN 15.0 WHEN s.bus_500m < 12 THEN 8.0 ELSE 2.0 END)
                   + LEAST(s.open_alerts * 3.0, 15.0)
               )::numeric, 2) AS p_score
          FROM stats s
    )
    INSERT INTO capacity_priority(station_id, eval_period, avg_daily_pax, pax_per_trip,
                                  bus_stops_500m, bus_routes_500m, open_alerts,
                                  priority_score, priority_tier)
    SELECT station_id, p_period, avg_pax, avg_ppt,
           bus_500m, routes_500m, open_alerts, COALESCE(p_score, 0),
           CASE WHEN p_score >= 50 THEN 'CRITICAL'
                WHEN p_score >= 30 THEN 'HIGH'
                WHEN p_score >= 18 THEN 'MEDIUM'
                ELSE 'LOW' END
      FROM scored
    ON CONFLICT (station_id, eval_period)
    DO UPDATE SET avg_daily_pax   = EXCLUDED.avg_daily_pax,
                  pax_per_trip    = EXCLUDED.pax_per_trip,
                  bus_stops_500m  = EXCLUDED.bus_stops_500m,
                  bus_routes_500m = EXCLUDED.bus_routes_500m,
                  open_alerts     = EXCLUDED.open_alerts,
                  priority_score  = EXCLUDED.priority_score,
                  priority_tier   = EXCLUDED.priority_tier,
                  computed_at     = now();

    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN n;
END $$;
