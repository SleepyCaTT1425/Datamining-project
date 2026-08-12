# Formula 1 Streamlit Dashboard

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://sleepycatt1425-datamining-project-dashboardapp.streamlit.app/)

Interactive Dashboard ที่ query ข้อมูลจาก `03_Data_Warehouse/f1_dw.duckdb` และเชื่อมทุกกราฟกับ Business Questions ที่กำหนดไว้

## Live App

https://sleepycatt1425-datamining-project-dashboardapp.streamlit.app/

## Install and Run

รันจาก project root:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run 04_Dashboard/app.py
```

Local URL: `http://localhost:8501`

ตัวแปร `F1_DW_PATH` สามารถชี้ไปยัง DuckDB อื่นสำหรับ testing/deployment ได้

## Files

| ไฟล์ | หน้าที่ |
|---|---|
| `app.py` | Streamlit layout, controls, KPI cards, charts และ insight rendering |
| `dashboard_queries.py` | DuckDB queries, filtering, metric calculations และ insight builders |
| `test_dashboard_data.py` | tests สำหรับ query helpers, metrics, filters และ business logic |

## Dashboard Requirements Coverage

| Requirement | Implementation | สถานะ |
|---|---|:---:|
| Headline measures ≥3 | Total Points, DNF Rate, Average Valid Pit Stop | ✓ |
| Charts ≥5 | 6 Plotly charts + 1 Altair standings chart | ✓ |
| Time analysis ≥1 | points by season และ pit performance by season | ✓ |
| Comparison chart ≥1 | teams, circuits, drivers, tyres และ pit strategies | ✓ |
| Interactive controls ≥2 | season range, constructor, driver, circuit, standing type, season, entities, metric | ✓ |
| Insights/recommendations ≥5 | filter-aware generator รับประกันอย่างน้อย 5 ข้อ | ✓ |

## Business Question to Chart Mapping

| BQ | กราฟ | Chart type | Measure |
|---|---|---|---|
| BQ1 | Team Points by Season | line chart | Total Points |
| BQ2 | Average Valid Pit-stop Time by Team and Season | line chart | Avg Pit Stop Duration |
| BQ3 | Highest DNF-rate Circuits and Main Cause | horizontal bar | DNF Rate % |
| BQ4 | Tyre and Weather Strategy | grouped bar | Avg Stint Length, Pit Stops |
| BQ5 | Average Positions Gained by Driver | horizontal bar | Avg Positions Gained |
| BQ6 | Pit Strategy vs Finish Position by Circuit | grouped bar | Avg Finish Position by stop strategy |

ทุกกราฟใช้ global filters เดียวกันและแสดงข้อความอธิบายเมื่อ sample size หรือ enrichment coverage ไม่เพียงพอ

## Interactive Controls

- Season range slider
- Constructor multiselect
- Driver multiselect
- Circuit multiselect
- CSV download สำหรับ constructor-points summary หลังใช้ filters

## Insights and Recommendations

ระบบสร้างข้อความจากข้อมูลที่ผ่าน filters เช่น:

- ทีมที่ทำคะแนนรวมสูงสุดในช่วงที่เลือก
- ทีมที่มี valid pit-stop average ต่ำที่สุดโดยกำหนด sample threshold
- สนามที่มี DNF rate สูงพร้อมสาเหตุหลัก
- นักขับที่ไต่อันดับเฉลี่ยดีที่สุด
- tyre/weather combination ที่มี stint ยาว
- กลยุทธ์ pit ที่สัมพันธ์กับอันดับปลายทางดีที่สุด

ข้อความเหล่านี้เป็น descriptive insights ไม่ใช่ causal conclusions และมี fallback notes เรื่อง sample size, coverage และการเปรียบเทียบกับภาพรวม

## Data Coverage and Limitations

- race-result analysis: 2000–2024
- pit-stop analysis: 2011–2024
- detailed tyre/weather enrichment: 2023–2024
- average pit time กรองเฉพาะ 15–60 วินาทีเพื่อตัด non-standard stops
- tyre/weather และ strategy results แสดงความสัมพันธ์เชิงพรรณนา ไม่พิสูจน์เหตุและผล
- filters ที่แคบมากอาจไม่มีข้อมูลหรือมี sample size ต่ำ ระบบจะแสดง warning แทนกราฟที่ชวนเข้าใจผิด

## Streamlit Community Cloud Deployment

| Setting | Value |
|---|---|
| Repository | `SleepyCaTT1425/Datamining-project` |
| Branch | `main` |
| Main file | `04_Dashboard/app.py` |
| Database | `03_Data_Warehouse/f1_dw.duckdb` |
| Dependencies | root `requirements.txt` |

เมื่อ push เข้า `main` Streamlit จะ redeploy จาก source และ database snapshot ที่ track อยู่ใน GitHub

## Ergast championship snapshots

The dashboard also reads `fact_driver_standing_snapshot` and
`fact_constructor_standing_snapshot` from the warehouse. The **Championship
standings progression by round** section lets users switch between Driver and
Constructor, choose a season and entities, and choose Position, Points, or Wins.
These are cumulative Ergast snapshots after each round, so the visualization
plots each snapshot and never sums points or wins across rounds. Position uses a
reversed ranking axis so P1 appears at the top.

## Test

```powershell
python -m pytest -q
```

ผลล่าสุด: 15/15 repository tests ผ่าน โดยครอบคลุม query, filter, metric และ insight helpers ส่วน UI runtime ควร smoke-test จาก live app หลัง deployment ทุกครั้ง
