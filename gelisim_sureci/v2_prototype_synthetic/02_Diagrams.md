# Ankara Rail Transit Station Analysis — ER & Design Diagrams

**Course:** GMT 352 – Geographical Information Systems, Final Project
**Target DBMS:** PostgreSQL 15+ / PostGIS 3.x · **Storage CRS:** EPSG:32636 (WGS 84 / UTM 36N)
**SDG Target:** UN SDG **11.2.1** (*Proportion of population with convenient access to public transport*)

---

## 1. Entity–Relationship Diagram (7 Entities)

```mermaid
erDiagram
    DISTRICT ||--o{ RAIL_STATION : "contains (ST_Intersects)"
    DISTRICT ||--o{ BUS_STOP : "contains (ST_Intersects)"
    RAIL_LINE ||--|{ RAIL_STATION : serves
    RAIL_STATION |o--o{ BUS_STOP : "is nearest hub for"
    RAIL_STATION ||--o{ RIDERSHIP_RECORD : "records demand"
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
        bigint osm_id UK
        varchar name
        int line_id FK
        int district_id FK "auto by trigger"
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
        bigint osm_id UK
        varchar name
        varchar stop_ref
        boolean has_shelter
        int district_id FK "auto by trigger"
        int nearest_station_id FK "auto via KNN"
        numeric dist_to_station_m "auto ST_Distance"
        geometry geom "Point, EPSG 32636"
    }
    RIDERSHIP_RECORD {
        bigint record_id PK
        int station_id FK
        date obs_month
        varchar time_band "AM_PEAK | PM_PEAK | OFF_PEAK"
        int boardings
        int alightings
        int train_trips
        numeric load_factor "generated column"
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
        varchar eval_quarter "e.g. 2026-Q4"
        int avg_daily_pax
        numeric peak_load_factor
        int bus_stops_500m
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
    OPS(("Station Operations Officer"))
    PLN(("EGO Transit Planner"))
    GIS(("GIS / Urban Analyst"))
    ADM(("System Admin"))

    subgraph SYS["Ankara Rail Transit Decision-Support System"]
        UC1(["UC1 Query nearest rail station and feeder bus stops"])
        UC2(["UC2 Check station accessibility: elevator / tactile"])
        UC3(["UC3 Report crowding or facility outage"])
        UC4(["UC4 Validate alert and schedule response"])
        UC5(["UC5 View peak load factor and priority tiers"])
        UC6(["UC6 Dispatch extra peak trains / adjust headways"])
        UC7(["UC7 Import OSM stations, bus stops, districts"])
        UC8(["UC8 Compute SDG 11.2.1 catchment and priority scores"])
        UC9(["UC9 Export aggregated open transit metrics"])
        UC10(["UC10 Manage roles, KVKK anonymisation, backups"])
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

## 3. State-Machine Diagram — `SERVICE_ALERT` & Capacity Intervention Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Detected : sensor threshold or commuter report
    Detected --> Validated : operations officer confirms
    Detected --> Closed : false alarm
    Validated --> Scheduled : action plan assigned (extra train / repair)
    Scheduled --> InAction : crew or extra train dispatched
    InAction --> Resolved : load factor normalized or repair verified
    InAction --> Scheduled : escalation / reschedule needed
    Resolved --> Closed : post-incident QA passed (24h)
    Closed --> [*]
```

---

## 4. Sequence Diagram — Quarterly Priority Computation & Peak Train Dispatch

```mermaid
sequenceDiagram
    autonumber
    actor P as EGO Transit Planner
    participant UI as Planning Dashboard
    participant API as Transit API
    participant DB as PostgreSQL / PostGIS
    actor O as Station Operations Officer

    P->>UI: Request Q4 2026 Capacity Priority Ranking
    UI->>API: POST /priorities/compute?quarter=2026-Q4
    API->>DB: SELECT compute_capacity_priorities('2026-Q4', '2026-10-01', '2026-12-31')
    activate DB
    DB->>DB: Aggregate ridership_record (avg daily pax, peak load_factor)
    DB->>DB: Spatial count of bus_stop within ST_DWithin(geom, 500m)
    DB->>DB: Count open service_alert rows per station
    DB->>DB: UPSERT capacity_priority (CRITICAL / HIGH / MEDIUM / LOW)
    DB-->>API: 54 stations ranked
    deactivate DB
    API-->>UI: Priority GeoJSON + KPI table

    alt Station tier == CRITICAL (peak load_factor > 1.0)
        P->>UI: Create peak-hour capacity action
        UI->>API: POST /alerts (OVERCROWDING, severity=5)
        API->>DB: INSERT INTO service_alert (status='validated')
        API-->>O: Dispatch extra trainset on peak headway
        O->>API: PATCH /alerts/{id} status='resolved'
        API->>DB: UPDATE service_alert SET resolved_at = now()
    end
```
