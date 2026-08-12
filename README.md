# Formula 1 Performance Analytics

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://sleepycatt1425-datamining-project-dashboardapp.streamlit.app/)

Mini Data Warehouse และ Interactive Dashboard สำหรับวิเคราะห์ผลงาน Formula 1 ตั้งแต่ข้อมูลต้นทาง การตรวจคุณภาพ การทำ ETL การออกแบบ Star Schema จนถึง Dashboard ที่ตอบ Business Questions ได้โดยตรง

## เป้าหมายของโครงการ

ข้อมูล F1 กระจายอยู่ในหลายไฟล์และหลาย API โดยใช้รหัส ช่วงเวลา grain และความหมายของ measures ต่างกัน โครงการนี้จึงรวมข้อมูลผลการแข่งขัน อันดับสะสม pit stop ยาง และสภาพอากาศไว้ใน dimensional model เดียว เพื่อให้ผู้วิเคราะห์สามารถเปรียบเทียบผลงานทีม นักขับ ความน่าเชื่อถือ และกลยุทธ์การแข่งขันได้อย่างสอดคล้อง

Stakeholders หลักที่ระบบออกแบบมาเพื่อสนับสนุน ได้แก่ F1 performance analysts, race strategists, team management, motorsport media analysts และผู้ชมที่ต้องการวิเคราะห์ข้อมูลเชิงลึก

## Business Questions

1. ทีมใดทำคะแนนได้ดีที่สุดในแต่ละฤดูกาล และแนวโน้มเปลี่ยนแปลงอย่างไร
2. ทีมช่างของทีมใดเข้าพิทได้เร็วที่สุด และดีขึ้นหรือแย่ลงเมื่อเทียบกับฤดูกาลก่อน
3. สนามใดมีอัตรา DNF สูงที่สุด และสาเหตุหลักคืออะไร
4. สภาพอากาศและอุณหภูมิแทร็กสัมพันธ์กับกลยุทธ์ยางและจำนวนครั้งเข้าพิทอย่างไร
5. นักขับคนใดไต่อันดับจากกริดได้ดีที่สุด
6. กลยุทธ์ 1-stop, 2-stop และ 3+-stop ให้อันดับปลายทางต่างกันอย่างไรในแต่ละสนาม

## ขอบเขตข้อมูล

| ชุดข้อมูล | ช่วงข้อมูลที่ใช้ | บทบาท |
|---|---:|---|
| Formula 1 CSV | 2000–2024 | ผลการแข่งขัน นักขับ ทีม สนาม สถานะ และ pit stop หลัก |
| Ergast/Jolpica API | 2023–2024 | ตรวจสอบรายการแข่งขันและสร้าง standings snapshot หลังแต่ละรอบ |
| OpenF1 API | 2023–2024 | session, driver, pit duration verification, stint/tyre และ weather |

ข้อมูล pit stop หลักเริ่มในปี 2011 ส่วนข้อมูลยางและอากาศแบบละเอียดมีในช่วง OpenF1 2023–2024

## Data Flow

```mermaid
flowchart LR
    A[Formula 1 CSV] --> P[Profile & Clean]
    B[Ergast/Jolpica JSON] --> S[Flatten to staging CSV]
    C[OpenF1 JSON] --> S
    S --> P
    P --> T[Transform & Integrate]
    T --> W[(DuckDB Star Schema)]
    W --> V[82 validation checks]
    W --> D[Streamlit Dashboard]
```

## โครงสร้างโครงการ

| ตำแหน่ง | เนื้อหา | เอกสาร |
|---|---|---|
| `01_Raw_Data/` | CSV ต้นฉบับ, API JSON cache และ source manifest | [Raw Data README](01_Raw_Data/README.md) |
| `02_ETL/` | extract, profile, transform/load, validate และ staging | [ETL README](02_ETL/README.md) |
| `03_Data_Warehouse/` | DuckDB, DDL, Star Schema และ validation report | [Warehouse README](03_Data_Warehouse/README.md) |
| `04_Dashboard/` | Streamlit app, query helpers และ tests | [Dashboard README](04_Dashboard/README.md) |
| `05_AI_Usage_Log/` | prompts, การนำไปใช้ และวิธีตรวจสอบ | [AI Usage Log](05_AI_Usage_Log/ai_usage_log.md) |
| `PROJECT_REPORT.md` | เนื้อหารายงานฉบับเต็มสำหรับแปลงเป็น Word/PDF | [Project Report](PROJECT_REPORT.md) |

## วิธีรันทั้งระบบ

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

หาก DBeaver หรือโปรแกรมอื่นเปิด `f1_dw.duckdb` อยู่ ให้ปิด connection ก่อนรัน transform/load

## สถานะล่าสุด

| รายการ | ผลลัพธ์ |
|---|---:|
| Fact tables | 4 |
| Dimension tables | 8 |
| Warehouse validation | 82/82 PASS |
| Automated tests | 15/15 PASS |
| OpenF1 race matches | 46 |
| OpenF1 pit-stop matches | 1,472/1,480 |
| Ergast race verifications | 46/46 |

## ลิงก์

- [GitHub repository](https://github.com/SleepyCaTT1425/Datamining-project)
- [Live Streamlit dashboard](https://sleepycatt1425-datamining-project-dashboardapp.streamlit.app/)
- [Formula 1 World Championship dataset](https://www.kaggle.com/datasets/rohanrao/formula-1-world-championship-1950-2020)
- [Jolpica F1 API](https://api.jolpi.ca/ergast/f1/)
- [OpenF1 API](https://openf1.org/)
