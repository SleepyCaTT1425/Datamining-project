-- Star Schema DDL (DuckDB / SQLite compatible)
-- generate จาก 03_Data_Warehouse/build_schema_doc.py -- ห้ามแก้ไฟล์นี้โดยตรง

-- dim_date: 1 แถว = 1 วัน
CREATE TABLE IF NOT EXISTS dim_date (
    date_key                   INTEGER PRIMARY KEY,
    full_date                  DATE,
    year                       SMALLINT,
    quarter                    SMALLINT,
    month                      SMALLINT,
    month_name                 VARCHAR(12),
    day_of_month               SMALLINT,
    day_of_week                SMALLINT,
    day_name                   VARCHAR(10),
    week_of_year               SMALLINT,
    is_weekend                 BOOLEAN,
    season_year                SMALLINT,
    season_phase               VARCHAR(12)
);

-- dim_driver: 1 แถว = นักขับ 1 คน
CREATE TABLE IF NOT EXISTS dim_driver (
    driver_key                 INTEGER PRIMARY KEY,
    driver_id                  INTEGER,
    driver_ref                 VARCHAR(30),
    driver_code                CHAR(3),
    full_name                  VARCHAR(60),
    nationality                VARCHAR(30),
    date_of_birth              DATE,
    permanent_number           SMALLINT,
    headshot_url               VARCHAR(200),
    has_openf1_data            BOOLEAN
);

-- dim_constructor: 1 แถว = 1 ทีมใน 1 ยุค
CREATE TABLE IF NOT EXISTS dim_constructor (
    constructor_key            INTEGER PRIMARY KEY,
    constructor_id             INTEGER,
    constructor_name           VARCHAR(60),
    team_lineage_key           INTEGER,
    team_lineage_name          VARCHAR(60),
    era_seq                    SMALLINT,
    era_start_year             SMALLINT,
    era_end_year               SMALLINT,
    nationality                VARCHAR(30),
    is_current                 BOOLEAN
);

-- dim_circuit: 1 แถว = 1 สนาม
CREATE TABLE IF NOT EXISTS dim_circuit (
    circuit_key                INTEGER PRIMARY KEY,
    circuit_id                 INTEGER,
    circuit_ref                VARCHAR(30),
    circuit_name               VARCHAR(80),
    city                       VARCHAR(40),
    country                    VARCHAR(40),
    continent                  VARCHAR(20),
    latitude                   DECIMAL(9,6),
    longitude                  DECIMAL(9,6),
    altitude_m                 SMALLINT,
    openf1_location            VARCHAR(40)
);

-- dim_race: 1 แถว = 1 การแข่งขัน (Grand Prix)
CREATE TABLE IF NOT EXISTS dim_race (
    race_key                   INTEGER PRIMARY KEY,
    race_id                    INTEGER,
    season_year                SMALLINT,
    round_no                   SMALLINT,
    race_name                  VARCHAR(60),
    race_datetime_utc          TIMESTAMP,
    is_sprint_weekend          BOOLEAN,
    total_laps                 SMALLINT,
    openf1_meeting_key         INTEGER,
    openf1_session_key         INTEGER,
    ergast_verified            BOOLEAN,
    ergast_race_url            VARCHAR(300)
);

-- dim_status: 1 แถว = 1 สถานะ
CREATE TABLE IF NOT EXISTS dim_status (
    status_key                 INTEGER PRIMARY KEY,
    status_id                  INTEGER,
    status_text                VARCHAR(40),
    status_group               VARCHAR(24),
    is_finished                BOOLEAN,
    is_mechanical_failure      BOOLEAN
);

-- dim_tyre: 1 แถว = 1 ชนิดยาง
CREATE TABLE IF NOT EXISTS dim_tyre (
    tyre_key                   INTEGER PRIMARY KEY,
    compound                   VARCHAR(16),
    compound_group             VARCHAR(10),
    is_slick                   BOOLEAN,
    relative_softness          SMALLINT
);

-- dim_weather: 1 แถว = 1 ชุดเงื่อนไขสภาพอากาศที่เป็นไปได้
CREATE TABLE IF NOT EXISTS dim_weather (
    weather_key                INTEGER PRIMARY KEY,
    track_condition            VARCHAR(10),
    air_temp_band              VARCHAR(12),
    track_temp_band            VARCHAR(12),
    is_rain_affected           BOOLEAN,
    is_night_race              BOOLEAN
);

-- fact_race_result: 1 แถว = ผลการลงแข่งของนักขับ 1 คน ด้วยรถ 1 คัน ใน 1 การแข่งขัน
CREATE TABLE IF NOT EXISTS fact_race_result (
    race_result_key            BIGINT PRIMARY KEY,
    result_id                  INTEGER,
    date_key                   INTEGER NOT NULL,
    race_key                   INTEGER NOT NULL,
    driver_key                 INTEGER NOT NULL,
    constructor_key            INTEGER NOT NULL,
    circuit_key                INTEGER NOT NULL,
    status_key                 INTEGER NOT NULL,
    weather_key                INTEGER NOT NULL,
    driver_number              INTEGER,
    grid_position              SMALLINT,
    finish_position            SMALLINT,
    positions_gained           SMALLINT,
    points                     DECIMAL(5,2),
    laps_completed             SMALLINT,
    race_time_ms               BIGINT,
    gap_to_winner_ms           BIGINT,
    fastest_lap_ms             INTEGER,
    fastest_lap_speed_kph      DECIMAL(6,3),
    is_classified              BOOLEAN,
    is_win                     BOOLEAN,
    is_podium                  BOOLEAN,
    is_points_finish           BOOLEAN,
    is_dnf                     BOOLEAN,
    started_from_pitlane       BOOLEAN,
    FOREIGN KEY (date_key) REFERENCES dim_date(date_key),
    FOREIGN KEY (race_key) REFERENCES dim_race(race_key),
    FOREIGN KEY (driver_key) REFERENCES dim_driver(driver_key),
    FOREIGN KEY (constructor_key) REFERENCES dim_constructor(constructor_key),
    FOREIGN KEY (circuit_key) REFERENCES dim_circuit(circuit_key),
    FOREIGN KEY (status_key) REFERENCES dim_status(status_key),
    FOREIGN KEY (weather_key) REFERENCES dim_weather(weather_key)
);

-- fact_pit_stop: 1 แถว = การเข้าพิท 1 ครั้ง ของนักขับ 1 คน ใน 1 การแข่งขัน
CREATE TABLE IF NOT EXISTS fact_pit_stop (
    pit_stop_key               BIGINT PRIMARY KEY,
    date_key                   INTEGER NOT NULL,
    race_key                   INTEGER NOT NULL,
    driver_key                 INTEGER NOT NULL,
    constructor_key            INTEGER NOT NULL,
    circuit_key                INTEGER NOT NULL,
    tyre_key                   INTEGER NOT NULL,
    weather_key                INTEGER NOT NULL,
    stop_number                SMALLINT,
    lap_number                 SMALLINT,
    pit_duration_ms            INTEGER,
    pit_duration_sec           DECIMAL(8,3),
    openf1_pit_duration_sec    DECIMAL(8,3),
    pit_duration_delta_ms      INTEGER,
    is_openf1_verified         BOOLEAN,
    is_valid_pitstop           BOOLEAN,
    tyre_age_at_start_laps     SMALLINT,
    stint_length_laps          SMALLINT,
    race_progress_pct          DECIMAL(5,2),
    FOREIGN KEY (date_key) REFERENCES dim_date(date_key),
    FOREIGN KEY (race_key) REFERENCES dim_race(race_key),
    FOREIGN KEY (driver_key) REFERENCES dim_driver(driver_key),
    FOREIGN KEY (constructor_key) REFERENCES dim_constructor(constructor_key),
    FOREIGN KEY (circuit_key) REFERENCES dim_circuit(circuit_key),
    FOREIGN KEY (tyre_key) REFERENCES dim_tyre(tyre_key),
    FOREIGN KEY (weather_key) REFERENCES dim_weather(weather_key)
);

-- fact_driver_standing_snapshot: 1 แถว = อันดับสะสมของนักขับ 1 คน หลังจบการแข่งขัน 1 รอบ
CREATE TABLE IF NOT EXISTS fact_driver_standing_snapshot (
    driver_standing_snapshot_key BIGINT PRIMARY KEY,
    date_key                   INTEGER NOT NULL,
    race_key                   INTEGER NOT NULL,
    driver_key                 INTEGER NOT NULL,
    championship_position      SMALLINT,
    championship_points        DECIMAL(8,2),
    championship_wins          SMALLINT,
    FOREIGN KEY (date_key) REFERENCES dim_date(date_key),
    FOREIGN KEY (race_key) REFERENCES dim_race(race_key),
    FOREIGN KEY (driver_key) REFERENCES dim_driver(driver_key)
);

-- fact_constructor_standing_snapshot: 1 แถว = อันดับสะสมของทีม 1 ทีม หลังจบการแข่งขัน 1 รอบ
CREATE TABLE IF NOT EXISTS fact_constructor_standing_snapshot (
    constructor_standing_snapshot_key BIGINT PRIMARY KEY,
    date_key                   INTEGER NOT NULL,
    race_key                   INTEGER NOT NULL,
    constructor_key            INTEGER NOT NULL,
    championship_position      SMALLINT,
    championship_points        DECIMAL(8,2),
    championship_wins          SMALLINT,
    FOREIGN KEY (date_key) REFERENCES dim_date(date_key),
    FOREIGN KEY (race_key) REFERENCES dim_race(race_key),
    FOREIGN KEY (constructor_key) REFERENCES dim_constructor(constructor_key)
);
