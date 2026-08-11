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
