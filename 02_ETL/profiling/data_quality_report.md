# Data Quality Assessment Report

โปรเจกต์: Mini Data Warehouse — Formula 1  
สร้างโดย `02_ETL/02_profile_data.py` เมื่อ 2026-08-12 00:17

---

## 1. ภาพรวมแหล่งข้อมูล

| source | table | rows | cols | null_cells_% |
|---|---|---|---|---|
| CSV (Ergast dump) | circuits.csv | 77 | 9 | 0.0 |
| CSV (Ergast dump) | constructor_results.csv | 12625 | 5 | 19.97 |
| CSV (Ergast dump) | constructor_standings.csv | 13391 | 7 | 0.0 |
| CSV (Ergast dump) | constructors.csv | 212 | 5 | 0.0 |
| CSV (Ergast dump) | driver_standings.csv | 34863 | 7 | 0.0 |
| CSV (Ergast dump) | drivers.csv | 861 | 9 | 20.12 |
| CSV (Ergast dump) | lap_times.csv | 589081 | 6 | 0.0 |
| CSV (Ergast dump) | pit_stops.csv | 11371 | 7 | 0.0 |
| CSV (Ergast dump) | qualifying.csv | 10494 | 9 | 12.35 |
| CSV (Ergast dump) | races.csv | 1125 | 18 | 56.04 |
| CSV (Ergast dump) | results.csv | 26759 | 18 | 25.51 |
| CSV (Ergast dump) | seasons.csv | 75 | 2 | 0.0 |
| CSV (Ergast dump) | sprint_results.csv | 360 | 16 | 1.27 |
| CSV (Ergast dump) | status.csv | 139 | 2 | 0.0 |
| API: Ergast/Jolpica | ergast_constructor_standings_by_round.csv | 460 | 8 | 0.0 |
| API: Ergast/Jolpica | ergast_driver_standings_by_round.csv | 981 | 11 | 0.03 |
| API: Ergast/Jolpica | ergast_races.csv | 46 | 14 | 5.28 |
| API: OpenF1 | openf1_drivers.csv | 879 | 15 | 0.22 |
| API: OpenF1 | openf1_pit_stops.csv | 1480 | 11 | 8.18 |
| API: OpenF1 | openf1_sessions.csv | 241 | 15 | 0.0 |
| API: OpenF1 | openf1_stints.csv | 2659 | 11 | 0.16 |
| API: OpenF1 | openf1_weather.csv | 7309 | 13 | 0.0 |

รวม 22 ตาราง / 715,488 แถว จาก 3 แหล่ง (CSV, OpenF1 API, Ergast API)

## 2. ปัญหาที่ 1 — Missing Values

### คอลัมน์ที่มีค่าว่างสูงสุด 20 อันดับ

| group | table | column | pct_missing | n_missing |
|---|---|---|---|---|
| CSV | constructor_results.csv | status | 99.9 | 12608 |
| CSV | races.csv | sprint_time | 98.7 | 1110 |
| CSV | races.csv | sprint_date | 98.4 | 1107 |
| CSV | races.csv | fp3_time | 95.3 | 1072 |
| CSV | races.csv | quali_time | 94.0 | 1057 |
| CSV | races.csv | fp1_time | 94.0 | 1057 |
| CSV | races.csv | fp2_time | 94.0 | 1057 |
| CSV | races.csv | fp3_date | 93.6 | 1053 |
| CSV | drivers.csv | number | 93.1 | 802 |
| CSV | races.csv | fp2_date | 92.0 | 1035 |
| CSV | races.csv | quali_date | 92.0 | 1035 |
| CSV | races.csv | fp1_date | 92.0 | 1035 |
| API | openf1_pit_stops.csv | stop_duration | 89.9 | 1331 |
| CSV | drivers.csv | code | 87.9 | 757 |
| API | ergast_races.csv | sprint_date | 73.9 | 34 |
| CSV | results.csv | time | 71.3 | 19079 |
| CSV | results.csv | milliseconds | 71.3 | 19079 |
| CSV | results.csv | fastestLapSpeed | 69.2 | 18507 |
| CSV | results.csv | fastestLap | 69.2 | 18507 |
| CSV | results.csv | fastestLapTime | 69.2 | 18507 |

### ค่าว่างแยกตามทศวรรษ (results.csv) — พิสูจน์ว่าเป็น structural missing ไม่ใช่ข้อมูลหาย

| decade | rows | fastestLapTime_null_pct | milliseconds_null_pct |
|---|---|---|---|
| 1950 | 2007 | 100 | 83 |
| 1960 | 2113 | 100 | 83 |
| 1970 | 3807 | 100 | 79 |
| 1980 | 4503 | 100 | 86 |
| 1990 | 4250 | 100 | 80 |
| 2000 | 3643 | 42 | 62 |
| 2010 | 4297 | 4 | 53 |
| 2020 | 2139 | 5 | 40 |

> `fastestLapTime` ว่าง 100% ก่อนปี 2004 เพราะ FIA เพิ่งเริ่มบันทึกรอบเร็วสุดอย่างเป็นทางการปีนั้น ไม่ใช่ข้อมูลสูญหาย → **ห้าม impute** ต้องกันด้วยการจำกัด grain ของ Fact ให้อยู่ในยุคที่มีข้อมูลครบ

## 3. ปัญหาที่ 2 — Duplicate Records

| table | business_key | dup_on_key | dup_full_row |
|---|---|---|---|
| results.csv | raceId+driverId | 91 | 0 |
| lap_times.csv | raceId+driverId+lap | 0 | 0 |
| pit_stops.csv | raceId+driverId+stop | 0 | 0 |
| qualifying.csv | raceId+driverId | 0 | 0 |
| driver_standings.csv | raceId+driverId | 0 | 0 |
| constructor_standings.csv | raceId+constructorId | 0 | 0 |
| races.csv | year+round | 0 | 0 |
| drivers.csv | driverId | 0 | 0 |
| circuits.csv | circuitId | 0 | 0 |

### ตัวอย่างแถวที่ซ้ำที่ระดับ business key (raceId + driverId)

| year | name | surname | constructorId | positionOrder | points | laps |
|---|---|---|---|---|---|---|
| 1950 | Italian Grand Prix | Ascari | 6 | 17 | 0.0 | 21 |
| 1950 | Italian Grand Prix | Ascari | 6 | 2 | 3.0 | 80 |
| 1950 | Indianapolis 500 | Bettenhausen | 150 | 31 | 0.0 | 30 |
| 1950 | Indianapolis 500 | Bettenhausen | 113 | 5 | 1.0 | 136 |
| 1950 | Italian Grand Prix | Fangio | 51 | 15 | 1.0 | 23 |
| 1950 | Italian Grand Prix | Fangio | 51 | 13 | 0.0 | 34 |
| 1950 | French Grand Prix | Rosier | 154 | 12 | 0.0 | 10 |
| 1950 | French Grand Prix | Rosier | 154 | 6 | 0.0 | 56 |

> ปีที่พบ: 1950–1978 — เป็นยุคที่นักขับ 'เปลี่ยนรถระหว่างการแข่ง' ได้ จึงมี 2 แถวต่อ 1 คนต่อ 1 สนาม แถวซ้ำนี้ถูกต้องตามความจริง แต่ผิดต่อ grain ที่เราจะประกาศ

## 4. ปัญหาที่ 3 — Mismatched Keys (ความสมบูรณ์ของการเชื่อมโยง)

### 4.1 Referential Integrity ภายในชุด CSV เดิม

| child | parent | orphan_keys | status |
|---|---|---|---|
| results.csv.raceId | races.csv.raceId | 0 | OK |
| results.csv.driverId | drivers.csv.driverId | 0 | OK |
| results.csv.constructorId | constructors.csv.constructorId | 0 | OK |
| results.csv.statusId | status.csv.statusId | 0 | OK |
| lap_times.csv.raceId | races.csv.raceId | 0 | OK |
| pit_stops.csv.driverId | drivers.csv.driverId | 0 | OK |
| races.csv.circuitId | circuits.csv.circuitId | 0 | OK |
| qualifying.csv.raceId | races.csv.raceId | 0 | OK |

> FK ภายในชุด CSV สมบูรณ์ทั้งหมด ปัญหาคีย์ทั้งหมดเกิดตอน **join ข้ามแหล่ง** ตามข้อ 4.2

### 4.2 Conformity ระหว่าง CSV เดิม กับ API (จุดที่พังจริง)

| join | n_api | unmatched | examples |
|---|---|---|---|
| openf1.name_acronym -> drivers.code | 25 | 0 | - |
| openf1.driver_number -> drivers.number | 27 | 2 | 1, 50 |
| openf1.location -> circuits.location | 24 | 5 | Lusail, Monaco, Montréal, Spa-Francorchamps, Yas Island |
| ergast.circuit_id -> circuits.circuitRef | 24 | 0 | - |

## 5. ปัญหาที่ 4 — ชื่อ Category ไม่สอดคล้องกัน

### 5.1 ทีมเดียวกันถูกบันทึกเป็นหลาย constructorId ตามยุค/สปอนเซอร์

| ทีม (ตัวตนเดียวกัน) | จำนวน constructorId | ชื่อที่ปรากฏในข้อมูล (เรียงตามเวลา) |
|---|---|---|
| Sauber (สวิส) | 3 | Sauber -> BMW Sauber -> Alfa Romeo |
| ทีมลูก Red Bull | 3 | Toro Rosso -> AlphaTauri -> RB F1 Team |
| Jordan -> Aston Martin | 7 | Jordan -> MF1 -> Spyker MF1 -> Spyker -> Force India -> Racing Point -> Aston Martin |
| Benetton -> Alpine | 4 | Benetton -> Renault -> Lotus F1 -> Alpine F1 Team |
| Tyrrell -> Mercedes | 5 | Tyrrell -> BAR -> Honda -> Brawn -> Mercedes |
| Virgin -> Manor | 3 | Virgin -> Marussia -> Manor Marussia |
| Stewart -> Red Bull | 3 | Stewart -> Jaguar -> Red Bull |

### 5.2 ปัญหาด้านกลับ — constructorId เดียวถูกใช้ซ้ำกับทีมคนละยุค (ตรวจอัตโนมัติจากช่องว่าง > 5 ปี)

| constructorId | name | จำนวนยุค | ช่วงปีที่ลงแข่ง | ปีที่ห่างที่สุด |
|---|---|---|---|---|
| 117 | Aston Martin | 2 | 1959-1960, 2021-2024 | 61 |
| 131 | Mercedes | 2 | 1954-1955, 2010-2024 | 55 |
| 11 | Honda | 2 | 1964-1968, 2006-2008 | 38 |
| 51 | Alfa Romeo | 4 | 1950-1951, 1963-1965, 1979-1985, 2019-2023 | 34 |
| 4 | Renault | 2 | 1977-1985, 2002-2020 | 17 |
| 54 | ATS | 2 | 1963-1963, 1978-1984 | 15 |
| 26 | Lola | 3 | 1962-1968, 1974-1975, 1985-1997 | 10 |
| 116 | Ewing | 2 | 1950-1950, 1960-1960 | 10 |
| 119 | Moore | 2 | 1950-1951, 1959-1959 | 8 |
| 21 | Arrows | 2 | 1978-1990, 1997-2002 | 7 |

> เช่น `Mercedes` ใช้ id เดียวกันทั้งทีมโรงงานปี 1954-1955 และทีมที่ซื้อ Brawn มาปี 2010 เป็นต้นไป ซึ่งคนละนิติบุคคลกันโดยสิ้นเชิง เช่นเดียวกับ `Aston Martin` (1959-1960 vs 2021+) และ `Alfa Romeo` ที่มีถึง 4 ยุค

### 5.3 อักขระที่ยังไม่ถูกแปลง / non-ASCII

| constructorId | constructorRef | name |
|---|---|---|
| 201 | lotus-pw | Lotus-Pratt &amp; Whitney |

- นามสกุลนักขับที่มีอักขระ non-ASCII: **23** แถว (Räikkönen, Häkkinen, ...)
- ชื่อเมืองของสนามที่มีอักขระ non-ASCII: **4** แถว (Montréal, São Paulo, ...)

### 5.4 status.csv มี 139 ค่า — ละเอียดเกินกว่าจะใส่กราฟตรง ๆ

ตัวอย่าง: Finished, Disqualified, Accident, Collision, Engine, Gearbox, Transmission, Clutch, Hydraulics, Electrical, +1 Lap, +2 Laps ...

### 5.5 compound (ชนิดยาง) จาก OpenF1

| compound | n_stints |
|---|---|
| HARD | 1015 |
| MEDIUM | 977 |
| SOFT | 462 |
| INTERMEDIATE | 191 |
| WET | 12 |
| UNKNOWN | 2 |

## 6. ปัญหาที่ 5 — Data Type / Format / หน่วยวัดไม่ตรงกัน

### 6.1 วันที่-เวลา 4 รูปแบบจาก 4 แหล่ง

| แหล่ง | คอลัมน์ | ตัวอย่าง | ปัญหา |
|---|---|---|---|
| races.csv | date + time (แยกกัน) | `2024-12-08` + `13:00:00` | แยก 2 คอลัมน์, ไม่ระบุ timezone, ว่าง 100% ก่อนปี 2000 |
| pit_stops.csv | time | `17:05:23` | มีแต่เวลา ไม่มีวันที่ ต้อง join กับ races.date ถึงจะได้ timestamp |
| Ergast API | date + time | `2023-03-05` + `15:00:00Z` | เวลาเป็น UTC ต่อท้ายด้วย Z |
| OpenF1 API | date | `2023-03-05T14:01:47.286000+00:00` | ISO-8601 พร้อม microseconds + offset timezone |

### 6.2 หน่วยวัดเวลาไม่ตรงกันในไฟล์เดียวกัน

| คอลัมน์ | รูปแบบที่พบ | จำนวนแถว | หมายเหตุ |
|---|---|---|---|
| pit_stops.duration | วินาที '26.898' | 10854 | ตีความเป็น float ได้ตรง ๆ |
| pit_stops.duration | นาที:วินาที '2:03.124' | 517 | float() พังทันที -> ต้อง parse แยก |
| lap_times.time | #:##.### | 588455 | มีทั้ง m:ss, mm:ss และ h:mm:ss ในคอลัมน์เดียว |
| lap_times.time | ##:##.### | 583 | มีทั้ง m:ss, mm:ss และ h:mm:ss ในคอลัมน์เดียว |
| lap_times.time | #:##:##.### | 43 | มีทั้ง m:ss, mm:ss และ h:mm:ss ในคอลัมน์เดียว |
| results.time | +##.### | 2973 | ผู้ชนะ = เวลารวม, คนอื่น = ส่วนต่าง (+) คนละความหมายในคอลัมน์เดียว |
| results.time | +#:##.### | 1614 | ผู้ชนะ = เวลารวม, คนอื่น = ส่วนต่าง (+) คนละความหมายในคอลัมน์เดียว |
| results.time | #:##:##.### | 765 | ผู้ชนะ = เวลารวม, คนอื่น = ส่วนต่าง (+) คนละความหมายในคอลัมน์เดียว |

### 6.3 ตรวจสอบก่อนตัดสินใจว่าจะใช้คอลัมน์ไหนเป็น Measure

| การตรวจ | แถวที่ไม่ตรง | จากทั้งหมด |
|---|---|---|
| pit_stops: parse(duration) == milliseconds | 0 | 11371 |
| lap_times: parse(time) == milliseconds (sample 50k) | 0 | 50000 |

> ผ่านทั้งคู่ → ตัดสินใจใช้ `milliseconds` เป็น measure หลัก และทิ้งคอลัมน์สตริงไป

### 6.4 ปัญหา dtype จาก sentinel `\N`

- อ่านแบบธรรมดา `pd.read_csv()` → คอลัมน์ที่ควรเป็นตัวเลข **6/6** คอลัมน์ กลายเป็นข้อความ: `position, milliseconds, fastestLap, rank, number, fastestLapSpeed`
- อ่านด้วย `na_values=['\\N']` → กลับมาเป็นตัวเลขถูกต้อง `position, milliseconds, fastestLap, rank, number, fastestLapSpeed`

## 7. ปัญหาที่ 6 — Invalid Values / Outliers

| การตรวจ | จำนวน | ค่าสุดขั้ว |
|---|---|---|
| pit stop นานเกิน 60 วินาที (จริง ๆ คือเข้าโรงซ่อม ไม่ใช่ pit stop) | 517 | 3,069 วินาที |
| pit stop สั้นกว่า 15 วินาที (เร็วผิดปกติสำหรับเวลารวมในเลน) | 56 | 12.897 วินาที |
| position ว่างพร้อม positionText = R/D/N/W/E/F (ไม่จบการแข่ง — ถูกต้องตามความหมาย) | 10953 | ไม่ใช่ error ต้องแปลงเป็น flag |
| position ว่าง แต่ positionText เป็นตัวเลข (ขัดแย้งกันเอง) | 2 | resultId=1149, resultId=1152 |
| grid = 0 (ออกตัวจากพิท ไม่ใช่อันดับกริดจริง) | 1638 | 0 |

### 7.1 เคสที่สงสัยว่าผิด แต่ตรวจแล้วไม่ใช่ error

- พบ 165 แถวที่อุณหภูมิพื้นแทร็ก **ต่ำกว่า** อุณหภูมิอากาศ ซึ่งปกติไม่ควรเกิด
- ตรวจบริบทแล้วพบว่าเกิดที่สนาม **Las Vegas** เท่านั้น และมีฝน 0 แถว
- สรุป: เป็นการแข่งกลางคืนในทะเลทราย พื้นแทร็กเย็นตัวเร็วกว่าอากาศ → **ข้อมูลถูกต้อง ไม่ต้องแก้** แต่ต้องบันทึกไว้ กันคนอ่าน Dashboard เข้าใจผิด

## 8. ทะเบียนปัญหาคุณภาพข้อมูล (Issue Register)

| issue_id | category | source | description | evidence |
|---|---|---|---|---|
| DQ-01 | Missing Values | results.csv | milliseconds/time ว่างเมื่อรถไม่จบการแข่งขันหรือโดน lap (DNF/+1 Lap) | 19,079 / 26,759 แถว (71%) |
| DQ-02 | Missing Values | results.csv | fastestLapTime/fastestLapSpeed/rank ว่างทั้งหมดก่อนปี 2004 (structural missing) | 69% ของทั้งไฟล์, 100% ในทศวรรษ 1950-1990 |
| DQ-03 | Missing Values | qualifying.csv | q2/q3 ว่างสำหรับนักขับที่ตกรอบคัดเลือกรอบแรก (เป็นค่าว่างที่มีความหมาย) | q3 ว่าง 65%, q2 ว่าง 44% |
| DQ-04 | Missing Values | drivers.csv | number/code ว่างสำหรับนักขับยุคเก่า (permanent number เริ่มใช้ปี 2014) | number ว่าง 93%, code ว่าง 88% |
| DQ-05 | Semantic Consistency | openf1_pit_stops.csv (API) | stop_duration คือเวลาที่รถหยุดนิ่ง ไม่ใช่เวลารวมใน pit lane แบบ pit_duration/lane_duration | stop_duration ว่าง 1,331 / 1,480 แถว และมีหน่วยเวลาแต่คนละความหมาย |
| DQ-06 | Duplicate Records | results.csv | มีมากกว่า 1 แถวต่อ (raceId, driverId) จากกรณีนักขับเปลี่ยนรถ/ขับร่วมคันในยุคแรก | 91 แถว ในช่วงปี 1950–1978 |
| DQ-07 | Mismatched Keys | openf1_drivers.csv <-> drivers.csv | driver_number จาก API ไม่มีใน drivers.csv (เบอร์ 1 ของแชมป์โลก และเบอร์นักขับสำรอง) | เบอร์ที่ไม่แมตช์: [1, 50] |
| DQ-08 | Mismatched Keys | openf1_sessions.csv <-> circuits.csv | ชื่อสถานที่จัดแข่งเขียนไม่ตรงกันระหว่าง 2 แหล่ง (รวมปัญหาอักขระ non-ASCII เช่น Montréal) | ไม่แมตช์ 5 ชื่อ: Lusail, Monaco, Montréal, Spa-Francorchamps, Yas Island |
| DQ-09 | Inconsistent Category | constructors.csv | ทีมเดียวกันเปลี่ยนชื่อตามสปอนเซอร์/เจ้าของ ทำให้ 1 ทีมกลายเป็นหลาย constructorId | 7 สายทีม รวม 28 constructorId (เช่น Toro Rosso -> AlphaTauri -> RB F1 Team) |
| DQ-10 | Inconsistent Category | constructors.csv | constructorId เดียวถูกใช้กับทีมที่เป็นคนละองค์กรกันในคนละยุค (ชื่อซ้ำแต่ไม่ใช่ทีมเดียวกัน) | 15 constructorId มีมากกว่า 1 ยุค เช่น Mercedes (1954-1955 / 2010-2024), Alfa Romeo (4 ยุค) |
| DQ-11 | Invalid Value | constructors.csv | ชื่อทีมยังติด HTML entity ที่ยังไม่ถูก decode | 1 แถว: Lotus-Pratt &amp; Whitney |
| DQ-12 | Inconsistent Category | drivers.csv / circuits.csv | ข้อความมีอักขระ non-ASCII (สระ/วรรณยุกต์ยุโรป) ที่แต่ละแหล่งเขียนไม่เหมือนกัน | นักขับ 23 แถว, สนาม 4 แถว |
| DQ-13 | Inconsistent Category | status.csv | status มี 139 ค่า ปนกันทั้งผลการจบ ('Finished', '+1 Lap') และสาเหตุเสีย ('Engine','Gearbox') | 139 distinct values |
| DQ-14 | Invalid Value | openf1_stints.csv (API) | compound มีค่า 'UNKNOWN' ซึ่งไม่ใช่ชนิดยางจริง | 2 stints จาก 2,659 |
| DQ-15 | Date Format | ทุกแหล่ง | วันที่/เวลามา 4 รูปแบบ (แยกคอลัมน์, เวลาเปล่า, UTC ต่อท้าย Z, ISO-8601 + microseconds) | 4 รูปแบบจาก 4 แหล่ง |
| DQ-16 | หน่วยวัดไม่ตรงกัน | pit_stops.csv | duration ปนกัน 2 หน่วย: วินาทีล้วน กับ นาที:วินาที | 517 จาก 11,371 แถวเป็นแบบ m:ss.mmm |
| DQ-17 | หน่วยวัดไม่ตรงกัน | results.csv | time เก็บ 2 ความหมายในคอลัมน์เดียว: เวลารวมของผู้ชนะ vs ส่วนต่างจากผู้ชนะ (+) | เวลารวม 1,128 แถว / ส่วนต่าง 6,552 แถว |
| DQ-18 | Data Type | ทุกไฟล์ CSV | ใช้ \N เป็นตัวแทน NULL ทำให้ pandas อ่านคอลัมน์ตัวเลขเป็น string | กระทบคอลัมน์ ['position', 'milliseconds', 'fastestLap', 'rank', 'number', 'fastestLapSpeed'] ใน results.csv (และอีกหลายไฟล์) |
| DQ-19 | Invalid Value | results.csv | position เป็น NULL ทั้งที่ positionText เป็นตัวเลข ซึ่งขัดแย้งกันเอง | 2 แถว (resultId 1149, 1152) |
| DQ-20 | Invalid Value | pit_stops.csv | duration มีค่าสูงสุดถึงหลักพันวินาที ซึ่งไม่ใช่การเข้าพิทปกติ | 517 แถว > 60 วินาที, สูงสุด 3,069 วินาที |
| DQ-21 | Invalid Value | results.csv | grid = 0 หมายถึงออกตัวจากพิทเลน ไม่ใช่ 'อันดับกริดที่ 0' | 1,638 แถว |

### สรุปจำนวนปัญหาแยกตามประเภท

| category | n_issues |
|---|---|
| Invalid Value | 5 |
| Missing Values | 4 |
| Inconsistent Category | 4 |
| Mismatched Keys | 2 |
| หน่วยวัดไม่ตรงกัน | 2 |
| Semantic Consistency | 1 |
| Duplicate Records | 1 |
| Date Format | 1 |
| Data Type | 1 |

> แผนการแก้ไขรายข้อดูได้ที่คอลัมน์ `fix_plan` ใน `issue_register.csv` และจะถูกนำไปทำจริงในสคริปต์ `03_transform_load.py`
