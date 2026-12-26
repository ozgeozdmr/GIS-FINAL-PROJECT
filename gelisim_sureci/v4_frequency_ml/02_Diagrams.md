# Ankara Rail Transit Station Analysis (v4 – Frequency, Seasonality & ML) — Diagrams

**Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
**Target DBMS:** PostgreSQL 15+ / PostGIS 3.x · **Storage CRS:** EPSG:32636 (WGS 84 / UTM 36N)
**Entities:** 9 normalised tables + 2 analytical views (`v_bus_stop_route_freq`, `v_mode_seasonality`)

---

## 1. Entity–Relationship Diagram (9 Entities)

```mermaid
erDiagram
    DISTRICT ||--o{ RAIL_STATION : "contains (ST_Intersects)"
    DISTRICT ||--o{ BUS_STOP : "contains (ST_Intersects)"
    RAIL_LINE ||--|{ RAIL_STATION : serves
    RAIL_STATION |o--o{ BUS_STOP : "is nearest hub for (KNN)"
    RAIL_STATION ||--o{ RIDERSHIP_RECORD : "records EGO demand"
    RAIL_STATION ||--o{ SERVICE_ALERT : experiences
    RAIL_STATION ||--o{ CAPACITY_PRIORITY : "is ranked by"
    BUS_STOP }o..o{ TRANSIT_SCHEDULE : "matches route_code (v_bus_stop_route_freq)"
    MONTHLY_MODE_RIDERSHIP ||..o{ RIDERSHIP_RECORD : "provides seasonality index"

    DISTRICT {
        int district_id PK
        bigint osm_id UK
        varchar name UK
        int population
        geometry geom "MultiPolygon, EPSG 32636"
    }
    RAIL_LINE {
        int line_id PK
        varchar line_code UK "M1 | M2 | M3 | M4 | A1"
        varchar line_name
        varchar mode "metro | light_rail"
        numeric length_km
        int train_capacity
        numeric peak_headway_min
        numeric osm_length_km "from OSM geometry"
        geometry geom "MultiLineString, EPSG 32636"
    }
    RAIL_STATION {
        int station_id PK
        bigint osm_id
        varchar name
        int line_id FK
        int district_id FK "auto by trigger"
        text ego_address "official EGO Excel"
        varchar ego_district "official EGO Excel"
        boolean is_transfer_hub
        boolean has_elevator
        boolean has_tactile_paving
        varchar osm_wheelchair "yes | limited | no | unknown"
        int platform_capacity
        numeric latitude
        numeric longitude
        geometry geom "Point, EPSG 32636"
    }
    BUS_STOP {
        int stop_id PK
        varchar stop_code UK "EGO adi"
        text location_text "UTF-8 cleaned yeri"
        text bus_lines "EGO hatlar CSV"
        smallint route_count
        numeric elevation_m "EGO yukseklik"
        int district_id FK "auto by trigger"
        int nearest_station_id FK "auto KNN"
        numeric dist_to_station_m "auto ST_Distance"
        geometry geom "Point, EPSG 32636"
    }
    TRANSIT_SCHEDULE {
        varchar route_code PK "e.g. A1-D, 101, 598-1"
        varchar route_name
        varchar service_mode "BUS | METRO | ANKARAY"
        text origin
        text destination
        smallint duration_min
        smallint stop_count
        smallint weekday_trips
        smallint sat_trips
        smallint sun_trips
        numeric avg_daily_trips "weighted (5*wk+sat+sun)/7"
        text source_url
    }
    MONTHLY_MODE_RIDERSHIP {
        int record_id PK
        date obs_month
        varchar transport_mode "raw EGO label"
        varchar mode_group "harmonised mode"
        bigint total_monthly_pax
        varchar data_source "EGO_OFFICIAL"
        varchar source_file
    }
    RIDERSHIP_RECORD {
        bigint record_id PK
        int station_id FK
        date obs_month
        numeric avg_daily_pax "official EGO or scaled"
        numeric avg_daily_trips "official or A1 proxy"
        numeric pax_per_trip "generated column"
        numeric seasonal_index "vs baseline month"
        varchar data_source "EGO_OFFICIAL | EGO_SCALED_SEASONAL"
        varchar trips_source "EGO_OFFICIAL | EGO_TIMETABLE_PROXY"
    }
    SERVICE_ALERT {
        bigint alert_id PK
        int station_id FK
        varchar alert_type "OVERCROWDING | ELEVATOR_OUTAGE | HEADWAY_DELAY | FEEDER_GAP"
        smallint severity "1 - 5"
        varchar status "detected | validated | scheduled | in_action | resolved | closed"
        timestamptz reported_at
        timestamptz resolved_at
        text action_note
    }
    CAPACITY_PRIORITY {
        bigint priority_id PK
        int station_id FK
        varchar eval_period "2024-BASE-V3 | 2024-BASE | 2024-Q1..Q4"
        int avg_daily_pax
        numeric pax_per_trip
        int bus_stops_500m
        int bus_routes_500m
        int open_alerts
        numeric priority_score
        varchar priority_tier "CRITICAL | HIGH | MEDIUM | LOW"
        timestamptz computed_at
    }
```

---

## 2. Use-Case Diagram

```mermaid
flowchart LR
    COM(("Commuter / Passenger"))
    OPS(("EGO Operations Officer"))
    PLN(("Transit Planner"))
    GIS(("GIS / Urban Analyst"))
    ADM(("System Admin"))

    subgraph SYS["Ankara Rail Transit GIS (v4 - Frequency & ML)"]
        UC1(["UC1 Find nearest rail station & feeder bus frequency"])
        UC2(["UC2 Check elevator, OSM wheelchair tag & elevation relief"])
        UC3(["UC3 Report crowding or facility outage"])
        UC4(["UC4 Validate alert and assign action"])
        UC5(["UC5 View v3 vs v4 pax/trip & priority tiers"])
        UC6(["UC6 Dispatch extra trains / adjust headways"])
        UC7(["UC7 Import EGO timetables, monthly Excel & OSM lines"])
        UC8(["UC8 Compute SDG 11.2.1 coverage, gaps & seasonality"])
        UC9(["UC9 Run K-Means (k=4) station clustering & export GPKG"])
        UC10(["UC10 Manage roles, backups & KVKK compliance"])
    end

    COM --- UC1
    COM --- UC2
    COM --- UC3
    OPS --- UC4
    OPS --- UC5
    PLN --- UC5
    PLN --- UC6
    PLN --- UC8
    GIS --- UC7
    GIS --- UC8
    GIS --- UC9
    ADM --- UC10
```

---

## 3. State-Machine Diagram — `SERVICE_ALERT` Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Detected : EGO threshold or commuter report
    Detected --> Validated : officer confirms
    Detected --> Closed : false alarm
    Validated --> Scheduled : action plan assigned
    Scheduled --> InAction : crew or extra train dispatched
    InAction --> Resolved : normalized / repaired
    InAction --> Scheduled : escalation needed
    Resolved --> Closed : post-incident QA passed
    Closed --> [*]
```

---

## 4. Sequence Diagram — v4 ETL, Priority Scoring & ML Clustering

```mermaid
sequenceDiagram
    autonumber
    actor G as GIS Analyst
    participant ETL as Python ETL (00-02)
    participant DB as PostgreSQL / PostGIS (v4)
    participant ML as K-Means (04)
    actor P as Transit Planner

    G->>ETL: Run 02_load_and_generate_v4.py
    ETL->>DB: Load districts, OSM rail lines, 54 stations, 6,957 bus stops
    ETL->>DB: Load 665 EGO timetables + 11/12 monthly mode-level Excel files
    DB->>DB: Triggers assign district_id & KNN dist_to_station_m
    DB->>DB: Populate A1 trips via A1-D/A1-G (EGO_TIMETABLE_PROXY)
    P->>DB: compute_capacity_priorities('2024-BASE-V3') & ('2024-BASE')
    DB-->>P: Fair A1 recovery (+9 to +16 ranks for top A1 hubs)
    ML->>DB: Fetch 6 standardized features per station
    ML-->>G: Export station_clusters.csv + GPKG layer + 5 300-DPI figures
```
