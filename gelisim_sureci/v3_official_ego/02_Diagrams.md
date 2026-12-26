# Ankara Rail Transit Station Analysis (v3 – Official EGO Data) — Diagrams

**Course:** Hacettepe University · GMT 352 – Geographical Information Systems, Final Project
**Target DBMS:** PostgreSQL 15+ / PostGIS 3.x · **Storage CRS:** EPSG:32636 (WGS 84 / UTM 36N)
**Real Data:** Official EGO Metro (Oct 2024, 43 stations) + Ankaray (Sep 2024, 11 stations) + **6,957 real EGO bus stops** (`bus_stops.gpkg`) + 25 OSM Ankara districts

---

## 1. Entity–Relationship Diagram (7 Entities)

```mermaid
erDiagram
    DISTRICT ||--o{ RAIL_STATION : "contains (ST_Intersects)"
    DISTRICT ||--o{ BUS_STOP : "contains (ST_Intersects)"
    RAIL_LINE ||--|{ RAIL_STATION : serves
    RAIL_STATION |o--o{ BUS_STOP : "is nearest hub for (KNN)"
    RAIL_STATION ||--o{ RIDERSHIP_RECORD : "records EGO demand"
    RAIL_STATION ||--o{ SERVICE_ALERT : experiences
    RAIL_STATION ||--o{ CAPACITY_PRIORITY : "is ranked by"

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
    RIDERSHIP_RECORD {
        bigint record_id PK
        int station_id FK
        date obs_month
        numeric avg_daily_pax "official EGO or simulated"
        numeric avg_daily_trips "official EGO Excel"
        numeric pax_per_trip "generated column"
        varchar data_source "EGO_OFFICIAL | SIMULATED"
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
        varchar eval_period "2024-BASE | 2026-Q1..Q4"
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

    subgraph SYS["Ankara Rail Transit GIS (v3 - EGO Data)"]
        UC1(["UC1 Find nearest rail station and feeder bus routes"])
        UC2(["UC2 Check elevator, tactile paving & stop elevation"])
        UC3(["UC3 Report crowding or facility outage"])
        UC4(["UC4 Validate alert and assign action"])
        UC5(["UC5 View official EGO pax/trip & priority tiers"])
        UC6(["UC6 Dispatch extra trains / adjust headways"])
        UC7(["UC7 Import EGO Excel, bus_stops.gpkg & OSM"])
        UC8(["UC8 Compute SDG 11.2.1 coverage & feeder gaps"])
        UC9(["UC9 Export aggregated QGIS GeoPackage"])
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

    UC6 -. include .-> UC5
    UC8 -. include .-> UC7
    UC4 -. extend .-> UC3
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

## 4. Sequence Diagram — Real EGO Data Load & Priority Calculation

```mermaid
sequenceDiagram
    autonumber
    actor G as GIS Analyst
    participant ETL as Python ETL Script
    participant DB as PostgreSQL / PostGIS
    actor P as Transit Planner

    G->>ETL: Run 02_load_and_generate.py (EGO Excel + bus_stops.gpkg + OSM)
    ETL->>DB: INSERT 25 districts + 54 official EGO rail stations
    activate DB
    DB->>DB: trg_station_enrich assigns district_id (ST_Intersects)
    ETL->>DB: INSERT 6,957 real EGO bus stops
    DB->>DB: trg_bus_stop_enrich computes nearest_station_id & distance (KNN <->)
    ETL->>DB: INSERT official EGO ridership (Sep/Oct 2024) + simulated series
    DB->>DB: GENERATED column computes pax_per_trip
    deactivate DB

    P->>DB: SELECT compute_capacity_priorities('2024-BASE', '2024-09-01', '2024-10-31')
    DB->>DB: Combine EGO pax + pax/trip + 500m EGO bus stops & routes + alerts
    DB-->>P: 54 stations ranked (CRITICAL / HIGH / MEDIUM / LOW)
```
