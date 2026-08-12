# ETL Pipeline

กระบวนการ ETL ทำงานตามลำดับ Extract → Clean → Transform → Integrate → Load → Validate และสามารถรันซ้ำได้โดยไม่แก้ข้อมูลด้วยมือ

## Quick Start

รันจาก project root:

```powershell
python -m pip install -r requirements.txt
python 02_ETL/01_fetch_api_data.py
python 02_ETL/02_profile_data.py
python 02_ETL/03_transform_load.py
python 02_ETL/04_validate_dw.py
python -m pytest -q
```

## Pipeline Stages

| ลำดับ | Script | Input | งานหลัก | Output |
|---:|---|---|---|---|
| 1 | `01_fetch_api_data.py` | Jolpica/OpenF1 APIs และ raw cache | ดาวน์โหลด JSON, เก็บ manifest, flatten nested/time-series data | `01_Raw_Data/api_*`, `02_ETL/staging/*.csv` |
| 2 | `02_profile_data.py` | 14 raw CSV + 8 staging CSV | column profiling, null/duplicate/key/unit/category checks | `profiling/column_profile.csv`, `issue_register.csv`, `data_quality_report.md` |
| 3 | `03_transform_load.py` | selected raw + staging tables | clean, conform keys, integrate, derive measures, build dimensions/facts | `03_Data_Warehouse/f1_dw.duckdb`, `etl_run_summary.json` |
| 4 | `04_validate_dw.py` | DuckDB + ETL summary | ตรวจ table/row/PK/FK/grain/formula/range/source reconciliation | `03_Data_Warehouse/validation_report.md` |

## Extract Options

ค่าเริ่มต้นดึงปี 2023–2024 จากทั้งสอง API และใช้ raw cache ที่มีอยู่:

```powershell
python 02_ETL/01_fetch_api_data.py
```

ตัวเลือกเพิ่มเติม:

```powershell
python 02_ETL/01_fetch_api_data.py --years 2023 2024
python 02_ETL/01_fetch_api_data.py --source ergast
python 02_ETL/01_fetch_api_data.py --source openf1
python 02_ETL/01_fetch_api_data.py --force
```

`--force` ดาวน์โหลดใหม่และควรใช้เฉพาะเมื่อจำเป็น เพราะ API raw files และ manifest เป็นหลักฐานการดึงข้อมูล

## Source Integration

| Source/staging table | Join or conforming rule | Warehouse result |
|---|---|---|
| `races.csv` | filter `year` 2000–2024; `raceId` เป็น canonical race id | `dim_race`, date/race scope |
| `results.csv` | `raceId`, `driverId`, `constructorId`, `statusId` | `fact_race_result` |
| `pit_stops.csv` | `(raceId, driverId, stop)` เป็น canonical pit grain | `fact_pit_stop` |
| `ergast_races.csv` | season + round พร้อมตรวจ date/circuit | `dim_race.ergast_verified`, source URL |
| Ergast driver standings | season + round + `driver_id` ↔ `driver_ref` | `fact_driver_standing_snapshot` |
| Ergast constructor standings | season + round + `constructor_id` ↔ `constructor_ref` | `fact_constructor_standing_snapshot` |
| `openf1_sessions.csv` | Race session + year/date/location | OpenF1 meeting/session keys ใน `dim_race` |
| `openf1_drivers.csv` | `name_acronym` ↔ driver code; number เป็น attribute | headshot/permanent-number enrichment |
| `openf1_pit_stops.csv` | session key + car number + lap | OpenF1 duration, delta และ verification flag ใน `fact_pit_stop` |
| `openf1_stints.csv` | session + driver + derived stop number | tyre, tyre age และ stint length |
| `openf1_weather.csv` | aggregate minute-level observations ต่อ race session | `dim_weather` และ weather keys ใน facts |

### OpenF1 Pit-stop Reconciliation

- canonical grain และ `pit_duration_ms` ยังคงมาจาก `pit_stops.csv`
- OpenF1 ใช้ตรวจสอบเพิ่มเติม ไม่สร้าง fact rows ใหม่
- duration รวมใน pit lane ใช้ `pit_duration` และ fallback ไป `lane_duration`
- ไม่ใช้ `stop_duration` เป็น fallback เพราะเป็นเวลาที่รถหยุดนิ่ง ไม่ใช่เวลารวมใน pit lane
- staging 1,480 แถว เชื่อมได้ 1,472 แถว; ทั้ง 1,472 แถวต่างจาก canonical ไม่เกิน 100 ms
- 8 แถวที่ไม่ match ยังคงค่า canonical เดิมและมี OpenF1 fields เป็น null/false

## Data Quality

Profiling พบ 21 issues ใน 9 ประเภท:

| ประเภท | Issues | ตัวอย่างการแก้ |
|---|---:|---|
| Invalid Value | 5 | grid 0 → null + `started_from_pitlane`; pit duration >60 วินาที → invalid flag |
| Missing Values | 4 | รักษา structural null; ไม่ impute เวลาที่ไม่มีหลักฐาน |
| Inconsistent Category | 4 | team lineage, status grouping, Unicode normalization |
| Mismatched Keys | 2 | ใช้ driver code แทนเบอร์รถ; conform circuit aliases |
| Unit mismatch | 2 | ใช้ milliseconds เป็น canonical; แยก race time กับ gap |
| Duplicate Records | 1 | ประกาศ race-result grain ระดับ driver-car-result |
| Date Format | 1 | normalize เป็น UTC และสร้าง `date_key` |
| Data Type | 1 | อ่าน `\N` เป็น null แล้ว cast types ชัดเจน |
| Semantic Consistency | 1 | แยก stationary `stop_duration` จาก pit-lane duration |

ดูรายละเอียดและ evidence ของ DQ-01 ถึง DQ-21 ที่:

- [Data Quality Report](profiling/data_quality_report.md)
- [Issue Register](profiling/issue_register.csv)
- [Column Profile](profiling/column_profile.csv)

## Transform and Load Options

ขอบเขตเริ่มต้นคือปี 2000–2024:

```powershell
python 02_ETL/03_transform_load.py
python 02_ETL/03_transform_load.py --scope-from 2020 --scope-to 2024
python 02_ETL/03_transform_load.py --db path/to/output.duckdb
```

Pipeline สร้างฐานข้อมูลใน temporary file ก่อน แล้ว replace ไฟล์ปลายทางเมื่อสำเร็จ จึงลดความเสี่ยงได้ฐานข้อมูลครึ่งชุดและไม่สะสมแถวซ้ำเมื่อรันใหม่

หาก DBeaver หรือ process อื่นเปิด DuckDB อยู่ ให้ disconnect ก่อนรัน transform/load

## Validation

ผลล่าสุด:

| Check group | ผล |
|---|---:|
| Warehouse checks | 82/82 PASS |
| Python tests | 15/15 PASS |
| Race fact rows | 10,079 |
| Pit-stop fact rows | 11,371 |
| Ergast driver snapshots | 981 |
| Ergast constructor snapshots | 460 |
| Duplicate fact grains | 0 |
| OpenF1 pit verification | 1,472/1,480 matched |

Validation ครอบคลุม schema existence, row counts, PK/FK, duplicate grain, date ranges, formula consistency, aggregate preservation และการใช้ข้อมูลจากแต่ละ API

## Outputs

- [ETL Run Summary](../03_Data_Warehouse/etl_run_summary.json)
- [Warehouse Validation Report](../03_Data_Warehouse/validation_report.md)
- [Data Warehouse README](../03_Data_Warehouse/README.md)
