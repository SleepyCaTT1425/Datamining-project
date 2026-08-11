# AI Usage Log

## Prompt 1 — Streamlit Dashboard Implementation

- Date: 2026-08-11
- Prompt: เริ่มเขียน `04_Dashboard/app.py` สำหรับ Interactive Dashboard จาก Data Warehouse ที่สร้างและตรวจสอบแล้ว โดยยังไม่ต้องเปิดแอปให้ผู้ใช้ใช้งานในรอบนี้
- AI suggestion: ใช้ Streamlit + Plotly เชื่อม DuckDB โดยตรง แยก data/query helpers ออกจาก UI และสร้าง Dashboard ที่มี 3 KPI, 6 กราฟ, 4 filters และ filter-aware insights
- Used or edited by group: ใช้โครง Streamlit และ metric definitions จาก Star Schema เดิม ปรับกราฟ BQ4 ให้ใช้ track-temperature/weather/tyre และปรับ BQ6 ให้เปรียบเทียบกลยุทธ์แยกตามสนาม
- Verification: รัน unit tests กับ metric/filter/query helpers, ตรวจ SQL กับ schema ปัจจุบัน, และใช้ Streamlit AppTest กับข้อมูลจริงเพื่อตรวจ 3 KPI, 6 charts, filters และ runtime exceptions
