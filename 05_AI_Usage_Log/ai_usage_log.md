# AI Usage Log

## Prompt 1 — Streamlit Dashboard Implementation

- Date: 2026-08-11
- Prompt: เริ่มเขียน `04_Dashboard/app.py` สำหรับ Interactive Dashboard จาก Data Warehouse ที่สร้างและตรวจสอบแล้ว โดยยังไม่ต้องเปิดแอปให้ผู้ใช้ใช้งานในรอบนี้
- AI suggestion: ใช้ Streamlit + Plotly เชื่อม DuckDB โดยตรง แยก data/query helpers ออกจาก UI และสร้าง Dashboard ที่มี 3 KPI, 6 กราฟ, 4 filters และ filter-aware insights
- Used or edited by group: ใช้โครง Streamlit และ metric definitions จาก Star Schema เดิม ปรับกราฟ BQ4 ให้ใช้ track-temperature/weather/tyre และปรับ BQ6 ให้เปรียบเทียบกลยุทธ์แยกตามสนาม
- Verification: รัน unit tests กับ metric/filter/query helpers, ตรวจ SQL กับ schema ปัจจุบัน, และใช้ Streamlit AppTest กับข้อมูลจริงเพื่อตรวจ 3 KPI, 6 charts, filters และ runtime exceptions

## Prompt 2 — Prepare Streamlit Cloud Deployment

- Date: 2026-08-11
- Prompt: เตรียม repository ให้พร้อม deploy โดยนำ DuckDB ออกจาก `.gitignore`, commit และ push ทุกอย่างให้ครบโดยไม่ต้องให้ผู้ใช้รันคำสั่งเอง
- AI suggestion: Track the validated DuckDB snapshot used by the app, preserve ignores for DuckDB WAL/temp files, document the Community Cloud repository coordinates, and push the deployment state to `main`
- Used or edited by group: ใช้แนวทาง track เฉพาะ `f1_dw.duckdb` สำหรับ deploy โดยยัง ignore working files
- Verification: ตรวจ database SHA-256 กับ ETL summary, ตรวจว่าไฟล์ไม่ถูก ignore, รัน Dashboard tests และตรวจสถานะ remote หลัง push

## Prompt 3 — Repair Ergast Source Lineage

- Date: 2026-08-11
- Prompt: ตรวจพบว่า Ergast API ถูกดึงและ profile แล้ว แต่ transform/load ไม่ได้นำ staging ไปใช้ ให้ย้อนซ่อม ETL ทีละส่วน โดยเริ่มจาก Ergast races และ driver/constructor standings
- AI suggestion: ใช้ `ergast_races.csv` ตรวจ conformance ของวันและสนามใน `dim_race`; แยก standings เป็น periodic snapshot facts เพื่อไม่รวมคะแนนสะสมกับคะแนนรายสนามและไม่ทำให้เกิด double counting
- Used or edited by group: เพิ่ม Ergast staging เป็น input, เพิ่ม `ergast_verified`/source URL ใน `dim_race`, สร้าง `fact_driver_standing_snapshot` และ `fact_constructor_standing_snapshot`, และเพิ่ม source-level validation
- Verification: ใช้ red-green tests, ตรวจ race match 46/46, driver snapshots 981 แถว, constructor snapshots 460 แถว, ตรวจ grain/PK/FK/range และรัน warehouse validation 77/77 checks
