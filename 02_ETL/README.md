# ETL Pipeline

รันจากโฟลเดอร์ `Project/`:

```powershell
python -m pip install -r requirements.txt
python 02_ETL/01_fetch_api_data.py
python 02_ETL/02_profile_data.py
python 02_ETL/03_transform_load.py
python 02_ETL/04_validate_dw.py
```

## ขั้นตอน

1. `01_fetch_api_data.py`: ดึง OpenF1 และ Ergast/Jolpica JSON; flatten เป็น staging CSV
2. `02_profile_data.py`: profile ข้อมูล; สร้าง Data Quality report และ issue register
3. `03_transform_load.py`: clean, conform keys, integrate 3 sources, คำนวณ measures, load DuckDB
4. `04_validate_dw.py`: ตรวจ table/PK/FK/grain/formula/aggregate preservation

## ผลลัพธ์

- `03_Data_Warehouse/f1_dw.duckdb`
- `03_Data_Warehouse/etl_run_summary.json`
- `03_Data_Warehouse/validation_report.md`

Pipeline สร้าง DB ผ่าน temporary file แล้ว replace เมื่อสำเร็จ จึงรันซ้ำได้โดยไม่สะสมแถวซ้ำ

## Source lineage ปัจจุบัน

- Formula 1 CSV: ผลการแข่งขัน ทีม นักขับ สนาม สถานะ และ pit stops
- Ergast/Jolpica API: ตรวจสอบรายการแข่ง 46 สนาม และสร้าง driver/constructor standing snapshots หลังจบแต่ละรอบ
- OpenF1 API: session, driver, pit-stop duration verification, stint/tyre และ weather enrichment
- `openf1_pit_stops.csv`: coalesce เวลารวมใน pit lane ตามลำดับ `pit_duration`, `lane_duration` แล้วเชื่อมด้วย race session + หมายเลขรถ + lap; ไม่ใช้ `stop_duration` เพราะเป็นเวลาที่รถหยุดนิ่งซึ่งเป็นคนละ measure; เชื่อมได้ 1,472/1,480 แถว และเวลาตรงกับ canonical CSV ภายใน 100 ms ทุกแถวที่เชื่อมได้
- `fact_pit_stop` ยังคง grain และระยะเวลาหลักจาก `pit_stops.csv` เพื่อรักษาประวัติครบช่วงปี 2011–2024; ค่า OpenF1, delta และ verification flag ถูกเก็บเพิ่มโดยไม่สร้างแถวซ้ำ ส่วน fact ที่ไม่มีคู่ OpenF1 ยังคงใช้ค่า canonical เดิม
