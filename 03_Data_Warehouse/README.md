# Formula 1 Data Warehouse

DuckDB dimensional model สำหรับวิเคราะห์ผลการแข่งขัน pit stops อันดับสะสม ยาง และสภาพอากาศ โดยใช้ Star Schema ที่มี 4 fact tables และ 8 dimension tables

## Warehouse Files

| ไฟล์ | หน้าที่ |
|---|---|
| `f1_dw.duckdb` | ฐานข้อมูลที่ Dashboard ใช้งาน |
| `create_tables.sql` | DDL ที่ generate จาก schema definition |
| `build_schema_doc.py` | source of truth สำหรับ data dictionary และ schema HTML |
| `star_schema.html` | แผนภาพ Star Schema, attributes, grain, measures และ Business Questions |
| `etl_run_summary.json` | scope, source counts, table counts, match coverage และ database checksum |
| `validation_report.md` | ผลตรวจ warehouse 82 checks |

เปิด [star_schema.html](star_schema.html) ในเว็บเบราว์เซอร์เพื่อดู schema แบบเต็ม

## Fact Tables

| Fact | Rows | Grain | เหตุการณ์ที่บันทึก |
|---|---:|---|---|
| `fact_race_result` | 10,079 | 1 แถว = ผลการลงแข่งของนักขับ 1 คน ด้วยรถ 1 คัน ใน 1 Grand Prix | race result, points, positions, lap/time และ finish status |
| `fact_pit_stop` | 11,371 | 1 แถว = การเข้าพิท 1 ครั้ง ของนักขับ 1 คน ใน 1 การแข่งขัน | pit timing, lap, tyre/stint, weather และ OpenF1 verification |
| `fact_driver_standing_snapshot` | 981 | 1 แถว = อันดับสะสมของนักขับ 1 คน หลังจบ 1 รอบ | championship position, points และ wins |
| `fact_constructor_standing_snapshot` | 460 | 1 แถว = อันดับสะสมของทีม 1 ทีม หลังจบ 1 รอบ | constructor position, points และ wins |

Standings เป็น periodic snapshot และเป็น non-additive ข้ามเวลา จึงแยกจากคะแนนรายสนามเพื่อป้องกัน double counting

## Dimension Tables

| Dimension | Rows | Grain | Source/role |
|---|---:|---|---|
| `dim_date` | 9,132 | 1 วัน | generate จากช่วงวันที่ 2000–2024 |
| `dim_driver` | 126 | 1 นักขับ | drivers CSV + OpenF1 driver enrichment |
| `dim_constructor` | 38 | 1 ทีมใน 1 ยุค | constructors CSV + team lineage/era rules |
| `dim_circuit` | 38 | 1 สนาม | circuits CSV + OpenF1 location |
| `dim_race` | 479 | 1 Grand Prix | races CSV + Ergast verification + OpenF1 session keys |
| `dim_status` | 139 | 1 finish status | status CSV + status groups |
| `dim_tyre` | 6 | 1 tyre compound | OpenF1 stints |
| `dim_weather` | 14 | 1 weather-condition combination | aggregated OpenF1 weather |

ทุก fact เชื่อม dimension ด้วย surrogate keys และมี unknown members เมื่อ source enrichment ไม่มีคู่ที่เชื่อมได้

## Measures สำหรับ Business Performance

| Measure | สูตร | ใช้ตอบ |
|---|---|---|
| Total Points | `SUM(points)` | ผลงานรวมของทีม/นักขับ |
| Avg Points per Race | `SUM(points) / COUNT(DISTINCT race_key)` | เปรียบเทียบฤดูกาลที่จำนวนสนามต่างกัน |
| DNF Rate % | `SUM(is_dnf) * 100 / COUNT(*)` | ความน่าเชื่อถือของรถ/สนาม |
| Podium Rate % | `SUM(is_podium) * 100 / COUNT(*)` | ความสม่ำเสมอระดับหัวตาราง |
| Avg Positions Gained | `AVG(positions_gained)` | ผลงานวันแข่งเทียบกับกริด |
| Avg Pit Stop Duration | `AVG(pit_duration_sec)` เฉพาะ valid stops | ประสิทธิภาพทีมช่าง |
| Pit Stops per Race | `COUNT(*) / COUNT(DISTINCT race_key)` | รูปแบบกลยุทธ์ pit |
| Avg Stint Length | `AVG(stint_length_laps)` | การบริหารยาง |

Data dictionary แบบเต็มมี 30 measure columns รวม technical flags และ snapshot measures อยู่ใน `star_schema.html`

## Multi-source Lineage

```mermaid
flowchart LR
    CSV[Formula 1 CSV] --> R[fact_race_result]
    CSV --> P[fact_pit_stop]
    ER[Ergast standings] --> DS[fact_driver_standing_snapshot]
    ER --> CS[fact_constructor_standing_snapshot]
    ER --> DR[dim_race verification]
    OFS[OpenF1 sessions/drivers] --> DR
    OFP[OpenF1 pit/stints/weather] --> P
    OFP --> TY[dim_tyre]
    OFP --> WE[dim_weather]
```

Kaggle CSV เป็น canonical historical grain ส่วน API ใช้สร้าง facts ใหม่ที่ grain ต่างกันและ enrich/verify ข้อมูล โดยไม่ทับค่าต้นฉบับที่ไม่มีคู่ match

## Validation Status

ผลล่าสุดจาก `validation_report.md`:

- 82/82 checks ผ่าน
- PK/FK และ fact grains ไม่ซ้ำ
- source-to-fact row counts ตรงกับ ETL summary
- Total Points และ total pit duration ถูก preserve
- Ergast races verified 46/46
- OpenF1 pit stops match 1,472/1,480 และทุก matched duration ต่างไม่เกิน 100 ms
- OpenF1 unmatched 8 แถวยังคง canonical pit values

## การเปิดฐานข้อมูล

### DuckDB CLI/Python

```python
import duckdb

connection = duckdb.connect("03_Data_Warehouse/f1_dw.duckdb", read_only=True)
print(connection.execute("SHOW TABLES").fetchall())
```

### DBeaver

เลือก DuckDB connection แล้วเปิด `f1_dw.duckdb` โดยตรง ควร disconnect DBeaver ก่อนรัน `03_transform_load.py` เพราะ Windows ไม่อนุญาตให้ replace database ที่ถูก lock อยู่

## Regenerate Schema Documentation

```powershell
python 03_Data_Warehouse/build_schema_doc.py
```

อย่าแก้ `create_tables.sql` หรือ `star_schema.html` โดยตรง ให้แก้ `build_schema_doc.py` แล้ว generate ใหม่เพื่อให้ DDL และเอกสารตรงกัน
