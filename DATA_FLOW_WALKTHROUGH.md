# Formula 1 Data Flow Walkthrough

เอกสารนี้เขียนไว้เพื่อให้สมาชิกกลุ่มเข้าใจว่า project นี้ทำอะไรกับข้อมูลบ้าง ตั้งแต่ไฟล์ดิบจนถึง Streamlit dashboard ไม่ใช่รายงานส่งอาจารย์ จุดสำคัญคืออ่านแล้วควรเห็นภาพว่า "ข้อมูลจริงหน้าตาเป็นอย่างไร", "script เอาข้อมูลไปทำอะไร", และ "ทำไมตารางใน dashboard ถึงออกมาแบบนั้น"

ไฟล์นี้อิงจากสถานะปัจจุบันของ project folder:

- raw evidence: `01_Raw_Data/`
- ETL code และ staging: `02_ETL/`
- DuckDB warehouse และ validation: `03_Data_Warehouse/`
- Streamlit dashboard: `04_Dashboard/`
- AI usage note: `05_AI_Usage_Log/`

## 1. ภาพรวมทั้งระบบ

Pipeline ของงานนี้คือการเอาข้อมูล Formula 1 จาก 3 แหล่งมาทำให้มี grain, key, measure และความหมายเดียวกัน แล้วโหลดเข้า DuckDB แบบ star schema จากนั้น dashboard query จาก warehouse ไม่ได้ query ตรงจาก raw CSV/JSON

```mermaid
flowchart LR
    A["Kaggle Formula 1 CSV<br/>historical race data"] --> B["02_profile_data.py<br/>profile quality"]
    C["Ergast/Jolpica API JSON<br/>races + standings"] --> D["01_fetch_api_data.py<br/>flatten to staging CSV"]
    E["OpenF1 API JSON<br/>sessions, pit, stints, weather"] --> D
    D --> B
    B --> F["03_transform_load.py<br/>clean + conform + integrate"]
    A --> F
    D --> F
    F --> G[("03_Data_Warehouse/f1_dw.duckdb<br/>4 facts + 8 dimensions")]
    F --> H["etl_run_summary.json<br/>row counts + checksum"]
    G --> I["04_validate_dw.py<br/>82 checks"]
    G --> J["Streamlit dashboard<br/>app.py + dashboard_queries.py"]
```

คำอธิบายสั้นที่สุด:

1. `01_Raw_Data/` เก็บหลักฐานต้นทาง ไม่แก้ด้วยมือ
2. `02_ETL/01_fetch_api_data.py` ดึง API JSON แล้ว flatten เป็น staging CSV
3. `02_ETL/02_profile_data.py` ตรวจคุณภาพข้อมูลและเขียน issue register
4. `02_ETL/03_transform_load.py` อ่าน raw + staging, clean, join, สร้าง dimension/fact แล้วโหลด DuckDB
5. `02_ETL/04_validate_dw.py` ตรวจ warehouse ว่า row count, key, formula, grain, source reconciliation ผ่าน
6. `04_Dashboard/app.py` อ่าน DuckDB ผ่าน `dashboard_queries.py` แล้วสร้าง interactive dashboard

## 2. Glossary ที่ควรรู้ก่อนอ่านต่อ

| คำ | ความหมายใน project นี้ |
|---|---|
| raw data | ไฟล์ต้นฉบับจาก Kaggle/API ที่เก็บไว้เป็นหลักฐาน ไม่แก้ค่าข้างในด้วยมือ |
| staging | ตารางกลางที่แปลงจาก API JSON เป็น CSV แล้ว เพื่อให้ ETL อ่านง่ายและตรวจซ้ำได้ |
| profiling | การดูโครงสร้างข้อมูล เช่น column, null, duplicate, key, format, unit, invalid value |
| issue register | รายการปัญหาคุณภาพข้อมูล เช่น DQ-01 ถึง DQ-21 พร้อม evidence, impact, fix plan |
| grain | ความหมายของ 1 แถว เช่น `fact_pit_stop` 1 แถว = การเข้าพิท 1 ครั้ง |
| fact | ตารางเหตุการณ์หรือค่าตัวเลขที่เอาไป aggregate เช่น points, pit duration, DNF flag |
| dimension | ตารางคำอธิบายสำหรับ slice/filter/group เช่น driver, constructor, circuit, status |
| surrogate key | key ใหม่ใน warehouse เช่น `race_key`, `driver_key` เพื่อให้ join ใน warehouse สม่ำเสมอ |
| conform key | ทำให้ key จากหลายแหล่งชี้ entity เดียวกัน เช่น `raceId` จาก CSV กับ `season + round` จาก Ergast |
| measure | ค่าที่ใช้คำนวณ เช่น `points`, `pit_duration_sec`, `is_dnf`, `positions_gained` |
| snapshot fact | fact ที่เก็บค่าตามเวลาเป็น snapshot เช่น standings หลังจบแต่ละ round ห้ามเอาคะแนนหลาย round มาบวกกัน |

## 3. Folder 01_Raw_Data: ข้อมูลต้นทาง

### 3.1 แหล่งข้อมูล 3 แหล่ง

| Source | รูปแบบต้นทาง | ใช้ช่วงไหน | บทบาท |
|---|---|---:|---|
| Kaggle Formula 1 World Championship dataset | CSV 14 ไฟล์ | warehouse ใช้ปี 2000-2024 | แหล่งหลักของ race result, driver, constructor, circuit, status, pit stop |
| Ergast/Jolpica API | nested JSON | 2023-2024 | verify race records และสร้าง standings snapshot หลังแต่ละ round |
| OpenF1 API | JSON arrays/time series | 2023-2024 | enrich session, driver headshot, pit duration verification, tyre stint, weather |

เหตุผลที่ไม่ใช้แหล่งเดียว: Kaggle CSV มี history ยาวและ grain หลักครบ แต่ API ให้ข้อมูลบางอย่างที่ CSV ไม่มีหรืออยากใช้ตรวจซ้ำ เช่น standings ราย round, OpenF1 session key, tyre compound, weather และ pit-lane duration จากอีกแหล่ง

### 3.2 Kaggle CSV inventory

| Raw CSV | Rows | Columns | เข้า warehouse โดยตรงไหม | ใช้ทำอะไร |
|---|---:|---:|:---:|---|
| `races.csv` | 1,125 | 18 | yes | backbone ของ race, date, season, round, circuit |
| `results.csv` | 26,759 | 18 | yes | canonical race result: driver, constructor, points, position, status |
| `drivers.csv` | 861 | 9 | yes | driver dimension |
| `constructors.csv` | 212 | 5 | yes | constructor dimension และ team lineage |
| `circuits.csv` | 77 | 9 | yes | circuit dimension |
| `status.csv` | 139 | 2 | yes | finish/DNF status และ status grouping |
| `pit_stops.csv` | 11,371 | 7 | yes | canonical pit stop records |
| `constructor_results.csv` | 12,625 | 5 | no | points คำนวณจาก `results.csv` ได้ จึงไม่โหลดซ้ำ |
| `constructor_standings.csv` | 13,391 | 7 | no | ใช้ Ergast API standings แทน เพื่อแสดง multi-source integration |
| `driver_standings.csv` | 34,863 | 7 | no | ใช้ Ergast API standings แทน |
| `lap_times.csv` | 589,081 | 6 | no | grain ระดับ lap ไม่จำเป็นต่อ BQ ปัจจุบัน |
| `qualifying.csv` | 10,494 | 9 | no | grid position มีใน `results.csv`; q2/q3 มี structural missing สูง |
| `seasons.csv` | 75 | 2 | no | season/date scope ได้จาก `races.csv` |
| `sprint_results.csv` | 360 | 16 | no | scope fact หลักคือ Grand Prix race result |

คำว่า "no" ไม่ได้แปลว่าไฟล์ไม่มีค่า ไฟล์ยังถูกเก็บเป็น source evidence และถูก profile แต่ไม่ได้โหลดเป็น table ใน warehouse รอบนี้เพราะไม่ตอบ business questions โดยตรง หรือมีความเสี่ยง double count/คนละ grain

### 3.3 ตัวอย่าง raw CSV จริง

`races.csv` คือรายการแข่ง:

| raceId | year | round | circuitId | name | date | time |
|---:|---:|---:|---:|---|---|---|
| 1 | 2009 | 1 | 1 | Australian Grand Prix | 2009-03-29 | 06:00:00 |
| 2 | 2009 | 2 | 2 | Malaysian Grand Prix | 2009-04-05 | 09:00:00 |

`results.csv` คือผลการลงแข่งของ driver-car ใน race หนึ่ง:

| resultId | raceId | driverId | constructorId | grid | positionOrder | points | milliseconds | statusId |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 18 | 1 | 1 | 1 | 1 | 10 | 5,690,616 | 1 |
| 2 | 18 | 2 | 2 | 5 | 2 | 8 | 5,696,094 | 1 |

`pit_stops.csv` คือการเข้าพิท:

| raceId | driverId | stop | lap | time | duration | milliseconds |
|---:|---:|---:|---:|---|---:|---:|
| 841 | 153 | 1 | 1 | 17:05:23 | 26.898 | 26,898 |
| 841 | 30 | 1 | 1 | 17:05:52 | 25.021 | 25,021 |

`status.csv` คือสถานะผลการแข่งขันเดิม 139 ค่า:

| statusId | status |
|---:|---|
| 1 | Finished |
| 2 | Disqualified |

สถานะเหล่านี้ไม่ได้พร้อมใช้ทำ chart ทันที เพราะบางค่าเป็นผลการจบ (`Finished`, `+1 Lap`) บางค่าเป็นสาเหตุ DNF (`Engine`, `Gearbox`, `Accident`) และบางค่าไม่ใช่ DNF ระหว่างแข่ง (`Did not qualify`, `Withdrew`)

### 3.4 API raw files และ staging

API raw อยู่ใน:

```text
01_Raw_Data/
  api_ergast/{year}/races.json
  api_ergast/{year}/driver_standings_rXX.json
  api_ergast/{year}/constructor_standings_rXX.json
  api_openf1/{year}/meetings.json
  api_openf1/{year}/sessions.json
  api_openf1/{year}/session_{session_key}/drivers.json
  api_openf1/{year}/session_{session_key}/pit.json
  api_openf1/{year}/session_{session_key}/stints.json
  api_openf1/{year}/session_{session_key}/weather.json
```

`01_fetch_api_data.py` แปลง JSON เหล่านี้เป็น staging CSV ใน `02_ETL/staging/`:

| Staging CSV | Rows | Columns | มาจาก |
|---|---:|---:|---|
| `ergast_races.csv` | 46 | 14 | Ergast race schedule 2023-2024 |
| `ergast_driver_standings_by_round.csv` | 981 | 11 | Ergast driver standings หลังแต่ละ round |
| `ergast_constructor_standings_by_round.csv` | 460 | 8 | Ergast constructor standings หลังแต่ละ round |
| `openf1_sessions.csv` | 241 | 15 | OpenF1 sessions |
| `openf1_drivers.csv` | 879 | 15 | OpenF1 drivers per session |
| `openf1_pit_stops.csv` | 1,480 | 11 | OpenF1 pit records |
| `openf1_stints.csv` | 2,659 | 11 | OpenF1 tyre stints |
| `openf1_weather.csv` | 7,309 | 13 | OpenF1 weather time series |

ตัวอย่าง `ergast_races.csv`:

| season | round | race_name | date | circuit_id | circuit_name | country |
|---:|---:|---|---|---|---|---|
| 2023 | 1 | Bahrain Grand Prix | 2023-03-05 | bahrain | Bahrain International Circuit | Bahrain |
| 2023 | 2 | Saudi Arabian Grand Prix | 2023-03-19 | jeddah | Jeddah Corniche Circuit | Saudi Arabia |

ตัวอย่าง `openf1_pit_stops.csv`:

| session_key | driver_number | lap_number | pit_duration | lane_duration | stop_duration | _year | _location |
|---:|---:|---:|---:|---:|---:|---:|---|
| 9102 | 4 | 1 | 37.7 | 37.7 | null | 2023 | Barcelona |
| 9102 | 77 | 5 | 23.6 | 23.6 | null | 2023 | Barcelona |

จุดสำคัญ: `pit_duration`/`lane_duration` คือเวลารวมใน pit lane ส่วน `stop_duration` คือเวลาที่รถหยุดนิ่ง จึงไม่ใช้แทนกัน

ตัวอย่าง `openf1_weather.csv`:

| session_key | rainfall | track_temperature | air_temperature | humidity | _year | _location |
|---:|---:|---:|---:|---:|---:|---|
| 7953 | 0 | 35.1 | 29.8 | 19 | 2023 | Sakhir |
| 7953 | 0 | 35.0 | 29.7 | 19 | 2023 | Sakhir |

Weather เป็น time series หลายแถวต่อ session ดังนั้น ETL จะ aggregate เป็น race-level weather band ก่อนเข้า `dim_weather`

## 4. Folder 02_ETL: จาก raw/staging ไป warehouse

### 4.1 Script ทั้ง 4 ตัว

| Script | Input | Output | ทำอะไร |
|---|---|---|---|
| `01_fetch_api_data.py` | Ergast/OpenF1 API และ raw cache | `01_Raw_Data/api_*`, `02_ETL/staging/*.csv` | ดึง JSON, cache, เขียน manifest, flatten JSON เป็น CSV |
| `02_profile_data.py` | raw CSV + staging CSV | `profiling/column_profile.csv`, `issue_register.csv`, `data_quality_report.md` | ตรวจ column, missing, duplicate, key, category, format, invalid values |
| `03_transform_load.py` | selected raw + staging | `03_Data_Warehouse/f1_dw.duckdb`, `etl_run_summary.json` | clean, conform keys, integrate, derive measures, build dims/facts, load DuckDB |
| `04_validate_dw.py` | DuckDB + ETL summary | `validation_report.md` | ตรวจ 82 checks เช่น tables, PK/FK, grain, formula, row counts, source totals |

### 4.2 Fetch/staging ทำงานอย่างไร

`01_fetch_api_data.py` มี function หลัก:

| Function | หน้าที่ |
|---|---|
| `http_json` | GET JSON พร้อม retry และคืน `None` ถ้า endpoint ไม่มีข้อมูล |
| `cached_json` | ถ้ามี raw JSON อยู่แล้วให้อ่านจาก disk แทนยิง API ซ้ำ |
| `write_csv` | เขียน list of dict เป็น CSV โดยรวมทุก key ที่เจอ |
| `fetch_ergast` | ดึง races และ standings ราย round |
| `fetch_openf1` | ดึง sessions แล้วลงไปต่อที่ drivers, pit, stints, weather ราย session |

ทำไมต้องมี staging:

- JSON ของ API เป็น nested/time-series อ่านยากกว่า CSV
- staging ทำให้ ETL repeatable คือถ้า API เปลี่ยนหรือ offline ยังตรวจจาก cache ได้
- staging เก็บ metadata เช่น `_year`, `_location`, `_date_start` เพื่อช่วย map กลับไป race/session

### 4.3 Profiling และ issue register

Profiling คือการดูว่าข้อมูลดิบมีปัญหาอะไร ก่อนตัดสินใจ clean หรือ transform ตัวอย่างที่ script ตรวจ:

- missing values เช่น `milliseconds` ว่างใน race result ที่รถไม่จบ
- duplicate grain เช่น มากกว่า 1 แถวต่อ `(raceId, driverId)` ในยุคเก่า
- mismatched keys เช่น OpenF1 `driver_number` ไม่พอสำหรับ join กับ `drivers.csv`
- unit mismatch เช่น pit duration มีทั้งวินาทีและ `m:ss.mmm`
- semantic mismatch เช่น `stop_duration` ไม่ใช่ pit-lane duration
- invalid value เช่น `grid = 0` ไม่ใช่อันดับกริดที่ 0 แต่หมายถึง start from pit lane

Issue register ปัจจุบันมี 21 issues ตัวอย่างที่สำคัญต่อ flow:

| Issue | Source | ปัญหาจริง | ทำไมเป็นปัญหา | วิธีจัดการใน ETL |
|---|---|---|---|---|
| DQ-01 | `results.csv` | `milliseconds/time` ว่าง 19,079/26,759 แถว | ถ้าเอาไป average race time จะเพี้ยน | แยก `is_classified`; measure เวลาใช้เฉพาะกรณีที่เหมาะสม |
| DQ-05 | `openf1_pit_stops.csv` | `stop_duration` คนละความหมายกับ `pit_duration` | จะเทียบ pit lane time ผิด | coalesce แค่ `pit_duration` และ `lane_duration` |
| DQ-07 | OpenF1 drivers vs CSV drivers | join ด้วยเบอร์รถทำให้บางคนหลุด | driver number เปลี่ยน/ซ้ำตาม season | ใช้ race + car number สำหรับ pit bridge และ code/name_acronym สำหรับ driver enrichment |
| DQ-09 | `constructors.csv` | ทีมเปลี่ยนชื่อ เช่น Toro Rosso -> AlphaTauri -> RB | คะแนนทีมจะกระจายเป็นหลายทีม | เพิ่ม `team_lineage_key`, `team_lineage_name`, `era_seq` |
| DQ-13 | `status.csv` | 139 status ละเอียดเกิน chart | DNF cause อ่านไม่รู้เรื่อง | group เป็น Finished/Lapped/Mechanical/Accident/Disqualified/Other |
| DQ-16 | `pit_stops.csv` | `duration` มีหลาย format | cast เป็น float ตรง ๆ ไม่ปลอดภัย | ใช้ `milliseconds` เป็น canonical |
| DQ-17 | `results.csv` | `time` ปนเวลารวมกับ gap | measure คนละความหมายใน column เดียว | ใช้ `milliseconds`; derive `gap_to_winner_ms` |
| DQ-20 | `pit_stops.csv` | pit duration > 60 sec มี 517 แถว | avg pit stop ถูกลากสูง | เพิ่ม `is_valid_pitstop` = 15-60 sec |
| DQ-21 | `results.csv` | `grid = 0` หมายถึงออกจาก pit lane | positions gained จะติดลบผิด | แปลงเป็น null และเพิ่ม `started_from_pitlane` |

### 4.4 Transform/load ภาพรวม

`03_transform_load.py` เป็น script ใหญ่สุด เพราะทำงานจาก raw/staging ไปเป็น warehouse จริง

```mermaid
flowchart TD
    A["load_sources<br/>อ่าน raw + staging + filter scope"] --> B["build_openf1_race_map<br/>map OpenF1 race sessions"]
    A --> C["build_ergast_race_map<br/>verify Ergast races"]
    B --> D["build_dimensions<br/>8 dimension tables"]
    C --> D
    D --> E["build_facts<br/>race result + pit stop facts"]
    D --> F["build_standing_facts<br/>driver/constructor snapshots"]
    E --> G["load_database<br/>DuckDB temp then replace"]
    F --> G
    G --> H["etl_run_summary.json"]
```

### 4.5 `load_sources`: เลือก scope และแยกข้อมูลที่ใช้จริง

`load_sources(scope_from, scope_to)` อ่าน raw CSV ที่จำเป็น:

- `races.csv`
- `results.csv`
- `drivers.csv`
- `constructors.csv`
- `circuits.csv`
- `status.csv`
- `pit_stops.csv`

และอ่าน staging:

- Ergast races/standings
- OpenF1 sessions/drivers/pit/stints/weather

จากนั้น filter scope:

| Scoped name | Logic |
|---|---|
| `races_scope` | `races.csv` ที่ `year` อยู่ในช่วง 2000-2024 |
| `results_scope` | `results.csv` เฉพาะ `raceId` ที่อยู่ใน `races_scope` |
| `pit_scope` | `pit_stops.csv` เฉพาะ `raceId` ที่อยู่ใน `races_scope` |
| `ergast_*_scope` | staging Ergast ที่ `season` อยู่ใน scope |
| `openf1_pit_stops_scope` | OpenF1 pit ที่ `_year` อยู่ใน scope |

ผลล่าสุดใน `etl_run_summary.json`:

| Source scope | Rows |
|---|---:|
| `races_scope` | 479 |
| `results_scope` | 10,079 |
| `pit_scope` | 11,371 |
| `openf1_pit_stops` | 1,480 |
| `ergast_races` | 46 |
| `ergast_driver_standings` | 981 |
| `ergast_constructor_standings` | 460 |

### 4.6 Clean, conform, integrate, derive คืออะไรใน script นี้

| งาน | ความหมายใน project นี้ | ตัวอย่างจริง |
|---|---|---|
| Clean | ทำค่าดิบให้ปลอดภัยต่อการคำนวณ โดยไม่แก้ raw file | อ่าน `\N` เป็น null, normalize text, decode HTML entity, parse duration |
| Conform keys | ทำ key จากหลาย source ให้ join กันได้ | `raceId` CSV join กับ Ergast ด้วย `year + round`; OpenF1 session join กับ race ด้วย date/order |
| Integrate | รวมข้อมูลหลายแหล่งเข้าตารางเดียว | `fact_pit_stop` ใช้ canonical Kaggle pit + OpenF1 pit verification + OpenF1 tyre + weather |
| Derive measures | สร้าง column คำนวณใหม่ | `positions_gained`, `gap_to_winner_ms`, `is_dnf`, `race_progress_pct`, `is_valid_pitstop` |
| Build dimensions/facts | แยกตารางคำอธิบายกับตารางเหตุการณ์ | `dim_driver`, `dim_constructor`, `fact_race_result`, `fact_pit_stop` |
| Load | เขียน DataFrame เข้า DuckDB ตาม DDL | สร้าง temp DB ก่อน แล้ว replace เพื่อไม่ให้ DB ค้างครึ่งชุด |

### 4.7 Race maps: เชื่อม race ระหว่าง source

`build_openf1_race_map`:

- เลือก OpenF1 session ที่ `session_name == "Race"` และไม่ cancelled
- แปลง `date_start` เป็น `race_date`
- join กับ `races_scope` ด้วย `year + race_date`
- ถ้า timezone ทำให้ date เหลื่อม ใช้ fallback ด้วย `year + round` เทียบกับลำดับ race ของ OpenF1
- output คือ mapping จาก `raceId` ไป `meeting_key`, `session_key`, `location`, `gmt_offset`, `is_night_race`

`build_ergast_race_map`:

- ใช้ Ergast `season + round`
- join กับ CSV `year + round`
- verify เพิ่มว่า date ตรงและ circuit ref ตรง
- ถ้า mismatch จะ raise error ไม่ยอมโหลดต่อ
- output คือ `raceId`, `ergast_verified`, `ergast_race_url`

ผลล่าสุด:

- OpenF1 race matches: 46
- Ergast race verifications: 46/46

### 4.8 Build dimensions: 8 dimension tables

`build_dimensions` สร้าง dimensions เหล่านี้:

| Dimension | Rows | Grain | มาจาก |
|---|---:|---|---|
| `dim_date` | 9,132 | 1 วัน | generate จากปี 2000-2024 |
| `dim_driver` | 126 | 1 driver ที่มีผลแข่งใน scope | `drivers.csv` + OpenF1 headshot |
| `dim_constructor` | 38 | 1 constructor/team era | `constructors.csv` + lineage rules |
| `dim_circuit` | 38 | 1 circuit ใน scope | `circuits.csv` + OpenF1 location |
| `dim_race` | 479 | 1 Grand Prix | `races.csv` + Ergast/OpenF1 enrichment |
| `dim_status` | 139 | 1 original status | `status.csv` + grouped attributes |
| `dim_tyre` | 6 | 1 tyre compound | OpenF1 stints |
| `dim_weather` | 14 | 1 weather combination | aggregate OpenF1 weather |

ตัวอย่าง 1: `dim_constructor`

- เริ่มจาก constructor ที่ปรากฏใน `results_scope`
- หา active year ด้วยการ join `results_scope` กับ `races_scope`
- map constructor ref เข้า lineage เช่น `toro_rosso`, `alphatauri`, `rb` -> `Red Bull Junior Team`
- สร้าง `era_seq` ภายใน lineage ตามช่วงปี

ตัวอย่าง lineage:

| team_lineage_name | constructor_name | era_seq | era_start_year | era_end_year |
|---|---|---:|---:|---:|
| Red Bull Junior Team | Minardi | 1 | 2000 | 2005 |
| Red Bull Junior Team | Toro Rosso | 2 | 2006 | 2019 |
| Red Bull Junior Team | AlphaTauri | 3 | 2020 | 2023 |
| Red Bull Junior Team | RB F1 Team | 4 | 2024 | 2024 |

ตัวอย่าง 2: `dim_status`

- เก็บ status เดิม 139 ค่าไว้ใน `status_text`
- เพิ่ม `status_group` เพื่อทำ chart อ่านง่าย
- เพิ่ม `is_finished`
- เพิ่ม `is_mechanical_failure`
- ใช้ `is_race_dnf` ภายหลังเพื่อไม่ให้นับ non-start เป็น DNF

ผล grouping ล่าสุด:

| status_group | จำนวน status เดิม |
|---|---:|
| Mechanical | 76 |
| Lapped | 33 |
| Other | 18 |
| Accident | 9 |
| Disqualified | 2 |
| Finished | 1 |

ตัวอย่าง 3: `dim_weather`

- OpenF1 weather มีหลาย observation ต่อ session
- aggregate ต่อ `session_key`
- สร้าง `rain_fraction`, average air/track temperature
- map เป็น `track_condition` = Dry/Damp/Wet
- map temperature เป็น band
- รวม attributes ที่ซ้ำกันให้เป็น weather dimension
- ถ้า fact ไม่มี weather match ใช้ `weather_key = -1` เป็น Unknown

### 4.9 Build facts: ตารางเหตุการณ์หลัก

#### `fact_race_result`

Input หลักคือ `results_scope` แล้ว join dimensions:

```mermaid
flowchart LR
    R["results_scope"] --> F["fact_race_result"]
    Race["dim_race<br/>race_id -> race_key"] --> F
    Driver["dim_driver<br/>driver_id -> driver_key"] --> F
    Constructor["dim_constructor<br/>constructor_id -> constructor_key"] --> F
    Circuit["dim_circuit<br/>circuit_id -> circuit_key"] --> F
    Status["dim_status<br/>status_id -> status_key"] --> F
    Weather["weather_by_session<br/>session_key -> weather_key"] --> F
```

Grain: 1 แถว = ผลการลงแข่งของนักขับ 1 คน ด้วยรถ 1 คัน ใน 1 race

Measures/flags สำคัญ:

| Column | มาจาก/คำนวณอย่างไร | ใช้ทำอะไร |
|---|---|---|
| `points` | จาก `results.csv.points` | BQ1 total points |
| `grid_position` | `grid`, แต่ `grid = 0` -> null | ใช้คำนวณ positions gained |
| `finish_position` | `position` | อันดับจบ |
| `positions_gained` | `grid_position - finish_position` | BQ5 |
| `race_time_ms` | `milliseconds` | เวลารวมของ race result |
| `gap_to_winner_ms` | `milliseconds - winner_ms` | gap จากผู้ชนะ |
| `is_win` | `position == 1` | win flag |
| `is_podium` | `position` 1-3 | podium flag |
| `is_dnf` | status group และ non-start rule | BQ3 DNF rate |
| `started_from_pitlane` | `grid == 0` | เก็บความหมายของ grid 0 |

ตัวอย่าง row shape:

| race_result_key | result_id | date_key | race_key | driver_key | constructor_key | points | grid_position | finish_position | positions_gained | is_dnf |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---:|
| 1 | 1 | 20080316 | 140 | 1 | 1 | 10 | 1 | 1 | 0 | false |
| 2 | 2 | 20080316 | 140 | 2 | 2 | 8 | 5 | 2 | 3 | false |

#### `fact_pit_stop`

Input หลักคือ `pit_scope` จาก Kaggle แล้ว enrich ด้วย race/result/OpenF1:

```mermaid
flowchart LR
    P["pit_scope<br/>raceId, driverId, stop, lap"] --> FP["fact_pit_stop"]
    RC["result_car<br/>constructorId, car number"] --> FP
    Dims["dim_race/driver/constructor/circuit"] --> FP
    Stints["openf1_stints<br/>compound, tyre age, stint length"] --> FP
    OFPit["openf1_pit_stops<br/>session, driver_number, lap"] --> FP
    Weather["weather_by_session"] --> FP
```

Grain: 1 แถว = การเข้าพิท 1 ครั้งของนักขับ 1 คน ใน 1 race

Join สำคัญ:

- `pit_scope` join race/driver/constructor/circuit ผ่าน ids จาก CSV
- car number มาจาก `results.csv` เพื่อ bridge กับ OpenF1
- OpenF1 pit join ด้วย `openf1_session_key + driver_number + lap`
- OpenF1 stints join ด้วย `session + driver + stop`
- tyre compound map เข้า `dim_tyre`
- weather map จาก `session_key` เข้า `dim_weather`

Measures/flags สำคัญ:

| Column | มาจาก/คำนวณอย่างไร | ใช้ทำอะไร |
|---|---|---|
| `pit_duration_ms` | `pit_stops.csv.milliseconds` | canonical pit duration |
| `pit_duration_sec` | `milliseconds / 1000` | BQ2 avg pit stop |
| `openf1_pit_duration_sec` | OpenF1 `pit_duration` fallback `lane_duration` | cross-source check |
| `pit_duration_delta_ms` | OpenF1 duration - canonical duration | verification |
| `is_openf1_verified` | match แล้ว delta <= 100 ms | coverage/quality |
| `is_valid_pitstop` | 15-60 seconds | ตัด non-standard stops ออกจาก avg |
| `tyre_age_at_start_laps` | OpenF1 stints | tyre strategy |
| `stint_length_laps` | `lap_end - lap_start + 1` | BQ4 |
| `race_progress_pct` | `lap / total_laps * 100` | ตำแหน่งช่วง race ที่เข้าพิท |

ตัวอย่าง row shape:

| pit_stop_key | date_key | race_key | driver_key | stop_number | lap_number | pit_duration_sec | openf1_pit_duration_sec | is_openf1_verified | is_valid_pitstop |
|---:|---:|---:|---:|---:|---:|---:|---:|:---:|:---:|
| 1 | 20110327 | 194 | 1 | 1 | 16 | 23.227 | null | false | true |
| 2 | 20110327 | 194 | 1 | 2 | 36 | 23.199 | null | false | true |

ผลล่าสุด:

- canonical pit rows: 11,371
- OpenF1 pit staging rows: 1,480
- OpenF1 matched: 1,472
- OpenF1 verified within 100 ms: 1,472
- unmatched: 8, แต่ยังเก็บ canonical pit values ไว้

#### Standing snapshot facts

`build_standing_facts` สร้าง 2 fact:

| Fact | Rows | Grain | ความหมาย |
|---|---:|---|---|
| `fact_driver_standing_snapshot` | 981 | 1 driver หลังจบ 1 round | cumulative championship position/points/wins |
| `fact_constructor_standing_snapshot` | 460 | 1 constructor หลังจบ 1 round | cumulative constructor position/points/wins |

Important: standings เป็น cumulative snapshot ห้าม sum points ข้าม round เพราะ round 2 รวมคะแนนจาก round 1 อยู่แล้ว ถ้าบวกทุก round จะ double count

### 4.10 Load database และ summary

`load_database`:

1. สร้าง temporary DuckDB path เช่น `f1_dw.duckdb.tmp`
2. execute `03_Data_Warehouse/create_tables.sql`
3. insert tables ตามลำดับ dimension ก่อน fact
4. ถ้าทุกอย่างสำเร็จ ค่อย replace เป็น `f1_dw.duckdb`
5. ถ้า error ลบ temp file แล้วหยุด

เหตุผล: ลดความเสี่ยงได้ database ครึ่งชุด ถ้า script พังกลางทาง

`etl_run_summary.json` เก็บ:

- เวลาเริ่ม/จบ
- scope ปี 2000-2024
- DB checksum
- source row counts
- table row counts
- OpenF1/Ergast match coverage
- aggregate source metrics เช่น total points และ total pit duration

## 5. Folder 03_Data_Warehouse: ผลลัพธ์หลัง ETL

### 5.1 ไฟล์ใน warehouse folder

| File | หน้าที่ |
|---|---|
| `f1_dw.duckdb` | database ที่ dashboard ใช้งาน |
| `create_tables.sql` | DDL สำหรับสร้าง schema |
| `build_schema_doc.py` | script สร้าง DDL/data dictionary/star schema HTML |
| `star_schema.html` | schema diagram + data dictionary แบบเปิดใน browser |
| `etl_run_summary.json` | summary หลัง transform/load |
| `validation_report.md` | validation output 82 checks |

### 5.2 Star schema ที่ได้

```mermaid
erDiagram
    dim_date ||--o{ fact_race_result : date_key
    dim_race ||--o{ fact_race_result : race_key
    dim_driver ||--o{ fact_race_result : driver_key
    dim_constructor ||--o{ fact_race_result : constructor_key
    dim_circuit ||--o{ fact_race_result : circuit_key
    dim_status ||--o{ fact_race_result : status_key
    dim_weather ||--o{ fact_race_result : weather_key

    dim_date ||--o{ fact_pit_stop : date_key
    dim_race ||--o{ fact_pit_stop : race_key
    dim_driver ||--o{ fact_pit_stop : driver_key
    dim_constructor ||--o{ fact_pit_stop : constructor_key
    dim_circuit ||--o{ fact_pit_stop : circuit_key
    dim_tyre ||--o{ fact_pit_stop : tyre_key
    dim_weather ||--o{ fact_pit_stop : weather_key

    dim_date ||--o{ fact_driver_standing_snapshot : date_key
    dim_race ||--o{ fact_driver_standing_snapshot : race_key
    dim_driver ||--o{ fact_driver_standing_snapshot : driver_key

    dim_date ||--o{ fact_constructor_standing_snapshot : date_key
    dim_race ||--o{ fact_constructor_standing_snapshot : race_key
    dim_constructor ||--o{ fact_constructor_standing_snapshot : constructor_key
```

Table row counts ล่าสุด:

| Table | Rows |
|---|---:|
| `dim_date` | 9,132 |
| `dim_driver` | 126 |
| `dim_constructor` | 38 |
| `dim_circuit` | 38 |
| `dim_race` | 479 |
| `dim_status` | 139 |
| `dim_tyre` | 6 |
| `dim_weather` | 14 |
| `fact_race_result` | 10,079 |
| `fact_pit_stop` | 11,371 |
| `fact_driver_standing_snapshot` | 981 |
| `fact_constructor_standing_snapshot` | 460 |

### 5.3 Validation 82/82 หมายความว่าอะไร

`04_validate_dw.py` ไม่ได้แค่เช็คว่า file เปิดได้ แต่เช็คหลายกลุ่ม:

| Check group | ตัวอย่าง check | ทำไมสำคัญ |
|---|---|---|
| Table set | มี 4 facts + 8 dimensions ตามที่คาด | ถ้าตารางหาย dashboard จะพัง |
| Not empty | ทุก table ต้องมี row | ป้องกัน ETL โหลด table ว่าง |
| Primary key | key unique และ not null | ถ้า key ซ้ำ join จะผิด |
| Foreign key | fact key ต้องเจอ dimension key | ป้องกัน fact ชี้ dimension ที่ไม่มี |
| Source row count | fact rows ตรงกับ scoped source rows | ป้องกัน row หาย/เกินหลัง join |
| Business grain | duplicate business grain = 0 | ป้องกัน fan-out หลัง join |
| Formula consistency | derived measures ต้องคำนวณตรง | เช่น `positions_gained`, `is_win`, `is_podium` |
| Aggregate preservation | total points และ total pit duration ต้องเท่าต้นทาง | ป้องกัน clean แล้วตัวเลขหาย |
| API reconciliation | Ergast/OpenF1 match coverage ตาม summary | ยืนยัน multi-source integration |
| Range/flag checks | pit duration conversion, valid pitstop, race progress | ป้องกัน unit/logic ผิด |

ตัวอย่าง validation ที่ผ่าน:

| Check | Actual | Expected | แปลว่า |
|---|---:|---:|---|
| Race fact row count matches scoped source | 10,079 | 10,079 | `fact_race_result` ไม่ทำ row หาย/เกินจาก `results_scope` |
| Pit fact row count matches scoped source | 11,371 | 11,371 | `fact_pit_stop` ตรงกับ canonical `pit_scope` |
| Race-result business identifier unique | 0 | 0 | ไม่มี duplicate grain |
| Total points preserved | 37,069.0 | 37,069.0 | คะแนนรวมไม่เปลี่ยนหลัง ETL |
| Total pit duration preserved | 969,155,965 | 969,155,965 | pit milliseconds รวมยังตรงต้นทาง |
| OpenF1 matched pit durations agree within 100 ms | 0 | 0 | matched OpenF1 pit duration ไม่ต่างเกิน threshold |
| Ergast race verification coverage | 46 | 46 | race จาก API ตรงกับ CSV ทั้งหมดในช่วง API |

ผลล่าสุด: `PASS - 82/82 checks`

## 6. Folder 04_Dashboard: จาก DuckDB เป็น Streamlit app

### 6.1 Streamlit คืออะไรในงานนี้

Streamlit เป็น Python library สำหรับสร้าง data app/dashboard โดยไม่ต้องเขียน HTML/CSS/JavaScript เองทั้งหมด ใน project นี้เราใช้ Streamlit เพื่อ:

- เปิดหน้าเว็บ local หรือ deploy บน Streamlit Community Cloud
- สร้าง sidebar filters เช่น season, constructor, driver, circuit
- แสดง KPI cards
- แสดง charts จาก Plotly/Altair
- แสดง insight text และ download CSV

Streamlit ไม่ได้เป็น database และไม่ได้ clean ข้อมูลเอง มันอ่านข้อมูลที่ ETL เตรียมไว้ใน DuckDB ผ่าน `dashboard_queries.py`

### 6.2 ไฟล์ dashboard หลัก

| File | หน้าที่ |
|---|---|
| `04_Dashboard/dashboard_queries.py` | query DuckDB, join fact กับ dimensions, apply filters, calculate metrics |
| `04_Dashboard/app.py` | สร้าง UI ด้วย Streamlit, เรียก helper functions, render KPI/chart |
| `04_Dashboard/test_dashboard_data.py` | test query/filter/metric/insight helpers |

### 6.3 `dashboard_queries.py`: query warehouse เป็น DataFrame

ไฟล์นี้มี SQL หลัก 4 ชุด:

| SQL constant | อ่านจาก fact | Join dimensions | กลายเป็น DataFrame |
|---|---|---|---|
| `RACE_RESULT_SQL` | `fact_race_result` | race, constructor, driver, circuit, status, weather | `race_results` |
| `PIT_STOP_SQL` | `fact_pit_stop` | race, constructor, driver, circuit, tyre, weather | `pit_stops` |
| `DRIVER_STANDING_SQL` | `fact_driver_standing_snapshot` | race, driver | `driver_standings` |
| `CONSTRUCTOR_STANDING_SQL` | `fact_constructor_standing_snapshot` | race, constructor | `constructor_standings` |

ตัวอย่าง `RACE_RESULT_SQL` แบบย่อ:

```sql
SELECT
    f.race_result_key,
    r.season_year,
    c.constructor_name,
    d.full_name AS driver_name,
    ci.circuit_name,
    s.status_group,
    f.points,
    f.grid_position,
    f.finish_position,
    f.positions_gained,
    f.is_dnf
FROM fact_race_result AS f
JOIN dim_race AS r USING (race_key)
JOIN dim_constructor AS c USING (constructor_key)
JOIN dim_driver AS d USING (driver_key)
JOIN dim_circuit AS ci USING (circuit_key)
JOIN dim_status AS s USING (status_key)
JOIN dim_weather AS w USING (weather_key)
```

ทำไม dashboard join อีกครั้ง ทั้งที่ fact มี key แล้ว:

- fact เก็บ surrogate keys และ measures
- dimension เก็บชื่อที่มนุษย์อ่าน เช่น driver name, constructor name, circuit name, status group
- dashboard ต้องใช้ชื่อเหล่านี้ทำ filter/chart legend

### 6.4 Filter และ KPI flow

`app.py` ทำงานประมาณนี้:

```mermaid
flowchart TD
    A["DATABASE_PATH<br/>03_Data_Warehouse/f1_dw.duckdb"] --> B["cached_dashboard_data"]
    B --> C["load_dashboard_data"]
    C --> D["race_data, pit_data, standings"]
    D --> E["sidebar filters<br/>season, constructor, driver, circuit"]
    E --> F["apply_filters"]
    F --> G["calculate_kpis"]
    F --> H["chart helper functions"]
    G --> I["st.metric KPI cards"]
    H --> J["Plotly/Altair charts"]
```

Global filters:

- `season_range`
- `constructors`
- `drivers`
- `circuits`

ถ้า multiselect ว่าง แปลว่าไม่ filter column นั้น เช่น constructor ว่าง = all constructors

KPI หลักจาก `calculate_kpis`:

| KPI | Formula ใน dashboard | Source DataFrame |
|---|---|---|
| Total Points | `sum(points)` | `race_results` |
| DNF Rate % | `mean(is_dnf) * 100` | `race_results` |
| Average Valid Pit Stop | average `pit_duration_sec` เฉพาะ `is_valid_pitstop` | `pit_stops` |
| Coverage | count race entries และ valid pit stops | ทั้งสอง DataFrame |

### 6.5 Chart mapping กับ Business Questions

| BQ | Dashboard function | Logic | Chart |
|---|---|---|---|
| BQ1 ทีมไหนทำคะแนนดีที่สุด | `team_points_by_season` | group by `season_year + constructor_name`, sum points | line chart |
| BQ2 ทีมไหนเข้าพิทเร็ว | `pit_time_by_team_season` | valid pit stops only, avg pit sec by team-season | line chart |
| Standings progression | `filter_standing_progression` | filter cumulative snapshot by season/entity, never sum across rounds | Altair line |
| BQ3 สนามไหน DNF สูง | `dnf_by_circuit` | group by circuit, DNF rate, top status_group cause | horizontal bar |
| BQ4 tyre/weather strategy | `tyre_weather_strategy` | group by track temp, condition, compound | scatter |
| BQ5 driver positions gained | `driver_positions_gained` | avg `positions_gained` by driver | horizontal bar |
| BQ6 pit strategy vs finish | `strategy_finish_by_circuit` | count pit stops per race-driver, bucket 1/2/3+ stops, avg finish | grouped bar |

### 6.6 Insight text

`build_insights` สร้างข้อความจากข้อมูลหลัง filter เช่น:

- ทีมที่มีคะแนนรวมสูงสุดใน filter
- ทีมที่มี avg valid pit stop ต่ำสุด โดยมี sample threshold
- สนามที่ DNF rate สูงสุดและ top cause
- driver ที่ average positions gained ดีสุด
- tyre/weather combination ที่ stint ยาวสุด
- pit strategy ที่สัมพันธ์กับ average finish position ดีสุด

ข้อความเหล่านี้เป็น descriptive insights ไม่ใช่ causal conclusion เพราะ dashboard ยังไม่ได้ควบคุม confounders เช่น รถ, สนาม, season, regulation, safety car

## 7. Folder 05_AI_Usage_Log

`05_AI_Usage_Log/ai_usage_log.md` เป็นบันทึกการใช้ AI ระหว่างทำงาน เช่น prompt, งานที่ให้ช่วย, และการตรวจทาน ผลลัพธ์ของไฟล์นี้ไม่ได้ feed เข้า ETL, warehouse หรือ dashboard โดยตรง จึง mention ไว้เพื่อความครบของ project structure แต่ไม่ใช่แกนของ data flow

## 8. วิธี run เพื่อเห็น flow ด้วยตัวเอง

รันจาก project root:

```powershell
python -m pip install -r requirements.txt
python 02_ETL/01_fetch_api_data.py
python 02_ETL/02_profile_data.py
python 02_ETL/03_transform_load.py
python 02_ETL/04_validate_dw.py
python -m pytest -q
python -m streamlit run 04_Dashboard/app.py
```

หมายเหตุ:

- ถ้าเปิด `f1_dw.duckdb` ใน DBeaver อยู่ ให้ disconnect ก่อนรัน `03_transform_load.py` เพราะ Windows อาจ lock file
- ถ้าอยากรัน dashboard อย่างเดียวหลัง warehouse มีแล้ว ใช้ `python -m streamlit run 04_Dashboard/app.py`
- ถ้าอยากใช้ DB path อื่น ตั้ง environment variable `F1_DW_PATH`

## Appendix A: Raw CSV columns

| File | Columns |
|---|---|
| `circuits.csv` | `circuitId`, `circuitRef`, `name`, `location`, `country`, `lat`, `lng`, `alt`, `url` |
| `constructor_results.csv` | `constructorResultsId`, `raceId`, `constructorId`, `points`, `status` |
| `constructor_standings.csv` | `constructorStandingsId`, `raceId`, `constructorId`, `points`, `position`, `positionText`, `wins` |
| `constructors.csv` | `constructorId`, `constructorRef`, `name`, `nationality`, `url` |
| `driver_standings.csv` | `driverStandingsId`, `raceId`, `driverId`, `points`, `position`, `positionText`, `wins` |
| `drivers.csv` | `driverId`, `driverRef`, `number`, `code`, `forename`, `surname`, `dob`, `nationality`, `url` |
| `lap_times.csv` | `raceId`, `driverId`, `lap`, `position`, `time`, `milliseconds` |
| `pit_stops.csv` | `raceId`, `driverId`, `stop`, `lap`, `time`, `duration`, `milliseconds` |
| `qualifying.csv` | `qualifyId`, `raceId`, `driverId`, `constructorId`, `number`, `position`, `q1`, `q2`, `q3` |
| `races.csv` | `raceId`, `year`, `round`, `circuitId`, `name`, `date`, `time`, `url`, `fp1_date`, `fp1_time`, `fp2_date`, `fp2_time`, `fp3_date`, `fp3_time`, `quali_date`, `quali_time`, `sprint_date`, `sprint_time` |
| `results.csv` | `resultId`, `raceId`, `driverId`, `constructorId`, `number`, `grid`, `position`, `positionText`, `positionOrder`, `points`, `laps`, `time`, `milliseconds`, `fastestLap`, `rank`, `fastestLapTime`, `fastestLapSpeed`, `statusId` |
| `seasons.csv` | `year`, `url` |
| `sprint_results.csv` | `resultId`, `raceId`, `driverId`, `constructorId`, `number`, `grid`, `position`, `positionText`, `positionOrder`, `points`, `laps`, `time`, `milliseconds`, `fastestLap`, `fastestLapTime`, `statusId` |
| `status.csv` | `statusId`, `status` |

## Appendix B: Staging CSV columns

| File | Columns |
|---|---|
| `ergast_constructor_standings_by_round.csv` | `season`, `round`, `constructor_id`, `constructor_name`, `nationality`, `position`, `points`, `wins` |
| `ergast_driver_standings_by_round.csv` | `season`, `round`, `driver_id`, `code`, `driver_name`, `nationality`, `permanent_number`, `position`, `points`, `wins`, `constructor_id` |
| `ergast_races.csv` | `season`, `round`, `race_name`, `date`, `time`, `circuit_id`, `circuit_name`, `lat`, `lng`, `locality`, `country`, `quali_date`, `sprint_date`, `url` |
| `openf1_drivers.csv` | `meeting_key`, `session_key`, `driver_number`, `broadcast_name`, `full_name`, `name_acronym`, `team_name`, `team_colour`, `first_name`, `last_name`, `headshot_url`, `country_code`, `_year`, `_location`, `_date_start` |
| `openf1_pit_stops.csv` | `date`, `session_key`, `pit_duration`, `meeting_key`, `driver_number`, `lap_number`, `lane_duration`, `stop_duration`, `_year`, `_location`, `_date_start` |
| `openf1_sessions.csv` | `session_key`, `session_type`, `session_name`, `date_start`, `date_end`, `meeting_key`, `circuit_key`, `circuit_short_name`, `country_key`, `country_code`, `country_name`, `location`, `gmt_offset`, `year`, `is_cancelled` |
| `openf1_stints.csv` | `meeting_key`, `session_key`, `stint_number`, `driver_number`, `lap_start`, `lap_end`, `compound`, `tyre_age_at_start`, `_year`, `_location`, `_date_start` |
| `openf1_weather.csv` | `date`, `session_key`, `wind_direction`, `meeting_key`, `wind_speed`, `rainfall`, `track_temperature`, `air_temperature`, `humidity`, `pressure`, `_year`, `_location`, `_date_start` |

## Appendix C: Warehouse table columns

| Table | Columns |
|---|---|
| `dim_circuit` | `circuit_key`, `circuit_id`, `circuit_ref`, `circuit_name`, `city`, `country`, `continent`, `latitude`, `longitude`, `altitude_m`, `openf1_location` |
| `dim_constructor` | `constructor_key`, `constructor_id`, `constructor_name`, `team_lineage_key`, `team_lineage_name`, `era_seq`, `era_start_year`, `era_end_year`, `nationality`, `is_current` |
| `dim_date` | `date_key`, `full_date`, `year`, `quarter`, `month`, `month_name`, `day_of_month`, `day_of_week`, `day_name`, `week_of_year`, `is_weekend`, `season_year`, `season_phase` |
| `dim_driver` | `driver_key`, `driver_id`, `driver_ref`, `driver_code`, `full_name`, `nationality`, `date_of_birth`, `permanent_number`, `headshot_url`, `has_openf1_data` |
| `dim_race` | `race_key`, `race_id`, `season_year`, `round_no`, `race_name`, `race_datetime_utc`, `is_sprint_weekend`, `total_laps`, `openf1_meeting_key`, `openf1_session_key`, `ergast_verified`, `ergast_race_url` |
| `dim_status` | `status_key`, `status_id`, `status_text`, `status_group`, `is_finished`, `is_mechanical_failure` |
| `dim_tyre` | `tyre_key`, `compound`, `compound_group`, `is_slick`, `relative_softness` |
| `dim_weather` | `weather_key`, `track_condition`, `air_temp_band`, `track_temp_band`, `is_rain_affected`, `is_night_race` |
| `fact_constructor_standing_snapshot` | `constructor_standing_snapshot_key`, `date_key`, `race_key`, `constructor_key`, `championship_position`, `championship_points`, `championship_wins` |
| `fact_driver_standing_snapshot` | `driver_standing_snapshot_key`, `date_key`, `race_key`, `driver_key`, `championship_position`, `championship_points`, `championship_wins` |
| `fact_pit_stop` | `pit_stop_key`, `date_key`, `race_key`, `driver_key`, `constructor_key`, `circuit_key`, `tyre_key`, `weather_key`, `stop_number`, `lap_number`, `pit_duration_ms`, `pit_duration_sec`, `openf1_pit_duration_sec`, `pit_duration_delta_ms`, `is_openf1_verified`, `is_valid_pitstop`, `tyre_age_at_start_laps`, `stint_length_laps`, `race_progress_pct` |
| `fact_race_result` | `race_result_key`, `result_id`, `date_key`, `race_key`, `driver_key`, `constructor_key`, `circuit_key`, `status_key`, `weather_key`, `driver_number`, `grid_position`, `finish_position`, `positions_gained`, `points`, `laps_completed`, `race_time_ms`, `gap_to_winner_ms`, `fastest_lap_ms`, `fastest_lap_speed_kph`, `is_classified`, `is_win`, `is_podium`, `is_points_finish`, `is_dnf`, `started_from_pitlane` |

## Appendix D: Useful source files to inspect next

| ถ้าอยากเข้าใจเรื่องนี้ | เปิดไฟล์นี้ |
|---|---|
| รายการปัญหาคุณภาพข้อมูลเต็ม | `02_ETL/profiling/issue_register.csv` |
| รายละเอียด profiling แบบ report | `02_ETL/profiling/data_quality_report.md` |
| โค้ด transform/load หลัก | `02_ETL/03_transform_load.py` |
| schema และ data dictionary source | `03_Data_Warehouse/build_schema_doc.py` |
| validation check ทั้งหมด | `02_ETL/04_validate_dw.py` และ `03_Data_Warehouse/validation_report.md` |
| dashboard query/join/metric logic | `04_Dashboard/dashboard_queries.py` |
| Streamlit UI layout | `04_Dashboard/app.py` |
