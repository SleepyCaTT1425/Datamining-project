# Raw Data and Source Inventory

โฟลเดอร์นี้เก็บหลักฐานข้อมูลต้นทางของโครงการ ห้ามแก้ไข raw files ด้วยมือ การ clean, flatten และ integrate ต้องทำผ่าน scripts ใน `02_ETL/` เท่านั้น

## แหล่งข้อมูล 3 แหล่ง

| แหล่ง | รูปแบบ | ขอบเขตที่ใช้ | หลักฐานในโฟลเดอร์ |
|---|---|---:|---|
| Formula 1 World Championship dataset | 14 CSV files | Warehouse ใช้ปี 2000–2024 | `*.csv` |
| Ergast/Jolpica API | Nested JSON | 2023–2024 | `api_ergast/` |
| OpenF1 API | JSON arrays/time-series | 2023–2024 | `api_openf1/` |

`_api_manifest.json` บันทึก URL, path, bytes, checksum และเวลา fetch ของ API raw files รวม 268 ไฟล์: Ergast/Jolpica 94 ไฟล์ และ OpenF1 174 ไฟล์

## Formula 1 CSV Inventory

ทุกไฟล์ถูกนำไป profile แต่ transform/load เลือกเฉพาะตารางที่ตรงกับ Business Questions และ grain ของ warehouse

| ไฟล์ | Rows | ใช้เข้า DW | เหตุผล |
|---|---:|:---:|---|
| `races.csv` | 1,125 | ✓ | race/date/circuit backbone และใช้กำหนดขอบเขตปี |
| `results.csv` | 26,759 | ✓ | canonical race-result grain, points, positions และ DNF |
| `drivers.csv` | 861 | ✓ | driver dimension |
| `constructors.csv` | 212 | ✓ | constructor dimension และ team lineage |
| `circuits.csv` | 77 | ✓ | circuit dimension |
| `status.csv` | 139 | ✓ | finish/DNF status และ status grouping |
| `pit_stops.csv` | 11,371 | ✓ | canonical pit-stop grain และ duration |
| `constructor_results.csv` | 12,625 | – | points สามารถคำนวณจาก `results.csv` ได้ จึงหลีกเลี่ยงข้อมูลซ้ำ |
| `constructor_standings.csv` | 13,391 | – | ใช้ Ergast API standings เพื่อแสดง multi-source integration |
| `driver_standings.csv` | 34,863 | – | ใช้ Ergast API standings เพื่อสร้าง periodic snapshots |
| `lap_times.csv` | 589,081 | – | grain ระดับ lap ไม่จำเป็นต่อ Business Questions ปัจจุบัน |
| `qualifying.csv` | 10,494 | – | grid position มีใน `results.csv`; q2/q3 มี structural missing สูง |
| `seasons.csv` | 75 | – | season และวันที่หาได้จาก `races.csv` |
| `sprint_results.csv` | 360 | – | ขอบเขต fact หลักกำหนดเป็น Grand Prix race result |

เครื่องหมาย “–” หมายถึงยังไม่โหลดเข้า warehouse ไม่ได้หมายถึงลบหรือไม่มีคุณค่า ไฟล์ยังคงเป็น source evidence และใช้ในการ profiling

## API Raw Files

### Ergast/Jolpica

โครงสร้างหลัก:

```text
api_ergast/{year}/
├── races.json
├── driver_standings_rXX.json
└── constructor_standings_rXX.json
```

Nested JSON ถูก flatten เป็น:

| Staging file | Rows | Columns | ใช้งาน |
|---|---:|---:|---|
| `ergast_races.csv` | 46 | 14 | ตรวจ race/date/circuit และ enrich `dim_race` |
| `ergast_driver_standings_by_round.csv` | 981 | 11 | `fact_driver_standing_snapshot` |
| `ergast_constructor_standings_by_round.csv` | 460 | 8 | `fact_constructor_standing_snapshot` |

### OpenF1

โครงสร้างหลัก:

```text
api_openf1/{year}/
├── meetings.json
├── sessions.json
└── session_{session_key}/
    ├── drivers.json
    ├── pit.json
    ├── stints.json
    └── weather.json
```

JSON และ time-series ถูก flatten เป็น:

| Staging file | Rows | Columns | ใช้งาน |
|---|---:|---:|---|
| `openf1_sessions.csv` | 241 | 15 | map race session เข้ากับ `dim_race` |
| `openf1_drivers.csv` | 879 | 15 | driver attributes และ headshot enrichment |
| `openf1_pit_stops.csv` | 1,480 | 11 | cross-source pit-duration verification |
| `openf1_stints.csv` | 2,659 | 11 | tyre compound, tyre age และ stint length |
| `openf1_weather.csv` | 7,309 | 13 | สรุป weather time-series เป็น race-level bands |

## Data Handling Rules

- เก็บ imported filename และ directory hierarchy เดิม
- ห้ามแก้ raw CSV/JSON เพื่อทำให้ผล validation ผ่าน
- ใช้ `_api_manifest.json` ตรวจ URL, checksum และเวลาที่ดึงข้อมูล
- output ที่ flatten แล้วต้องอยู่ใน `02_ETL/staging/`
- cleaned/integrated output ต้องอยู่ใน `03_Data_Warehouse/`
- ค่า `\N` ใน CSV ถูกตีความเป็น null ตอน ETL ไม่แก้ที่ source

รายละเอียด joins, quality fixes และ row-count reconciliation อยู่ใน [ETL README](../02_ETL/README.md)
