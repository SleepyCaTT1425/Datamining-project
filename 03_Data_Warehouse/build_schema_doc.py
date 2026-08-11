"""
build_schema_doc.py  --  ขั้นตอนที่ 3: ออกแบบ Data Warehouse (Dimensional Modeling)

เก็บ "นิยามของ Star Schema" ไว้เป็นข้อมูล (SCHEMA ด้านล่าง) แล้ว generate ออกเป็น
  03_Data_Warehouse/star_schema.html   <- เอกสารพร้อมแผนภาพความสัมพันธ์ เปิดด้วยเบราว์เซอร์
  03_Data_Warehouse/create_tables.sql  <- DDL สำหรับสร้างตารางจริง (DuckDB / SQLite)

ออกแบบตาม Kimball: 4 Fact + 8 Dimension (โจทย์ขอ 1 Fact + 5 Dimension เป็นอย่างน้อย)
จำนวนแถวโดยประมาณอ่านจากไฟล์จริงใน 01_Raw_Data ตอน build ไม่ได้พิมพ์ทิ้งไว้

การใช้งาน:  python 03_Data_Warehouse/build_schema_doc.py
"""

import html
import sys
from math import atan2, cos, sin
from pathlib import Path

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "01_Raw_Data"
STAGE = ROOT / "02_ETL" / "staging"
OUT = ROOT / "03_Data_Warehouse"

SCOPE_FROM, SCOPE_TO = 2000, 2024   # ขอบเขตของ DW (เหตุผลอยู่ในเอกสาร)

# ============================================================ นิยาม SCHEMA
# key: PK=Primary Key, SK=Surrogate Key, FK=Foreign Key, DD=Degenerate Dimension, M=Measure, A=Attribute
SCHEMA = [
    # ---------------------------------------------------------------- FACTS
    {
        "name": "fact_race_result", "type": "fact",
        "title": "ผลการแข่งขันรายนักขับ",
        "grain": "1 แถว = ผลการลงแข่งของนักขับ 1 คน ด้วยรถ 1 คัน ใน 1 การแข่งขัน",
        "grain_note": "ประกาศ grain ระดับ 'คันรถ' ไม่ใช่ 'นักขับ' เพื่อรองรับกรณีนักขับเปลี่ยนรถกลางการแข่ง (DQ-06)",
        "event": "บันทึกเหตุการณ์ 'รถคันหนึ่งจบการแข่งขันหนึ่งรายการ' ไม่ว่าจะจบครบระยะหรือออกจากการแข่งกลางคัน",
        "source": "results.csv + status.csv + races.csv + OpenF1 weather enrichment",
        "columns": [
            ("race_result_key", "BIGINT", "PK", "", "Surrogate key เรียงลำดับ"),
            ("result_id", "INTEGER", "DD", "", "รหัสเดิมจาก results.csv ใช้สืบกลับต้นทาง"),
            ("date_key", "INTEGER", "FK", "dim_date", "วันที่แข่ง"),
            ("race_key", "INTEGER", "FK", "dim_race", "รายการแข่ง"),
            ("driver_key", "INTEGER", "FK", "dim_driver", "นักขับ"),
            ("constructor_key", "INTEGER", "FK", "dim_constructor", "ทีม"),
            ("circuit_key", "INTEGER", "FK", "dim_circuit", "สนาม"),
            ("status_key", "INTEGER", "FK", "dim_status", "สถานะการจบการแข่ง"),
            ("weather_key", "INTEGER", "FK", "dim_weather", "สภาพอากาศของการแข่งนั้น"),
            ("driver_number", "INTEGER", "DD", "", "เบอร์รถในรายการนั้น (ไม่ใช้ join — DQ-07)"),
            ("grid_position", "SMALLINT", "M", "", "อันดับออกตัว (0 = ออกจากพิท แปลงเป็น NULL — DQ-21)"),
            ("finish_position", "SMALLINT", "M", "", "อันดับที่จบ NULL ถ้าไม่จบการแข่ง"),
            ("positions_gained", "SMALLINT", "M", "", "grid_position − finish_position"),
            ("points", "DECIMAL(5,2)", "M", "", "คะแนนที่ได้จากรายการนั้น"),
            ("laps_completed", "SMALLINT", "M", "", "จำนวนรอบที่วิ่งได้"),
            ("race_time_ms", "BIGINT", "M", "", "เวลารวมทั้งการแข่ง (ms) — ใช้ milliseconds ไม่ใช่ time (DQ-17)"),
            ("gap_to_winner_ms", "BIGINT", "M", "", "ส่วนต่างจากผู้ชนะ คำนวณใหม่ตอน ETL"),
            ("fastest_lap_ms", "INTEGER", "M", "", "รอบที่เร็วที่สุด (ms) — มีข้อมูลตั้งแต่ปี 2004 (DQ-02)"),
            ("fastest_lap_speed_kph", "DECIMAL(6,3)", "M", "", "ความเร็วเฉลี่ยของรอบที่เร็วที่สุด"),
            ("is_classified", "BOOLEAN", "M", "", "จบการแข่งอย่างเป็นทางการหรือไม่"),
            ("is_win", "BOOLEAN", "M", "", "finish_position = 1"),
            ("is_podium", "BOOLEAN", "M", "", "finish_position ≤ 3"),
            ("is_points_finish", "BOOLEAN", "M", "", "points > 0"),
            ("is_dnf", "BOOLEAN", "M", "", "ออกจากการแข่งก่อนจบ"),
            ("started_from_pitlane", "BOOLEAN", "M", "", "flag แทนค่า grid = 0 (DQ-21)"),
        ],
    },
    {
        "name": "fact_pit_stop", "type": "fact",
        "title": "การเข้าพิทรายครั้ง",
        "grain": "1 แถว = การเข้าพิท 1 ครั้ง ของนักขับ 1 คน ใน 1 การแข่งขัน",
        "grain_note": "เป็น Fact คนละ grain กับ fact_race_result (ละเอียดกว่า) จึงต้องแยกตาราง ห้ามยัดรวมกัน",
        "event": "บันทึกเหตุการณ์ 'รถเข้าช่องพิทเพื่อเปลี่ยนยาง' แต่ละครั้ง",
        "source": "pit_stops.csv (canonical grain/duration) + openf1_pit_stops.csv (duration verification) + openf1_stints.csv (tyre enrichment)",
        "columns": [
            ("pit_stop_key", "BIGINT", "PK", "", "Surrogate key"),
            ("date_key", "INTEGER", "FK", "dim_date", "วันที่แข่ง"),
            ("race_key", "INTEGER", "FK", "dim_race", "รายการแข่ง"),
            ("driver_key", "INTEGER", "FK", "dim_driver", "นักขับ"),
            ("constructor_key", "INTEGER", "FK", "dim_constructor", "ทีม (ตัวชี้วัดประสิทธิภาพช่าง)"),
            ("circuit_key", "INTEGER", "FK", "dim_circuit", "สนาม"),
            ("tyre_key", "INTEGER", "FK", "dim_tyre", "ยางที่ใส่ออกไป (จาก OpenF1)"),
            ("weather_key", "INTEGER", "FK", "dim_weather", "สภาพอากาศ"),
            ("stop_number", "SMALLINT", "DD", "", "เข้าพิทครั้งที่เท่าไรของนักขับคนนั้น"),
            ("lap_number", "SMALLINT", "DD", "", "เข้าพิทที่รอบที่เท่าไร"),
            ("pit_duration_ms", "INTEGER", "M", "", "เวลาในพิท (ms) — ใช้ milliseconds ไม่ใช่ duration (DQ-16)"),
            ("pit_duration_sec", "DECIMAL(8,3)", "M", "", "pit_duration_ms / 1000 เพื่อให้อ่านง่ายบน Dashboard"),
            ("openf1_pit_duration_sec", "DECIMAL(8,3)", "M", "", "เวลารวมใน pit lane จาก OpenF1 หลัง coalesce pit_duration → lane_duration; ไม่ใช้ stop_duration ซึ่งเป็นเวลาหยุดนิ่ง"),
            ("pit_duration_delta_ms", "INTEGER", "M", "", "OpenF1 duration − canonical CSV duration ใช้ตรวจสอบข้ามแหล่ง"),
            ("is_openf1_verified", "BOOLEAN", "M", "", "จับคู่ OpenF1 ได้และระยะเวลาต่างจาก canonical CSV ไม่เกิน 100 ms"),
            ("is_valid_pitstop", "BOOLEAN", "M", "", "อยู่ในช่วง 15-60 วินาที (กรอง outlier — DQ-20)"),
            ("tyre_age_at_start_laps", "SMALLINT", "M", "", "อายุยางตอนใส่ (รอบ) — จาก OpenF1"),
            ("stint_length_laps", "SMALLINT", "M", "", "จำนวนรอบที่วิ่งด้วยยางชุดนั้น"),
            ("race_progress_pct", "DECIMAL(5,2)", "M", "", "lap_number ÷ จำนวนรอบทั้งหมด × 100"),
        ],
    },
    {
        "name": "fact_driver_standing_snapshot", "type": "fact",
        "title": "อันดับสะสมนักขับหลังจบแต่ละสนาม",
        "grain": "1 แถว = อันดับสะสมของนักขับ 1 คน หลังจบการแข่งขัน 1 รอบ",
        "grain_note": "Periodic snapshot แยกจากผลการแข่งขัน เพื่อไม่ให้นำคะแนนสะสมไป SUM ซ้ำกับคะแนนรายสนาม",
        "event": "บันทึกสถานะคะแนนและอันดับแชมป์โลกของนักขับหลังจบแต่ละสนาม",
        "source": "ergast_driver_standings_by_round.csv (Ergast/Jolpica API)",
        "columns": [
            ("driver_standing_snapshot_key", "BIGINT", "PK", "", "Surrogate key"),
            ("date_key", "INTEGER", "FK", "dim_date", "วันที่จบการแข่งขันรอบนั้น"),
            ("race_key", "INTEGER", "FK", "dim_race", "การแข่งขันรอบที่ snapshot ถูกบันทึก"),
            ("driver_key", "INTEGER", "FK", "dim_driver", "นักขับ"),
            ("championship_position", "SMALLINT", "M", "", "อันดับแชมป์โลกสะสมหลังจบรอบ"),
            ("championship_points", "DECIMAL(8,2)", "M", "", "คะแนนแชมป์โลกสะสมหลังจบรอบ (non-additive ข้ามเวลา)"),
            ("championship_wins", "SMALLINT", "M", "", "จำนวนชัยชนะสะสมหลังจบรอบ"),
        ],
    },
    {
        "name": "fact_constructor_standing_snapshot", "type": "fact",
        "title": "อันดับสะสมทีมหลังจบแต่ละสนาม",
        "grain": "1 แถว = อันดับสะสมของทีม 1 ทีม หลังจบการแข่งขัน 1 รอบ",
        "grain_note": "Periodic snapshot แยกจากผลการแข่งขัน เพราะคะแนนสะสมเป็น non-additive ข้ามเวลา",
        "event": "บันทึกสถานะคะแนนและอันดับแชมป์โลกประเภททีมหลังจบแต่ละสนาม",
        "source": "ergast_constructor_standings_by_round.csv (Ergast/Jolpica API)",
        "columns": [
            ("constructor_standing_snapshot_key", "BIGINT", "PK", "", "Surrogate key"),
            ("date_key", "INTEGER", "FK", "dim_date", "วันที่จบการแข่งขันรอบนั้น"),
            ("race_key", "INTEGER", "FK", "dim_race", "การแข่งขันรอบที่ snapshot ถูกบันทึก"),
            ("constructor_key", "INTEGER", "FK", "dim_constructor", "ทีมแข่ง"),
            ("championship_position", "SMALLINT", "M", "", "อันดับแชมป์โลกประเภททีมหลังจบรอบ"),
            ("championship_points", "DECIMAL(8,2)", "M", "", "คะแนนทีมสะสมหลังจบรอบ (non-additive ข้ามเวลา)"),
            ("championship_wins", "SMALLINT", "M", "", "จำนวนชัยชนะสะสมหลังจบรอบ"),
        ],
    },
    # ---------------------------------------------------------------- DIMENSIONS
    {
        "name": "dim_date", "type": "dim", "title": "มิติวันที่ (บังคับตามโจทย์)",
        "grain": "1 แถว = 1 วัน", "scd": "Static",
        "source": "generate ขึ้นเองจากช่วงวันที่ของ races.csv",
        "columns": [
            ("date_key", "INTEGER", "PK", "", "รูปแบบ YYYYMMDD เช่น 20240302"),
            ("full_date", "DATE", "A", "", "วันที่จริง"),
            ("year", "SMALLINT", "A", "", "ปี ค.ศ."),
            ("quarter", "SMALLINT", "A", "", "ไตรมาส 1-4"),
            ("month", "SMALLINT", "A", "", "เดือน 1-12"),
            ("month_name", "VARCHAR(12)", "A", "", "ชื่อเดือน"),
            ("day_of_month", "SMALLINT", "A", "", "วันที่ 1-31"),
            ("day_of_week", "SMALLINT", "A", "", "1=จันทร์ ... 7=อาทิตย์"),
            ("day_name", "VARCHAR(10)", "A", "", "ชื่อวัน"),
            ("week_of_year", "SMALLINT", "A", "", "สัปดาห์ที่"),
            ("is_weekend", "BOOLEAN", "A", "", "เสาร์-อาทิตย์"),
            ("season_year", "SMALLINT", "A", "", "ฤดูกาลแข่ง (= year ในกีฬานี้)"),
            ("season_phase", "VARCHAR(12)", "A", "", "Early / Mid / Late season ใช้ดูฟอร์มช่วงท้ายฤดูกาล"),
        ],
    },
    {
        "name": "dim_driver", "type": "dim", "title": "มิตินักขับ",
        "grain": "1 แถว = นักขับ 1 คน", "scd": "Type 1 (ทับค่าเดิม)",
        "source": "drivers.csv + openf1_drivers.csv (join ด้วย code ↔ name_acronym)",
        "columns": [
            ("driver_key", "INTEGER", "PK", "", "Surrogate key"),
            ("driver_id", "INTEGER", "A", "", "Natural key จาก drivers.csv"),
            ("driver_ref", "VARCHAR(30)", "A", "", "เช่น hamilton"),
            ("driver_code", "CHAR(3)", "A", "", "เช่น HAM — ใช้เป็นสะพาน join ไป OpenF1 (DQ-07)"),
            ("full_name", "VARCHAR(60)", "A", "", "ชื่อ-นามสกุล normalize เป็น NFC แล้ว (DQ-12)"),
            ("nationality", "VARCHAR(30)", "A", "", "สัญชาติ"),
            ("date_of_birth", "DATE", "A", "", "วันเกิด"),
            ("permanent_number", "SMALLINT", "A", "", "เบอร์ประจำตัว (ว่าง 93% ในยุคเก่า — DQ-04)"),
            ("headshot_url", "VARCHAR(200)", "A", "", "รูปจาก OpenF1 ใช้ตกแต่ง Dashboard"),
            ("has_openf1_data", "BOOLEAN", "A", "", "มีข้อมูลจาก API หรือไม่ (2023+)"),
        ],
    },
    {
        "name": "dim_constructor", "type": "dim", "title": "มิติทีมแข่ง",
        "grain": "1 แถว = 1 ทีมใน 1 ยุค", "scd": "Type 2 (เก็บประวัติการเปลี่ยนชื่อ)",
        "source": "constructors.csv (+ ตาราง mapping สายทีมที่สร้างเอง)",
        "columns": [
            ("constructor_key", "INTEGER", "PK", "", "Surrogate key"),
            ("constructor_id", "INTEGER", "A", "", "Natural key จาก constructors.csv"),
            ("constructor_name", "VARCHAR(60)", "A", "", "ชื่อทีม decode HTML entity แล้ว (DQ-11)"),
            ("team_lineage_key", "INTEGER", "A", "", "รหัสสายทีม รวม Toro Rosso/AlphaTauri/RB เป็นทีมเดียว (DQ-09)"),
            ("team_lineage_name", "VARCHAR(60)", "A", "", "ชื่อที่ใช้แสดงบนกราฟเปรียบเทียบข้ามยุค"),
            ("era_seq", "SMALLINT", "A", "", "ลำดับยุคของ constructor_id เดียวกัน (DQ-10)"),
            ("era_start_year", "SMALLINT", "A", "", "ปีแรกของยุคนั้น"),
            ("era_end_year", "SMALLINT", "A", "", "ปีสุดท้ายของยุคนั้น"),
            ("nationality", "VARCHAR(30)", "A", "", "สัญชาติทีม"),
            ("is_current", "BOOLEAN", "A", "", "แถวปัจจุบันของ SCD2"),
        ],
    },
    {
        "name": "dim_circuit", "type": "dim", "title": "มิติสนามแข่ง",
        "grain": "1 แถว = 1 สนาม", "scd": "Type 1",
        "source": "circuits.csv + location จาก OpenF1 session ที่เชื่อมผ่านรายการแข่ง",
        "columns": [
            ("circuit_key", "INTEGER", "PK", "", "Surrogate key"),
            ("circuit_id", "INTEGER", "A", "", "Natural key"),
            ("circuit_ref", "VARCHAR(30)", "A", "", "เช่น albert_park — ตรงกับ Ergast API (DQ-08)"),
            ("circuit_name", "VARCHAR(80)", "A", "", "ชื่อสนามเต็ม"),
            ("city", "VARCHAR(40)", "A", "", "เมือง normalize NFC"),
            ("country", "VARCHAR(40)", "A", "", "ประเทศ"),
            ("continent", "VARCHAR(20)", "A", "", "ทวีป ใช้ filter ระดับภูมิภาค"),
            ("latitude", "DECIMAL(9,6)", "A", "", "ละติจูด — ใช้ทำแผนที่บน Dashboard"),
            ("longitude", "DECIMAL(9,6)", "A", "", "ลองจิจูด"),
            ("altitude_m", "SMALLINT", "A", "", "ความสูงเหนือระดับน้ำทะเล"),
            ("openf1_location", "VARCHAR(40)", "A", "", "ชื่อที่ OpenF1 ใช้ (Montréal, Yas Island — DQ-08)"),
        ],
    },
    {
        "name": "dim_race", "type": "dim", "title": "มิติรายการแข่ง",
        "grain": "1 แถว = 1 การแข่งขัน (Grand Prix)", "scd": "Type 1",
        "source": "races.csv + ergast_races.csv + openf1_sessions.csv",
        "columns": [
            ("race_key", "INTEGER", "PK", "", "Surrogate key"),
            ("race_id", "INTEGER", "A", "", "Natural key จาก races.csv"),
            ("season_year", "SMALLINT", "A", "", "ฤดูกาล"),
            ("round_no", "SMALLINT", "A", "", "สนามที่เท่าไรของฤดูกาล"),
            ("race_name", "VARCHAR(60)", "A", "", "ชื่อรายการ"),
            ("race_datetime_utc", "TIMESTAMP", "A", "", "รวม date+time เป็น UTC เดียว (DQ-15)"),
            ("is_sprint_weekend", "BOOLEAN", "A", "", "สุดสัปดาห์ที่มี Sprint หรือไม่"),
            ("total_laps", "SMALLINT", "A", "", "จำนวนรอบทั้งหมดของรายการ"),
            ("openf1_meeting_key", "INTEGER", "A", "", "คีย์เชื่อมกลับ OpenF1 API"),
            ("openf1_session_key", "INTEGER", "A", "", "คีย์ session ของรอบ Race"),
            ("ergast_verified", "BOOLEAN", "A", "", "วันที่และสนามตรงกับ Ergast/Jolpica API"),
            ("ergast_race_url", "VARCHAR(300)", "A", "", "URL รายการแข่งขันจาก Ergast/Jolpica API"),
        ],
    },
    {
        "name": "dim_status", "type": "dim", "title": "มิติสถานะการจบการแข่ง",
        "grain": "1 แถว = 1 สถานะ", "scd": "Type 1",
        "source": "status.csv + กฎการจัดกลุ่มที่กำหนดเอง",
        "columns": [
            ("status_key", "INTEGER", "PK", "", "Surrogate key"),
            ("status_id", "INTEGER", "A", "", "Natural key"),
            ("status_text", "VARCHAR(40)", "A", "", "ข้อความเดิม 139 ค่า"),
            ("status_group", "VARCHAR(24)", "A", "", "จัดกลุ่มเหลือ 6: Finished / Lapped / Mechanical / Accident / Disqualified / Other (DQ-13)"),
            ("is_finished", "BOOLEAN", "A", "", "จบการแข่งครบระยะ"),
            ("is_mechanical_failure", "BOOLEAN", "A", "", "เสียเพราะเครื่องยนต์/ระบบส่งกำลัง"),
        ],
    },
    {
        "name": "dim_tyre", "type": "dim", "title": "มิติยาง (จาก API)",
        "grain": "1 แถว = 1 ชนิดยาง", "scd": "Type 1",
        "source": "openf1_stints.csv — ข้อมูลที่ CSV เดิมไม่มีเลย",
        "columns": [
            ("tyre_key", "INTEGER", "PK", "", "Surrogate key (-1 = Unknown member — DQ-14)"),
            ("compound", "VARCHAR(16)", "A", "", "SOFT / MEDIUM / HARD / INTERMEDIATE / WET"),
            ("compound_group", "VARCHAR(10)", "A", "", "Slick หรือ Wet"),
            ("is_slick", "BOOLEAN", "A", "", "ยางแห้งหรือไม่"),
            ("relative_softness", "SMALLINT", "A", "", "1 = แข็งสุด ... 3 = อ่อนสุด ใช้เรียงลำดับบนกราฟ"),
        ],
    },
    {
        "name": "dim_weather", "type": "dim", "title": "มิติสภาพอากาศ (Junk Dimension จาก API)",
        "grain": "1 แถว = 1 ชุดเงื่อนไขสภาพอากาศที่เป็นไปได้", "scd": "Type 1",
        "source": "openf1_weather.csv (time series ทุก ~1 นาที) สรุปเป็นระดับการแข่งขัน",
        "columns": [
            ("weather_key", "INTEGER", "PK", "", "Surrogate key (-1 = ไม่มีข้อมูล สำหรับปีก่อน 2023)"),
            ("track_condition", "VARCHAR(10)", "A", "", "Dry / Damp / Wet — จากสัดส่วนเวลาที่ rainfall > 0"),
            ("air_temp_band", "VARCHAR(12)", "A", "", "Cool <20°C / Mild 20-30°C / Hot >30°C"),
            ("track_temp_band", "VARCHAR(12)", "A", "", "แบ่งช่วงเดียวกับ air_temp_band"),
            ("is_rain_affected", "BOOLEAN", "A", "", "มีฝนระหว่างการแข่งหรือไม่"),
            ("is_night_race", "BOOLEAN", "A", "", "แข่งกลางคืน (อธิบายเคส Las Vegas ในรายงาน DQ §7.1)"),
        ],
    },
]

# dimension ที่แต่ละ fact ใช้ (ลำดับ = ตำแหน่งรอบวงในแผนภาพ)
STAR = {
    "fact_race_result": ["dim_date", "dim_race", "dim_circuit", "dim_weather",
                         "dim_status", "dim_constructor", "dim_driver"],
    "fact_pit_stop": ["dim_date", "dim_race", "dim_circuit", "dim_weather",
                      "dim_tyre", "dim_constructor", "dim_driver"],
    "fact_driver_standing_snapshot": ["dim_date", "dim_race", "dim_driver"],
    "fact_constructor_standing_snapshot": ["dim_date", "dim_race", "dim_constructor"],
}

MEASURES = [
    ("Total Points", "SUM(points)", "fact_race_result", "คะแนนรวมของนักขับ/ทีม", "ตัวชี้วัดผลงานหลักของกีฬานี้ ใช้จัดอันดับและวัดความสำเร็จของฤดูกาล"),
    ("Avg Points per Race", "SUM(points) / COUNT(DISTINCT race_key)", "fact_race_result", "คะแนนเฉลี่ยต่อสนาม", "เทียบทีมข้ามฤดูกาลที่มีจำนวนสนามไม่เท่ากันได้อย่างเป็นธรรม"),
    ("DNF Rate %", "SUM(is_dnf) × 100 / COUNT(*)", "fact_race_result", "สัดส่วนการออกจากการแข่งก่อนจบ", "วัดความน่าเชื่อถือของรถ ซึ่งเป็นต้นทุนแฝงที่ทำให้เสียคะแนน"),
    ("Podium Rate %", "SUM(is_podium) × 100 / COUNT(*)", "fact_race_result", "สัดส่วนการขึ้นโพเดียม", "วัดความสม่ำเสมอระดับหัวตาราง ไม่ใช่แค่ชนะหรือไม่ชนะ"),
    ("Avg Positions Gained", "AVG(positions_gained)", "fact_race_result", "อันดับที่ไต่ขึ้นได้เฉลี่ย", "แยกฝีมือวันแข่งออกจากความเร็วในรอบคัดเลือก"),
    ("Avg Pit Stop Duration", "AVG(pit_duration_sec) WHERE is_valid_pitstop", "fact_pit_stop", "เวลาเข้าพิทเฉลี่ย (วินาที)", "ตัวชี้วัดประสิทธิภาพทีมช่าง เป็นจุดที่ปรับปรุงแล้วเห็นผลเร็วที่สุด"),
    ("Pit Stops per Race", "COUNT(*) / COUNT(DISTINCT race_key)", "fact_pit_stop", "จำนวนครั้งเข้าพิทเฉลี่ยต่อสนาม", "สะท้อนกลยุทธ์ยาง เข้าพิทมากกว่า = เสียเวลามากกว่าแต่ยางสดกว่า"),
    ("Avg Stint Length", "AVG(stint_length_laps)", "fact_pit_stop", "จำนวนรอบเฉลี่ยต่อยาง 1 ชุด", "วัดการบริหารยาง ยิ่งยืดได้นานยิ่งลดจำนวนครั้งเข้าพิท"),
]

BUSINESS_QUESTIONS = [
    ("BQ1", "ทีมไหนทำคะแนนได้ดีที่สุดในแต่ละฤดูกาล และแนวโน้มเป็นอย่างไร",
     "fact_race_result × dim_constructor × dim_date", "Total Points, Avg Points per Race"),
    ("BQ2", "ทีมช่างของทีมไหนเข้าพิทได้เร็วที่สุด และดีขึ้นหรือแย่ลงเมื่อเทียบกับฤดูกาลก่อน",
     "fact_pit_stop × dim_constructor × dim_date", "Avg Pit Stop Duration"),
    ("BQ3", "สนามไหนมีอัตราการออกจากการแข่งสูงที่สุด และสาเหตุหลักคืออะไร",
     "fact_race_result × dim_circuit × dim_status", "DNF Rate %"),
    ("BQ4", "สภาพอากาศและอุณหภูมิพื้นแทร็กส่งผลต่อกลยุทธ์ยางและจำนวนครั้งเข้าพิทอย่างไร",
     "fact_pit_stop × dim_weather × dim_tyre", "Pit Stops per Race, Avg Stint Length"),
    ("BQ5", "นักขับคนไหนไต่อันดับจากกริดได้เก่งที่สุด (ทำผลงานเกินคุณภาพรถ)",
     "fact_race_result × dim_driver", "Avg Positions Gained"),
    ("BQ6", "กลยุทธ์เข้าพิท 1 ครั้ง กับ 2 ครั้ง แบบไหนให้อันดับปลายทางดีกว่าในแต่ละสนาม",
     "fact_pit_stop + fact_race_result × dim_circuit", "Pit Stops per Race, Avg Positions Gained"),
]

KEY_COLORS = {"PK": "#c026d3", "FK": "#2563eb", "DD": "#0891b2", "M": "#dc2626", "A": "#64748b"}
KEY_LABEL = {"PK": "PK", "FK": "FK", "DD": "DD", "M": "Measure", "A": "Attr"}


# ============================================================ นับจำนวนแถวจริง
def estimate_rows():
    """อ่านไฟล์ต้นทางจริงเพื่อประมาณขนาดของแต่ละตาราง จะได้ไม่ต้องเดาตัวเลขในเอกสาร"""
    rd = lambda n: pd.read_csv(RAW / n, na_values=[r"\N"], low_memory=False)
    races, res, pits = rd("races.csv"), rd("results.csv"), rd("pit_stops.csv")
    in_scope = races[(races["year"] >= SCOPE_FROM) & (races["year"] <= SCOPE_TO)]
    rid = set(in_scope["raceId"])
    est = {
        "fact_race_result": int(res["raceId"].isin(rid).sum()),
        "fact_pit_stop": int(pits["raceId"].isin(rid).sum()),
        "dim_race": len(in_scope),
        "dim_date": (pd.Timestamp(f"{SCOPE_TO}-12-31") - pd.Timestamp(f"{SCOPE_FROM}-01-01")).days + 1,
        "dim_driver": int(res.loc[res["raceId"].isin(rid), "driverId"].nunique()),
        "dim_constructor": int(res.loc[res["raceId"].isin(rid), "constructorId"].nunique()),
        "dim_circuit": int(in_scope["circuitId"].nunique()),
        "dim_status": len(rd("status.csv")),
        "dim_tyre": 6,
        "dim_weather": 3 * 3 * 3,
    }
    if (STAGE / "openf1_stints.csv").exists():
        est["dim_tyre"] = int(pd.read_csv(STAGE / "openf1_stints.csv")["compound"].nunique()) + 1
    if (STAGE / "ergast_driver_standings_by_round.csv").exists():
        est["fact_driver_standing_snapshot"] = len(pd.read_csv(STAGE / "ergast_driver_standings_by_round.csv"))
    if (STAGE / "ergast_constructor_standings_by_round.csv").exists():
        est["fact_constructor_standing_snapshot"] = len(pd.read_csv(STAGE / "ergast_constructor_standings_by_round.csv"))
    return est


# ============================================================ วาดแผนภาพ STAR
def star_svg(fact_name, dim_names, est):
    """วาด star schema 1 ดวง: fact อยู่กลาง dimension เรียงรอบวง"""
    W, H = 960, 660
    fw, fh = 250, 132
    fx, fy = (W - fw) / 2, (H - fh) / 2
    fcx, fcy = fx + fw / 2, fy + fh / 2
    dw, dh = 178, 62
    slots = [(28, 74), (391, 12), (754, 74), (768, 299), (754, 524), (391, 586), (28, 524)]

    tbl = {t["name"]: t for t in SCHEMA}
    fact = tbl[fact_name]
    fk_of = {c[3]: c[0] for c in fact["columns"] if c[2] == "FK"}

    s = [f'<svg viewBox="0 0 {W} {H}" class="star" role="img" '
         f'aria-label="แผนภาพ star schema ของ {fact_name}">']

    # เส้นความสัมพันธ์ (วาดก่อน ให้กล่องทับปลายเส้น)
    for (dx, dy), dn in zip(slots, dim_names):
        cx, cy = dx + dw / 2, dy + dh / 2
        s.append(f'<line x1="{cx:.0f}" y1="{cy:.0f}" x2="{fcx:.0f}" y2="{fcy:.0f}" class="rel"/>')
        # จุดหมายเลข 1 ฝั่ง dimension และ N ฝั่ง fact (ความสัมพันธ์ 1:N)
        a = atan2(fcy - cy, fcx - cx)
        s.append(f'<text x="{cx + cos(a) * 96:.0f}" y="{cy + sin(a) * 96:.0f}" class="card1">1</text>')
        s.append(f'<text x="{fcx - cos(a) * 118:.0f}" y="{fcy - sin(a) * 118:.0f}" class="cardN">N</text>')
        mx, my = cx + (fcx - cx) * 0.52, cy + (fcy - cy) * 0.52
        s.append(f'<text x="{mx:.0f}" y="{my:.0f}" class="fklabel">{fk_of.get(dn, "")}</text>')

    # กล่อง dimension
    for (dx, dy), dn in zip(slots, dim_names):
        d = tbl[dn]
        npk = sum(1 for c in d["columns"] if c[2] == "PK")
        nattr = len(d["columns"]) - npk
        s.append(f'<g class="node dim" data-goto="{dn}">')
        s.append(f'<rect x="{dx}" y="{dy}" width="{dw}" height="{dh}" rx="9"/>')
        s.append(f'<text x="{dx + dw / 2:.0f}" y="{dy + 25:.0f}" class="nname">{dn}</text>')
        s.append(f'<text x="{dx + dw / 2:.0f}" y="{dy + 45:.0f}" class="nmeta">'
                 f'{nattr} attr · ~{est.get(dn, 0):,} แถว</text>')
        s.append("</g>")

    # กล่อง fact
    nm = sum(1 for c in fact["columns"] if c[2] == "M")
    nfk = sum(1 for c in fact["columns"] if c[2] == "FK")
    s.append(f'<g class="node fact" data-goto="{fact_name}">')
    s.append(f'<rect x="{fx:.0f}" y="{fy:.0f}" width="{fw}" height="{fh}" rx="11"/>')
    s.append(f'<text x="{fcx:.0f}" y="{fy + 34:.0f}" class="nname fname">{fact_name}</text>')
    s.append(f'<text x="{fcx:.0f}" y="{fy + 60:.0f}" class="nmeta">{nfk} FK · {nm} measures</text>')
    s.append(f'<text x="{fcx:.0f}" y="{fy + 88:.0f}" class="nrows">~{est.get(fact_name, 0):,} แถว</text>')
    s.append(f'<text x="{fcx:.0f}" y="{fy + 110:.0f}" class="nmeta">{fact["title"]}</text>')
    s.append("</g></svg>")
    return "\n".join(s)


# ============================================================ ส่วนประกอบ HTML
def esc(x):
    return html.escape(str(x))


def table_card(t, est):
    badge = "FACT" if t["type"] == "fact" else "DIMENSION"
    rows = []
    for name, dtype, key, ref, note in t["columns"]:
        refhtml = f' → <a href="#{ref}">{ref}</a>' if ref else ""
        rows.append(
            f'<tr class="k-{key}"><td class="col-name">{esc(name)}</td>'
            f'<td class="col-type">{esc(dtype)}</td>'
            f'<td><span class="badge b-{key}">{KEY_LABEL[key]}</span></td>'
            f'<td class="col-note">{esc(note)}{refhtml}</td></tr>')
    meta = [f'<div><dt>Grain</dt><dd class="grain">{esc(t["grain"])}</dd></div>']
    if t.get("grain_note"):
        meta.append(f'<div><dt>หมายเหตุ Grain</dt><dd>{esc(t["grain_note"])}</dd></div>')
    if t.get("event"):
        meta.append(f'<div><dt>เหตุการณ์ที่บันทึก</dt><dd>{esc(t["event"])}</dd></div>')
    if t.get("scd"):
        meta.append(f'<div><dt>ประเภท SCD</dt><dd>{esc(t["scd"])}</dd></div>')
    meta.append(f'<div><dt>แหล่งข้อมูล</dt><dd>{esc(t["source"])}</dd></div>')
    meta.append(f'<div><dt>ขนาดโดยประมาณ</dt><dd>~{est.get(t["name"], 0):,} แถว</dd></div>')
    return f"""
<section class="card {t['type']}" id="{t['name']}">
  <header>
    <span class="tag t-{t['type']}">{badge}</span>
    <h3>{esc(t['name'])}</h3>
    <span class="subtitle">{esc(t['title'])}</span>
  </header>
  <dl class="meta">{''.join(meta)}</dl>
  <table class="cols">
    <thead><tr><th>คอลัมน์</th><th>ชนิดข้อมูล</th><th>บทบาท</th><th>คำอธิบาย</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</section>"""


def bus_matrix():
    dims = [t["name"] for t in SCHEMA if t["type"] == "dim"]
    head = "".join(f"<th>{d}</th>" for d in dims)
    body = ""
    for f, used in STAR.items():
        cells = "".join(f'<td class="{"yes" if d in used else "no"}">{"●" if d in used else "—"}</td>' for d in dims)
        body += f"<tr><th>{f}</th>{cells}</tr>"
    return f'<table class="bus"><thead><tr><th>Fact \\ Dimension</th>{head}</tr></thead><tbody>{body}</tbody></table>'


def build_ddl():
    out = ["-- Star Schema DDL (DuckDB / SQLite compatible)",
           "-- generate จาก 03_Data_Warehouse/build_schema_doc.py -- ห้ามแก้ไฟล์นี้โดยตรง", ""]
    for t in [x for x in SCHEMA if x["type"] == "dim"] + [x for x in SCHEMA if x["type"] == "fact"]:
        out.append(f"-- {t['name']}: {t['grain']}")
        out.append(f"CREATE TABLE IF NOT EXISTS {t['name']} (")
        lines, fks = [], []
        for name, dtype, key, ref, _ in t["columns"]:
            c = f"    {name:<26} {dtype}"
            if key == "PK":
                c += " PRIMARY KEY"
            elif key == "FK":
                c += " NOT NULL"
                fks.append(f"    FOREIGN KEY ({name}) REFERENCES {ref}({ref.replace('dim_', '')}_key)")
            lines.append(c)
        out.append(",\n".join(lines + fks))
        out.append(");\n")
    return "\n".join(out)


CSS = """
:root{
  --bg:#f6f7fb; --panel:#fff; --ink:#111827; --muted:#6b7280; --line:#e5e7eb;
  --fact:#dc2626; --factbg:#fef2f2; --dim:#2563eb; --dimbg:#eff6ff; --accent:#0f172a;
}
@media (prefers-color-scheme:dark){
  :root{--bg:#0b1020;--panel:#131a2c;--ink:#e5e7eb;--muted:#9ca3af;--line:#26304a;
        --factbg:#2a1416;--dimbg:#101d38;--accent:#e5e7eb;}
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
     font-family:"Segoe UI","Leelawadee UI","Noto Sans Thai",Tahoma,sans-serif;line-height:1.65}
.wrap{max-width:1180px;margin:0 auto;padding:32px 20px 80px}
h1{font-size:1.9rem;margin:0 0 6px}
h2{font-size:1.35rem;margin:44px 0 14px;padding-bottom:8px;border-bottom:2px solid var(--line)}
h3{margin:0;font-size:1.1rem;font-family:ui-monospace,Consolas,monospace}
.lead{color:var(--muted);margin:0 0 18px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0 8px}
.chip{background:var(--panel);border:1px solid var(--line);border-radius:999px;padding:5px 13px;font-size:.85rem}
.chip b{color:var(--fact)}
nav.toc{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 6px}
nav.toc a{font-size:.85rem;text-decoration:none;color:var(--dim);background:var(--dimbg);
          border:1px solid var(--line);border-radius:7px;padding:5px 11px}
nav.toc a:hover{filter:brightness(.95)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin:14px 0}
.star{width:100%;height:auto;display:block}
.star .rel{stroke:var(--dim);stroke-width:1.6;opacity:.45}
.star .node rect{fill:var(--dimbg);stroke:var(--dim);stroke-width:1.6}
.star .node.fact rect{fill:var(--factbg);stroke:var(--fact);stroke-width:2.4}
.star .node{cursor:pointer}
.star .node:hover rect{filter:brightness(1.06);stroke-width:3}
.star text{text-anchor:middle;fill:var(--ink);font-family:inherit}
.star .nname{font-size:15px;font-weight:700;font-family:ui-monospace,Consolas,monospace}
.star .fname{font-size:18px;fill:var(--fact)}
.star .nmeta{font-size:12px;fill:var(--muted)}
.star .nrows{font-size:14px;font-weight:700}
.star .fklabel{font-size:11px;fill:var(--muted);font-family:ui-monospace,Consolas,monospace;
               paint-order:stroke;stroke:var(--panel);stroke-width:5px;stroke-linejoin:round}
.star .card1,.star .cardN{font-size:12px;font-weight:700;fill:var(--dim);
               paint-order:stroke;stroke:var(--bg);stroke-width:4px}
.grid{display:grid;gap:16px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px 20px;scroll-margin-top:14px}
.card.fact{border-left:5px solid var(--fact)}
.card.dim{border-left:5px solid var(--dim)}
.card>header{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.subtitle{color:var(--muted);font-size:.92rem}
.tag{font-size:.7rem;font-weight:800;letter-spacing:.06em;padding:3px 9px;border-radius:6px;color:#fff}
.t-fact{background:var(--fact)} .t-dim{background:var(--dim)}
dl.meta{display:grid;grid-template-columns:1fr 1fr;gap:6px 22px;margin:0 0 14px;font-size:.9rem}
dl.meta dt{color:var(--muted);font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}
dl.meta dd{margin:0 0 4px}
dd.grain{font-weight:700;color:var(--fact)}
table{width:100%;border-collapse:collapse;font-size:.88rem}
th,td{text-align:left;padding:6px 9px;border-bottom:1px solid var(--line);vertical-align:top}
thead th{font-size:.75rem;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.col-name{font-family:ui-monospace,Consolas,monospace;font-weight:600;white-space:nowrap}
.col-type{font-family:ui-monospace,Consolas,monospace;color:var(--muted);font-size:.8rem;white-space:nowrap}
.col-note{color:var(--muted)}
tr.k-PK .col-name{color:#c026d3} tr.k-FK .col-name{color:#2563eb} tr.k-M .col-name{color:#dc2626}
.badge{font-size:.68rem;font-weight:800;padding:2px 7px;border-radius:5px;color:#fff;white-space:nowrap}
.b-PK{background:#c026d3}.b-FK{background:#2563eb}.b-DD{background:#0891b2}
.b-M{background:#dc2626}.b-A{background:#94a3b8}
.bus td{text-align:center;font-size:1rem}
.bus .yes{color:var(--fact);font-weight:800}
.bus .no{color:var(--line)}
.bus th{font-family:ui-monospace,Consolas,monospace;font-size:.75rem}
.flash{animation:flash 1.4s ease-out}
@keyframes flash{0%{background:#fde68a55}100%{background:transparent}}
details{margin-top:10px}
summary{cursor:pointer;font-weight:600}
pre{background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:14px;
    overflow-x:auto;font-size:.8rem;line-height:1.5}
footer{margin-top:50px;color:var(--muted);font-size:.82rem;text-align:center}
@media(max-width:760px){dl.meta{grid-template-columns:1fr}.wrap{padding:20px 12px 60px}}
"""

JS = """
document.querySelectorAll('[data-goto]').forEach(function(n){
  n.addEventListener('click', function(){
    var el = document.getElementById(n.getAttribute('data-goto'));
    if(!el) return;
    el.scrollIntoView({behavior:'smooth', block:'start'});
    el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash');
  });
});
"""


def build_html(est):
    facts = [t for t in SCHEMA if t["type"] == "fact"]
    dims = [t for t in SCHEMA if t["type"] == "dim"]
    total_m = sum(1 for t in facts for c in t["columns"] if c[2] == "M")

    stars = ""
    for f in facts:
        stars += (f'<div class="panel"><h3 style="margin-bottom:2px">{f["name"]}</h3>'
                  f'<p class="lead" style="margin:2px 0 6px">{esc(f["grain"])}</p>'
                  f'{star_svg(f["name"], STAR[f["name"]], est)}</div>')

    mrows = "".join(
        f"<tr><td><b>{esc(n)}</b></td><td class='col-type'>{esc(formula)}</td>"
        f"<td class='col-name'>{esc(src)}</td><td>{esc(mean)}</td><td class='col-note'>{esc(use)}</td></tr>"
        for n, formula, src, mean, use in MEASURES)

    bqrows = "".join(
        f"<tr><td><b>{q}</b></td><td>{esc(text)}</td><td class='col-name'>{esc(tables)}</td>"
        f"<td class='col-note'>{esc(ms)}</td></tr>"
        for q, text, tables, ms in BUSINESS_QUESTIONS)

    toc = "".join(f'<a href="#{t["name"]}">{t["name"]}</a>' for t in facts + dims)
    cards = "".join(table_card(t, est) for t in facts + dims)

    return f"""<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Star Schema — Mini Data Warehouse: Formula 1</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">

<h1>Data Warehouse Design — Formula 1 Performance Analytics</h1>
<p class="lead">Dimensional Model แบบ Star Schema · ขอบเขตข้อมูลปี {SCOPE_FROM}–{SCOPE_TO} ·
สร้างจาก <code>03_Data_Warehouse/build_schema_doc.py</code></p>

<div class="chips">
  <span class="chip"><b>{len(facts)}</b> Fact Tables</span>
  <span class="chip"><b>{len(dims)}</b> Dimension Tables</span>
  <span class="chip"><b>{total_m}</b> Measures</span>
  <span class="chip"><b>3</b> แหล่งข้อมูล (CSV + OpenF1 API + Ergast API)</span>
  <span class="chip">~<b>{sum(est.get(f['name'], 0) for f in facts):,}</b> แถวใน Fact</span>
</div>
<p class="lead" style="font-size:.9rem">คลิกกล่องใดก็ได้ในแผนภาพเพื่อกระโดดไปดูรายละเอียดคอลัมน์ของตารางนั้น</p>
<nav class="toc">{toc}</nav>

<h2>1. แผนภาพความสัมพันธ์ (Star Schema)</h2>
{stars}

<h2>2. เหตุผลของการออกแบบ</h2>
<div class="panel">
<ul>
<li><b>ทำไมต้องแยก Fact:</b> ผลการแข่งขันมี grain ระดับ "1 นักขับต่อ 1 สนาม" ส่วนการเข้าพิทมี grain ระดับ
"1 ครั้งที่เข้าพิท" ซึ่งละเอียดกว่า ถ้ายัดไว้ตารางเดียวกันคะแนนจะถูกนับซ้ำตามจำนวนครั้งที่เข้าพิท
(fan-out) ส่วน standings เป็น periodic snapshot ที่มีคะแนนสะสมแบบ non-additive จึงแยกอีก 2 Fact และใช้ Dimension ร่วมกัน</li>
<li><b>ทำไมขอบเขตเริ่มปี {SCOPE_FROM}:</b> ก่อนหน้านั้น <code>fastestLapTime</code> ว่าง 100%
(FIA เริ่มบันทึกปี 2004) และ <code>constructorId</code> ถูกใช้ซ้ำข้ามยุคจนสถิติทีมเพี้ยน
ตามที่พบในรายงานคุณภาพข้อมูล DQ-02 และ DQ-10</li>
<li><b>ทำไมมี dim_tyre และ dim_weather:</b> เป็นข้อมูลที่ CSV เดิมไม่มีเลย ได้มาจาก OpenF1 API
ซึ่งทำให้ตอบคำถามเชิงกลยุทธ์ได้ ไม่ใช่แค่รายงานผลการแข่ง</li>
<li><b>Surrogate Key ทุก Dimension:</b> ไม่ใช้ natural key เป็น PK เพราะต้องรองรับ SCD Type 2 ของ
<code>dim_constructor</code> และรองรับ Unknown member (key = -1) สำหรับข้อมูลปีที่ API ยังไม่ครอบคลุม</li>
</ul>
</div>

<h2>3. Bus Matrix — Dimension ที่ใช้ร่วมกัน</h2>
<div class="panel">{bus_matrix()}
<p class="lead" style="margin:12px 0 0;font-size:.86rem">Conformed Dimensions ทำให้เชื่อมผลการแข่งขัน การเข้าพิท และ snapshot standings ได้โดยไม่ผสม grain</p></div>

<h2>4. Measures สำหรับวัด Business Performance</h2>
<div class="panel">
<table><thead><tr><th>Measure</th><th>วิธีคำนวณ</th><th>Fact ที่ใช้</th><th>ความหมาย</th><th>ประโยชน์ต่อการวิเคราะห์</th></tr></thead>
<tbody>{mrows}</tbody></table>
</div>

<h2>5. Business Questions ที่ Schema นี้ตอบได้</h2>
<div class="panel">
<table><thead><tr><th>#</th><th>คำถาม</th><th>ตารางที่ใช้</th><th>Measure</th></tr></thead>
<tbody>{bqrows}</tbody></table>
</div>

<h2>6. รายละเอียดตาราง</h2>
<div class="grid">{cards}</div>

<h2>7. DDL สำหรับสร้างตาราง</h2>
<div class="panel">
<details open><summary>create_tables.sql (generate อัตโนมัติจากนิยามด้านบน)</summary>
<pre>{esc(build_ddl())}</pre></details>
</div>

<footer>Mini Data Warehouse &amp; Analytics Dashboard — Formula 1 ·
แผนภาพและ DDL generate จากนิยามชุดเดียวกัน แก้ที่ <code>build_schema_doc.py</code> แล้ว build ใหม่</footer>
</div>
<script>{JS}</script>
</body>
</html>"""


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    est = estimate_rows()
    (OUT / "star_schema.html").write_text(build_html(est), encoding="utf-8")
    (OUT / "create_tables.sql").write_text(build_ddl(), encoding="utf-8")
    facts = [t for t in SCHEMA if t["type"] == "fact"]
    dims = [t for t in SCHEMA if t["type"] == "dim"]
    print(f"Fact tables      : {len(facts)}  -> {', '.join(t['name'] for t in facts)}")
    print(f"Dimension tables : {len(dims)}  -> {', '.join(t['name'] for t in dims)}")
    print(f"Measures         : {sum(1 for t in facts for c in t['columns'] if c[2] == 'M')}")
    print("\nประมาณจำนวนแถว:")
    for k, v in est.items():
        print(f"  {k:<20} ~{v:,}")
    print(f"\nHTML -> {(OUT / 'star_schema.html').relative_to(ROOT)}")
    print(f"DDL  -> {(OUT / 'create_tables.sql').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
