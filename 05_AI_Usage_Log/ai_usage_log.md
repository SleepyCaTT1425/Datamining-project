# AI Usage Log

## Prompt 6 - Luna High Dashboard Standings Integration

- Date: 2026-08-12
- Prompt: Extend the Streamlit dashboard so the Ergast driver and constructor cumulative-standing facts are visible and interactive.
- AI suggestion: Load both snapshot facts with dimension joins and source labels; add a season/entity/metric progression chart; never sum cumulative snapshots across rounds; reverse the position axis so P1 is shown at the top.
- Used or edited by group: Updated `04_Dashboard/dashboard_queries.py`, `04_Dashboard/app.py`, dashboard tests, and the dashboard README. The chart supports Driver/Constructor, season, entity, and Position/Points/Wins selections.
- Verification: Dashboard unit tests passed 8/8, warehouse loader returned 10,079 race rows, 11,371 pit rows, 981 driver snapshots, and 460 constructor snapshots; one-off Streamlit AppTest completed with zero runtime exceptions.

## Prompt 1 — Streamlit Dashboard Implementation

- Date: 2026-08-11
- Prompt: เริ่มเขียน `04_Dashboard/app.py` สำหรับ Interactive Dashboard จาก Data Warehouse ที่สร้างและตรวจสอบแล้ว โดยยังไม่ต้องเปิดแอปให้ผู้ใช้ใช้งานในรอบนี้
- AI suggestion: ใช้ Streamlit + Plotly เชื่อม DuckDB โดยตรง แยก data/query helpers ออกจาก UI และสร้าง Dashboard ที่มี 3 KPI, 6 กราฟ, 4 filters และ filter-aware insights
- Used or edited by group: ใช้โครง Streamlit และ metric definitions จาก Star Schema เดิม ปรับกราฟ BQ4 ให้ใช้ track-temperature/weather/tyre และปรับ BQ6 ให้เปรียบเทียบกลยุทธ์แยกตามสนาม
- Verification: รัน unit tests กับ metric/filter/query helpers, ตรวจ SQL กับ schema ปัจจุบัน และทำ one-off Streamlit AppTest กับข้อมูลจริงเพื่อตรวจ 3 KPI, 6 charts, filters และ runtime exceptions; AppTest รอบนี้ยังไม่ได้เก็บเป็น automated test file ใน repository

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

## Prompt 4 — Integrate and Verify OpenF1 Pit Stops

- Date: 2026-08-11
- Prompt: นำ `openf1_pit_stops.csv` ที่มีอยู่ใน staging มาใช้จริงใน ETL โดยทำทีละขั้นและตรวจว่าไม่เปลี่ยน grain ของ `fact_pit_stop`
- AI suggestion: คง `pit_stops.csv` เป็น canonical fact เพื่อรักษาประวัติครบทุกปี แล้วจับคู่ OpenF1 ด้วย session + หมายเลขรถ + lap; coalesce ฟิลด์ที่เปลี่ยนชื่อและเก็บ duration, delta และ cross-source verification flag เพิ่ม
- Used or edited by group: เพิ่ม OpenF1 pit-stop staging เป็น input ของ transform, เพิ่ม 3 คอลัมน์ใน fact/schema และเพิ่ม source-level validation โดยไม่เพิ่มแถวจาก OpenF1 ที่ไม่มีคู่ canonical
- Verification: ใช้ red-green test ที่ seam staging-to-fact, ตรวจ fact คงที่ 11,371 แถวและ grain ไม่ซ้ำ, เชื่อมได้ 1,472/1,480 แถว, delta ไม่เกิน 100 ms ทุกแถวที่เชื่อมได้ และรัน warehouse validation 82/82 checks

## Prompt 5 — Luna Review of OpenF1 Pit-stop Integration

- Date: 2026-08-12
- Prompt: Review commit `fbef147` with GPT-5.6 Luna at high reasoning effort for requirement gaps, correctness, data quality, tests, and stale artifacts.
- AI suggestion: Add regression coverage for duration-field fallback and make SQL verification checks null-safe.
- Used or edited by group: Accepted both findings. Restricted pit-lane fallback to `pit_duration` and `lane_duration`; explicitly rejected `stop_duration` because it measures stationary time rather than total pit-lane time. Replaced nullable SQL comparisons with `IS DISTINCT FROM` and synchronized profiling/schema documentation.
- Verification: Rebuilt profiling, warehouse, schema HTML, and validation report; 12/12 tests, 82/82 warehouse checks, OpenF1 matches 1,472/1,480, and fact grain remains unique.
