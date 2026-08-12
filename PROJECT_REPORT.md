# Formula 1 Performance Analytics: Mini Data Warehouse and Dashboard

## Technical Summary

โครงการนี้สร้างกระบวนการ Data Analytics แบบครบวงจรจากข้อมูล Formula 1 สามแหล่ง ได้แก่ Formula 1 CSV, Ergast/Jolpica API และ OpenF1 API ข้อมูลถูกเก็บเป็น raw evidence, profile ปัญหาคุณภาพ, flatten เป็น staging, clean และ integrate ก่อนโหลดเข้า DuckDB Star Schema แล้วนำเสนอผ่าน Interactive Streamlit Dashboard

Warehouse ครอบคลุมผลการแข่งขันปี 2000–2024 จำนวน 10,079 race-result rows และ pit stops จำนวน 11,371 rows พร้อม standings snapshots จาก Ergast API และ tyre/weather enrichment จาก OpenF1 API แบบจำกัดช่วงปี 2023–2024 โครงสร้างปลายทางมี 4 fact tables, 8 dimension tables และผ่าน automated warehouse validation 82/82 checks รวมถึง Python tests 15/15 tests

การรวมหลายแหล่งไม่ได้ทำเพียงวางไฟล์ไว้ร่วมกัน: Ergast races ถูกใช้ตรวจสอบ 46 races, Ergast standings ถูกสร้างเป็น periodic snapshot facts 981 และ 460 rows ส่วน OpenF1 pit stops เชื่อมกับ canonical pit fact ได้ 1,472 จาก 1,480 rows โดย matched durations ทั้งหมดต่างกันไม่เกิน 100 ms และไม่เปลี่ยน grain หรือจำนวนแถวของ fact เดิม

## 1. Business Requirements

### 1.1 Business Problem

ข้อมูลที่ใช้วิเคราะห์ผลงาน Formula 1 กระจายอยู่ในหลายไฟล์และหลาย API แต่ละแหล่งมี grain, identifiers, ช่วงปี รูปแบบเวลา และความหมายของ measures ไม่เหมือนกัน การวิเคราะห์จากไฟล์เดียวจึงตอบได้เพียงบางมิติและเสี่ยงเกิดข้อผิดพลาด เช่น double counting standings, join นักขับด้วยเบอร์รถผิด, รวมเวลาที่รถหยุดนิ่งกับเวลารวมใน pit lane หรือเปรียบเทียบทีมที่เปลี่ยนชื่อข้ามยุคโดยไม่ conform lineage

โครงการจึงสร้าง Mini Data Warehouse ที่รวมข้อมูลผลการแข่งขัน คะแนน pit stops standings ยาง และสภาพอากาศไว้ใน dimensional model เดียว พร้อม data-quality controls และ dashboard เพื่อให้การเปรียบเทียบทีม นักขับ สนาม และกลยุทธ์ใช้ definitions เดียวกันและตรวจสอบย้อนกลับไปยัง source ได้

### 1.2 Stakeholders

| Stakeholder | การใช้งานที่ระบบสนับสนุน |
|---|---|
| F1 performance analyst | เปรียบเทียบคะแนน ความสม่ำเสมอ DNF และ positions gained |
| Race strategist | วิเคราะห์ pit frequency, stint length, tyre/weather context และ finish outcome |
| Team management | ติดตาม performance trend และ reliability benchmark |
| Pit-crew operations analyst | เปรียบเทียบ valid pit-stop duration ระหว่างทีมและฤดูกาล |
| Motorsport media analyst / informed fan | สำรวจข้อมูลย้อนหลังผ่าน filters และสร้าง evidence-backed narratives |

Dashboard นี้เป็นระบบวิเคราะห์ข้อมูลสาธารณะ ไม่ใช่ระบบ telemetry แบบ real-time และไม่ควรใช้แทนข้อมูลภายในของทีมแข่ง

### 1.3 Business Questions

| ID | Business Question | Tables | Measures |
|---|---|---|---|
| BQ1 | ทีมไหนทำคะแนนได้ดีที่สุดในแต่ละฤดูกาล และแนวโน้มเป็นอย่างไร | `fact_race_result`, `dim_constructor`, `dim_date` | Total Points, Avg Points per Race |
| BQ2 | ทีมช่างของทีมไหนเข้าพิทได้เร็วที่สุด และดีขึ้นหรือแย่ลงเมื่อเทียบกับฤดูกาลก่อน | `fact_pit_stop`, `dim_constructor`, `dim_date` | Avg Pit Stop Duration |
| BQ3 | สนามไหนมีอัตราการออกจากการแข่งขันสูงที่สุด และสาเหตุหลักคืออะไร | `fact_race_result`, `dim_circuit`, `dim_status` | DNF Rate % |
| BQ4 | สภาพอากาศและอุณหภูมิแทร็กสัมพันธ์กับกลยุทธ์ยางและจำนวนครั้งเข้าพิทอย่างไร | `fact_pit_stop`, `dim_weather`, `dim_tyre` | Pit Stops per Race, Avg Stint Length |
| BQ5 | นักขับคนไหนไต่อันดับจากกริดได้ดีที่สุด | `fact_race_result`, `dim_driver` | Avg Positions Gained |
| BQ6 | กลยุทธ์ 1-stop, 2-stop และ 3+-stop ให้อันดับปลายทางต่างกันอย่างไรในแต่ละสนาม | `fact_pit_stop`, `fact_race_result`, `dim_circuit` | Pit Stops per Race, Avg Finish Position |

### 1.4 Business Performance Measures

| Measure | Definition | ประโยชน์ |
|---|---|---|
| Total Points | `SUM(points)` | วัดผลงานรวมของทีม/นักขับในช่วงที่เลือก |
| Avg Points per Race | `SUM(points) / COUNT(DISTINCT race_key)` | เปรียบเทียบฤดูกาลที่มีจำนวนสนามไม่เท่ากัน |
| DNF Rate % | `SUM(is_dnf) * 100 / COUNT(*)` | วัดความน่าเชื่อถือและความเสี่ยงเสียคะแนน |
| Podium Rate % | `SUM(is_podium) * 100 / COUNT(*)` | วัดความสม่ำเสมอระดับหัวตาราง |
| Avg Positions Gained | `AVG(grid_position - finish_position)` เฉพาะ grid ที่ valid | วัดผลงานวันแข่งเทียบกับตำแหน่งออกตัว |
| Avg Pit Stop Duration | `AVG(pit_duration_sec)` เมื่อ `is_valid_pitstop = true` | เปรียบเทียบประสิทธิภาพทีมช่างโดยไม่นับ non-standard stops |
| Pit Stops per Race | `COUNT(*) / COUNT(DISTINCT race_key)` | สรุปรูปแบบกลยุทธ์การเข้าพิท |
| Avg Stint Length | `AVG(stint_length_laps)` | ประเมินการบริหารอายุยาง |

## 2. Data Sources and Metadata

### 2.1 Source Overview

| Source | Format | Scope used | Raw evidence | Role |
|---|---|---:|---|---|
| Formula 1 World Championship dataset | 14 relational CSV files | 2000–2024 | `01_Raw_Data/*.csv` | historical canonical results and pit-stop grain |
| Ergast/Jolpica API | nested JSON | 2023–2024 | 94 JSON files | race conformance and standings snapshots |
| OpenF1 API | JSON arrays and minute-level time series | 2023–2024 | 174 JSON files | session, driver, pit, stint/tyre and weather enrichment |

API manifest มี 268 entries ขนาดรวมประมาณ 4.0 MB และบันทึก URL, relative path, bytes, checksum และ fetch timestamp ของทุก raw API response

แหล่งข้อมูล:

- Formula 1 dataset: https://www.kaggle.com/datasets/rohanrao/formula-1-world-championship-1950-2020
- Jolpica F1 API: https://api.jolpi.ca/ergast/f1/
- OpenF1 API: https://openf1.org/

### 2.2 Formula 1 CSV Inventory and Selection

ทุกไฟล์ถูก profile แต่ warehouse เลือกใช้ 7 จาก 14 ตารางเพื่อให้ตรงกับ Business Questions และลดข้อมูลซ้ำ

| Table | Rows | Columns | Load to DW | Selection decision |
|---|---:|---:|:---:|---|
| `races.csv` | 1,125 | 18 | ✓ | race/date/circuit backbone และกำหนด scope |
| `results.csv` | 26,759 | 18 | ✓ | canonical result grain, points, positions และ status key |
| `drivers.csv` | 861 | 9 | ✓ | driver master data |
| `constructors.csv` | 212 | 5 | ✓ | constructor master และ lineage |
| `circuits.csv` | 77 | 9 | ✓ | circuit master data |
| `status.csv` | 139 | 2 | ✓ | finish/DNF reason grouping |
| `pit_stops.csv` | 11,371 | 7 | ✓ | canonical pit-stop grain and duration |
| `constructor_results.csv` | 12,625 | 5 | – | constructor points aggregate ได้จาก result rows |
| `constructor_standings.csv` | 13,391 | 7 | – | ใช้ Ergast API standings เพื่อให้เกิด multi-source fact |
| `driver_standings.csv` | 34,863 | 7 | – | ใช้ Ergast API periodic snapshots |
| `lap_times.csv` | 589,081 | 6 | – | lap-level grain อยู่นอก Business Questions ปัจจุบัน |
| `qualifying.csv` | 10,494 | 9 | – | grid มีใน results; q2/q3 มี structural missing สูง |
| `seasons.csv` | 75 | 2 | – | year/date scope มีใน races |
| `sprint_results.csv` | 360 | 16 | – | fact หลักกำหนดเฉพาะ Grand Prix race result |

ตารางที่ไม่โหลดเข้า DW ยังถูกเก็บเป็น source evidence และใช้ตรวจ metadata/data quality ไม่ถูกลบหรือดัดแปลง

### 2.3 API Staging Metadata

Nested JSON ถูก flatten เป็น 8 staging CSV เพื่อให้ตรวจ schema, profile และ integrate ได้แบบ repeatable

| Staging table | Rows | Columns | Destination/use |
|---|---:|---:|---|
| `ergast_races.csv` | 46 | 14 | `dim_race` conformance and source URL |
| `ergast_driver_standings_by_round.csv` | 981 | 11 | `fact_driver_standing_snapshot` |
| `ergast_constructor_standings_by_round.csv` | 460 | 8 | `fact_constructor_standing_snapshot` |
| `openf1_sessions.csv` | 241 | 15 | OpenF1 keys in `dim_race` |
| `openf1_drivers.csv` | 879 | 15 | `dim_driver` enrichment |
| `openf1_pit_stops.csv` | 1,480 | 11 | duration verification in `fact_pit_stop` |
| `openf1_stints.csv` | 2,659 | 11 | `dim_tyre`, tyre age and stint length |
| `openf1_weather.csv` | 7,309 | 13 | race-level weather bands and `dim_weather` |

### 2.4 Source Data Previews

ตัวอย่างต่อไปนี้แสดงเฉพาะคอลัมน์สำคัญและ 3 rows แรก ไม่ใช่ข้อมูลทั้งหมด

#### `races.csv`

| raceId | year | round | circuitId | name | date |
|---:|---:|---:|---:|---|---|
| 1 | 2009 | 1 | 1 | Australian Grand Prix | 2009-03-29 |
| 2 | 2009 | 2 | 2 | Malaysian Grand Prix | 2009-04-05 |
| 3 | 2009 | 3 | 17 | Chinese Grand Prix | 2009-04-19 |

#### `results.csv`

| resultId | raceId | driverId | constructorId | grid | positionOrder | points | statusId |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 18 | 1 | 1 | 1 | 1 | 10 | 1 |
| 2 | 18 | 2 | 2 | 5 | 2 | 8 | 1 |
| 3 | 18 | 3 | 3 | 7 | 3 | 6 | 1 |

#### `pit_stops.csv`

| raceId | driverId | stop | lap | duration | milliseconds |
|---:|---:|---:|---:|---:|---:|
| 841 | 153 | 1 | 1 | 26.898 | 26,898 |
| 841 | 30 | 1 | 1 | 25.021 | 25,021 |
| 841 | 17 | 1 | 11 | 23.426 | 23,426 |

#### `ergast_driver_standings_by_round.csv`

| season | round | driver_id | position | points | wins | constructor_id |
|---:|---:|---|---:|---:|---:|---|
| 2023 | 1 | max_verstappen | 1 | 25 | 1 | red_bull |
| 2023 | 1 | perez | 2 | 18 | 0 | red_bull |
| 2023 | 1 | alonso | 3 | 15 | 0 | aston_martin |

#### `openf1_pit_stops.csv`

| session_key | driver_number | lap_number | pit_duration | lane_duration | stop_duration | year |
|---:|---:|---:|---:|---:|---:|---:|
| 9102 | 4 | 1 | 37.7 | 37.7 | null | 2023 |
| 9102 | 77 | 5 | 23.6 | 23.6 | null | 2023 |
| 9102 | 27 | 8 | 22.2 | 22.2 | null | 2023 |

`pit_duration`/`lane_duration` หมายถึงเวลารวมใน pit lane ขณะที่ `stop_duration` หมายถึงเวลาที่รถหยุดนิ่ง จึงไม่ใช้แทนกันแม้มีหน่วยเป็นวินาทีเหมือนกัน

#### `openf1_weather.csv`

| session_key | timestamp UTC | air temp °C | track temp °C | rainfall | humidity % | year |
|---:|---|---:|---:|---:|---:|---:|
| 7953 | 2023-03-05 14:01:47 | 29.8 | 35.1 | 0 | 19 | 2023 |
| 7953 | 2023-03-05 14:02:47 | 29.7 | 35.0 | 0 | 19 | 2023 |
| 7953 | 2023-03-05 14:03:47 | 29.7 | 34.9 | 0 | 19 | 2023 |

## 3. Data Quality Problems and Resolutions

Profiling ตรวจพบ 21 issues ใน 9 ประเภท ได้แก่ Missing Values, Duplicate Records, Date Format, Inconsistent Category, Mismatched Keys, Invalid Values, Unit mismatch, Data Type และ Semantic Consistency รายละเอียดทุก issue อยู่ใน `02_ETL/profiling/issue_register.csv`

### 3.1 Representative Issues

| ID | Problem/evidence | Risk | Resolution |
|---|---|---|---|
| DQ-01 | race time fields ว่าง 19,079/26,759 rows | average race time เพี้ยน | ใช้ `is_classified` และกรองเฉพาะเวลาที่มีความหมาย |
| DQ-05 | `stop_duration` มีความหมายต่างจาก pit-lane duration | เปรียบเทียบคนละ measure | coalesce เฉพาะ `pit_duration` → `lane_duration` |
| DQ-06 | มี 91 legacy duplicate driver-race rows | fan-out หากประกาศ grain ผิด | ใช้ `resultId` และประกาศ grain ระดับ driver-car-result |
| DQ-07 | driver numbers 1 และ 50 ไม่ match ข้ามแหล่ง | ข้อมูล OpenF1 หลุด | join driver ด้วย code/name acronym ไม่ใช้เบอร์เป็น master key |
| DQ-08 | circuit names ไม่ตรงกัน 5 ชื่อ | race/session join ไม่ครบ | normalize และใช้ circuit alias mapping |
| DQ-09 | ทีมเดียวเปลี่ยนชื่อหลายครั้ง | trend ข้ามยุคแตกเป็นหลายทีม | team lineage และ constructor era attributes |
| DQ-13 | status 139 categories ละเอียดเกินวิเคราะห์ | DNF chart กระจัดกระจาย | group เป็น Finished/Lapped/Mechanical/Accident/Disqualified/Other |
| DQ-15 | timestamp มี 4 formats | date/session joins ผิด | normalize UTC และสร้าง integer `date_key` |
| DQ-16 | pit duration มี seconds และ `m:ss.mmm` | cast เป็น float ผิด | ใช้ `milliseconds` เป็น canonical source |
| DQ-17 | race `time` ปน total time กับ winner gap | measure ไม่มีความหมาย | ใช้ milliseconds และแยก `gap_to_winner_ms` |
| DQ-18 | CSV ใช้ `\N` เป็น null | numeric columns กลายเป็น string | `na_values=['\N']` และ explicit casting |
| DQ-20 | pit durations >60 วินาที 517 rows | average pit performance สูงผิดจริง | สร้าง `is_valid_pitstop` ช่วง 15–60 วินาที |
| DQ-21 | grid 0 หมายถึง pit-lane start | positions gained ติดลบผิด | grid 0 → null และ `started_from_pitlane = true` |

### 3.2 Quality Outputs

- `column_profile.csv`: dtype, null count, null percentage, unique count และ sample value รายคอลัมน์
- `issue_register.csv`: issue id, category, source, evidence, impact และ fix plan
- `data_quality_report.md`: narrative report และ summary tables
- `validation_report.md`: post-load checks เทียบ warehouse กับ source summary

## 4. Data Warehouse Design

### 4.1 Design Choice

ใช้ dimensional modeling เพราะ Business Questions ต้อง aggregate ตาม season, team, driver, circuit, status, tyre และ weather หลายมิติ Facts ที่ grain ต่างกันถูกแยกเป็นคนละตารางแทนการรวมทุกอย่างไว้ใน wide table ซึ่งจะทำให้ pit rows fan-out และ standings ถูก sum ซ้ำ

แผนภาพและ data dictionary แบบเต็ม: `03_Data_Warehouse/star_schema.html`

### 4.2 Fact Tables and Grain

| Fact | Rows | Grain | Primary event/source |
|---|---:|---|---|
| `fact_race_result` | 10,079 | ผลการลงแข่งของ driver 1 คน ด้วยรถ 1 คัน ใน race 1 รายการ | `results.csv` |
| `fact_pit_stop` | 11,371 | pit stop 1 ครั้ง ของ driver 1 คน ใน race 1 รายการ | `pit_stops.csv` + OpenF1 enrichment |
| `fact_driver_standing_snapshot` | 981 | standings ของ driver 1 คน หลังจบ round 1 รอบ | Ergast API |
| `fact_constructor_standing_snapshot` | 460 | standings ของ constructor 1 ทีม หลังจบ round 1 รอบ | Ergast API |

Surrogate primary keys ใช้ระบุ fact rows ส่วน foreign keys เชื่อมกับ conformed dimensions Standings snapshots ไม่ควร sum ข้ามเวลาเพราะ points/wins เป็นค่าที่สะสมแล้ว

### 4.3 Dimension Tables

| Dimension | Rows | Grain | Key attributes |
|---|---:|---|---|
| `dim_date` | 9,132 | 1 วัน | year, quarter, month, week, weekend, season phase |
| `dim_driver` | 126 | 1 driver | code, name, nationality, DOB, number, headshot, OpenF1 flag |
| `dim_constructor` | 38 | 1 team-era | lineage, era, nationality, current flag |
| `dim_circuit` | 38 | 1 circuit | location, country, coordinates, altitude |
| `dim_race` | 479 | 1 Grand Prix | season, round, timestamp, laps, Ergast/OpenF1 keys |
| `dim_status` | 139 | 1 status | status group, finished/mechanical flags |
| `dim_tyre` | 6 | 1 compound | compound group, slick flag, relative softness |
| `dim_weather` | 14 | 1 condition combination | track/air temperature band, rain, night-race flag |

### 4.4 Source-to-Warehouse Lineage

```mermaid
flowchart TB
    K[Formula 1 CSV] --> RR[fact_race_result]
    K --> PS[fact_pit_stop]
    E1[Ergast races] --> R[dim_race]
    E2[Ergast driver standings] --> DS[fact_driver_standing_snapshot]
    E3[Ergast constructor standings] --> CS[fact_constructor_standing_snapshot]
    O1[OpenF1 sessions] --> R
    O2[OpenF1 drivers] --> D[dim_driver]
    O3[OpenF1 pit stops] --> PS
    O4[OpenF1 stints] --> PS
    O4 --> T[dim_tyre]
    O5[OpenF1 weather] --> W[dim_weather]
    W --> RR
    W --> PS
```

## 5. ETL Process

### 5.1 Extract

`01_fetch_api_data.py` ดึง Jolpica และ OpenF1 JSON โดย default ปี 2023–2024 เก็บ raw responses ตาม year/session hierarchy และบันทึก manifest ก่อน flatten เป็น 8 staging CSV หากไม่ใช้ `--force` script จะ reuse cache ทำให้รันซ้ำได้และลด API requests

### 5.2 Clean and Profile

`02_profile_data.py` อ่าน raw CSV ด้วย `\N` เป็น null ตรวจ schema, nulls, duplicates, invalid values, key mismatch, category inconsistency และ unit problems แล้วสร้าง profiling outputs โดยไม่แก้ source files

### 5.3 Transform

`03_transform_load.py` จำกัด historical scope ที่ปี 2000–2024 แล้ว:

- normalize dates/timestamps และสร้าง date keys
- cast numeric fields และ preserve meaningful nulls
- derive points/positions/DNF/podium/classification flags
- derive valid pit-stop flag, stint length และ race progress
- conform driver, constructor, circuit, race และ status keys
- aggregate OpenF1 minute-level weather เป็น race-level condition bands
- สร้าง constructor lineage/era เพื่อรองรับการเปลี่ยนชื่อทีม

### 5.4 Integrate

#### Ergast/Jolpica Integration

- `ergast_races.csv` เชื่อมด้วย season + round และตรวจ date/circuit กับ `dim_race`
- 46/46 scoped races ได้ `ergast_verified = true`
- driver standings 981 rows และ constructor standings 460 rows ถูกโหลดเป็น periodic snapshot facts
- แยก standings facts จาก race results เพื่อไม่ sum cumulative points ซ้ำ

#### OpenF1 Race/Driver Integration

- เลือกเฉพาะ session ชื่อ Race ที่ไม่ถูกยกเลิก
- map session เข้ากับ race จาก year/date/location context
- race sessions เชื่อมได้ 46 รายการ
- driver enrichment ใช้ driver code/name acronym เป็น key หลัก ไม่ใช้เบอร์รถเป็น master key

#### OpenF1 Pit-stop Integration

- canonical fact ยังใช้ `(raceId, driverId, stop)` และ duration จาก Kaggle CSV
- OpenF1 join ด้วย `(openf1_session_key, driver_number, lap_number)`
- OpenF1 staging 1,480 rows เชื่อมกับ fact ได้ 1,472 rows หรือประมาณ 99.46%
- matched rows ทั้งหมดมี duration delta ระหว่าง -99 ถึง 0 ms ซึ่งอยู่ใน tolerance 100 ms
- 8 unmatched rows ไม่สร้าง duplicate facts และยังใช้ canonical pit measures ได้
- `stop_duration` ไม่ถูกใช้เป็น pit-lane fallback เพราะเป็น stationary time คนละความหมาย

#### Tyre and Weather Integration

- OpenF1 stints เชื่อมผ่าน session, driver และ derived stop number
- compound, tyre age และ stint length ถูกเพิ่มใน pit fact
- weather 7,309 observations ถูก aggregate ต่อ race session แล้วจัดเป็น temperature/track/rain/night bands

### 5.5 Load

Tables ถูกสร้างเป็น temporary DuckDB แล้ว replace `f1_dw.duckdb` เมื่อ load สำเร็จ วิธีนี้ช่วยให้ rerun แบบ idempotent ไม่สะสม duplicate rows และลดความเสี่ยงที่ database ปลายทางอยู่ในสถานะครึ่งชุด

### 5.6 Row-count Reconciliation

| Stage/table | Rows |
|---|---:|
| Scoped races | 479 |
| Scoped race results → `fact_race_result` | 10,079 → 10,079 |
| Canonical pit stops → `fact_pit_stop` | 11,371 → 11,371 |
| Ergast driver standings → driver snapshot fact | 981 → 981 |
| Ergast constructor standings → constructor snapshot fact | 460 → 460 |
| OpenF1 pit staging | 1,480 |
| OpenF1 pit rows matched to canonical fact | 1,472 |

## 6. Validation and Robustness Checks

`04_validate_dw.py` เปรียบเทียบ warehouse กับ `etl_run_summary.json` และตรวจ 82 conditions

| Validation area | Examples | Result |
|---|---|---:|
| Schema completeness | expected facts/dimensions/columns exist | PASS |
| Primary/foreign keys | no null/duplicate PK; FK resolves | PASS |
| Grain | no duplicate race-result/pit/snapshot grains | PASS |
| Formula consistency | points, position, pit seconds, delta and flags | PASS |
| Range/semantic checks | dates, positions, valid pit threshold, standings | PASS |
| Aggregate preservation | total points and total pit milliseconds | PASS |
| Multi-source coverage | Ergast/OpenF1 match and use rates | PASS |
| Overall | 82/82 checks | PASS |

Automated Python tests ผ่าน 15/15 tests และครอบคลุม Ergast enrichment/scope, standings grains, OpenF1 pit reconciliation, duration fallback, semantic separation ของ stationary time, dashboard metrics, filters และ query helpers

## 7. Interactive Dashboard

Dashboard พัฒนาด้วย Streamlit + Plotly + Altair และ query DuckDB โดยตรง

Live URL: https://sleepycatt1425-datamining-project-dashboardapp.streamlit.app/

### 7.1 Headline KPIs

- Total Points
- DNF Rate
- Average Valid Pit Stop

### 7.2 Visualizations

| Chart | Purpose | Interaction |
|---|---|---|
| Team Points by Season | BQ1 time trend | season/team filters, hover |
| Pit-stop Time by Team and Season | BQ2 time trend/comparison | season/team filters |
| Highest DNF-rate Circuits | BQ3 risk comparison | circuit filters and cause label |
| Tyre and Weather Strategy | BQ4 grouped comparison | season/team/driver/circuit filters |
| Positions Gained by Driver | BQ5 driver comparison | driver and season filters |
| Pit Strategy vs Finish Position | BQ6 strategy comparison by circuit | circuit and global filters |
| Championship Standings Progression by Round | Ergast driver/constructor championship snapshot progression | standing type, season, entities, and snapshot measure |

### 7.3 Interactive Controls

- season range slider
- constructor multiselect
- driver multiselect
- circuit multiselect
- standing type selector (Driver or Constructor)
- standings season selector
- standings entity multiselect
- snapshot measure selector (Position, Points, or Wins)
- CSV download of filtered constructor-points summary

The standings visualization reads the Ergast periodic-snapshot fact tables. Each
point represents the cumulative championship position, points, or wins after a
specific round; it is plotted by round and is not summed across rounds. The
position axis is reversed so championship position 1 appears at the top.

Dashboard สร้าง insight/recommendation อย่างน้อย 5 ข้อตาม active filters และมี sample thresholds/fallback warnings เพื่อไม่สรุปจากกลุ่มข้อมูลที่เล็กเกินไป

## 8. Business Insights and Interpretation Rules

ระบบสามารถระบุทีมคะแนนสูงสุด ทีม pit เร็วที่สุด สนาม DNF สูง นักขับที่ไต่อันดับดี tyre/weather combination ที่ stint ยาว และ pit strategy ที่สัมพันธ์กับ finish position อย่างไรก็ตาม insight เหล่านี้เป็น descriptive associations จากข้อมูลสาธารณะ ไม่พิสูจน์เหตุและผล

หลักการตีความ:

- แสดง sample size หรือใช้ minimum-entry threshold ก่อนจัดอันดับ
- ใช้ valid pit stops 15–60 วินาทีสำหรับ performance comparison
- จำกัดข้อสรุป tyre/weather ที่ช่วง 2023–2024 ซึ่งมี enrichment จริง
- เปรียบเทียบ filtered view กับภาพรวมก่อนสรุปเชิงกลยุทธ์
- ไม่ถือว่ากลยุทธ์ pit เป็นสาเหตุของอันดับปลายทาง เพราะยังมีผลจากรถ นักขับ สนาม safety car และ race events

## 9. Generative AI Usage and Verification

AI Usage Log บันทึก 6 prompts สำคัญ พร้อมคำแนะนำ สิ่งที่นำไปใช้/แก้ไข และวิธีตรวจสอบ

| Prompt | งานที่ AI ช่วย | การตรวจสอบ |
|---|---|---|
| Streamlit Dashboard | layout, queries, charts, filters, insights | unit tests + one-off local UI smoke check |
| Deployment preparation | track database/dependencies และ deployment coordinates | checksum, Git status, dashboard tests |
| Ergast lineage repair | race verification และ periodic snapshot facts | red-green tests, row/grain/FK checks |
| OpenF1 pit integration | cross-source duration reconciliation | 1,472/1,480 matches, delta tolerance, grain checks |
| Luna review | review schema drift tests และ null-safe validation | 14 tests, 82 checks และ regenerated artifacts |
| Luna High standings integration | load Ergast standings facts, rename the dashboard query module, and add the progression chart | 15 tests, warehouse row counts, and Streamlit AppTest |

AI output ไม่ถูกถือว่าเป็นหลักฐานด้วยตัวเอง ข้อเสนอที่เกี่ยวกับข้อมูลถูกตรวจด้วย source metadata, row counts, explicit formulas, database validation, regression tests และ dashboard runtime tests

## 10. Limitations and Open Questions

- historical race-result scope จำกัดปี 2000–2024 แม้ raw CSV มีตั้งแต่ปี 1950
- canonical pit-stop data เริ่มปี 2011
- OpenF1 tyre/weather/session enrichment มีรายละเอียดหลักในปี 2023–2024
- OpenF1 pit records 8 จาก 1,480 rows ไม่ match กับ canonical fact
- constructor lineage เป็น curated analytical grouping และควรทบทวนหากขยายก่อนปี 2000
- dashboard เป็น descriptive analytics ไม่ใช่ predictive หรือ causal model
- ยังไม่ได้ทำ incremental load; pipeline ปัจจุบัน rebuild scoped warehouse ทั้งชุด

คำถามสำหรับการพัฒนาต่อ:

- ควรเพิ่ม lap-level fact เพื่อวิเคราะห์ pace degradation หรือไม่
- ควรขยาย OpenF1 coverage ไปฤดูกาลใหม่ผ่าน incremental load อย่างไร
- ควรสร้าง controlled experiment/simulation ใดเพื่อแยกผลของ pit strategy ออกจาก car performance
- ควรเพิ่ม data-quality alert เมื่อ API schema หรือ match rate เปลี่ยนหรือไม่

## 11. Reproducibility and Links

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

Artifacts สำคัญ:

- GitHub: https://github.com/SleepyCaTT1425/Datamining-project
- Dashboard: https://sleepycatt1425-datamining-project-dashboardapp.streamlit.app/
- Data quality report: `02_ETL/profiling/data_quality_report.md`
- Star Schema: `03_Data_Warehouse/star_schema.html`
- ETL summary: `03_Data_Warehouse/etl_run_summary.json`
- Validation report: `03_Data_Warehouse/validation_report.md`
- AI Usage Log: `05_AI_Usage_Log/ai_usage_log.md`
