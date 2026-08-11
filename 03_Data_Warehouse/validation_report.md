# Data Warehouse Validation Report

สร้างเมื่อ: 2026-08-11T16:19:22+00:00
Database: `f1_dw.duckdb`

## สรุป: PASS — 82/82 checks ผ่าน

## จำนวนแถว

| table | rows |
|---|---:|
| dim_date | 9,132 |
| dim_driver | 126 |
| dim_constructor | 38 |
| dim_circuit | 38 |
| dim_race | 479 |
| dim_status | 139 |
| dim_tyre | 6 |
| dim_weather | 14 |
| fact_race_result | 10,079 |
| fact_pit_stop | 11,371 |
| fact_driver_standing_snapshot | 981 |
| fact_constructor_standing_snapshot | 460 |

## Coverage

- Race sessions ที่เชื่อม OpenF1 ได้: **46**
- Races ที่ตรวจตรงกับ Ergast/Jolpica API: **46**
- Pit-stop rows ที่เชื่อม OpenF1 ได้: **1,472**
- Pit-stop rows ที่ระยะเวลาตรงกันภายใน 100 ms: **1,472**
- Pit-stop rows ที่เชื่อมชนิดยางได้: **1,730**

## Checks

| result | check | actual | expected | detail |
|---|---|---:|---:|---|
| PASS | Expected table set | ['dim_circuit', 'dim_constructor', 'dim_date', 'dim_driver', 'dim_race', 'dim_status', 'dim_tyre', 'dim_weather', 'fact_constructor_standing_snapshot', 'fact_driver_standing_snapshot', 'fact_pit_stop', 'fact_race_result'] | ['dim_circuit', 'dim_constructor', 'dim_date', 'dim_driver', 'dim_race', 'dim_status', 'dim_tyre', 'dim_weather', 'fact_constructor_standing_snapshot', 'fact_driver_standing_snapshot', 'fact_pit_stop', 'fact_race_result'] | 4 facts + 8 dimensions |
| PASS | dim_date not empty | True | True |  |
| PASS | dim_date.date_key unique | 0 | 0 |  |
| PASS | dim_date.date_key not null | 0 | 0 |  |
| PASS | dim_driver not empty | True | True |  |
| PASS | dim_driver.driver_key unique | 0 | 0 |  |
| PASS | dim_driver.driver_key not null | 0 | 0 |  |
| PASS | dim_constructor not empty | True | True |  |
| PASS | dim_constructor.constructor_key unique | 0 | 0 |  |
| PASS | dim_constructor.constructor_key not null | 0 | 0 |  |
| PASS | dim_circuit not empty | True | True |  |
| PASS | dim_circuit.circuit_key unique | 0 | 0 |  |
| PASS | dim_circuit.circuit_key not null | 0 | 0 |  |
| PASS | dim_race not empty | True | True |  |
| PASS | dim_race.race_key unique | 0 | 0 |  |
| PASS | dim_race.race_key not null | 0 | 0 |  |
| PASS | dim_status not empty | True | True |  |
| PASS | dim_status.status_key unique | 0 | 0 |  |
| PASS | dim_status.status_key not null | 0 | 0 |  |
| PASS | dim_tyre not empty | True | True |  |
| PASS | dim_tyre.tyre_key unique | 0 | 0 |  |
| PASS | dim_tyre.tyre_key not null | 0 | 0 |  |
| PASS | dim_weather not empty | True | True |  |
| PASS | dim_weather.weather_key unique | 0 | 0 |  |
| PASS | dim_weather.weather_key not null | 0 | 0 |  |
| PASS | fact_race_result not empty | True | True |  |
| PASS | fact_race_result.race_result_key unique | 0 | 0 |  |
| PASS | fact_race_result.race_result_key not null | 0 | 0 |  |
| PASS | fact_pit_stop not empty | True | True |  |
| PASS | fact_pit_stop.pit_stop_key unique | 0 | 0 |  |
| PASS | fact_pit_stop.pit_stop_key not null | 0 | 0 |  |
| PASS | fact_driver_standing_snapshot not empty | True | True |  |
| PASS | fact_driver_standing_snapshot.driver_standing_snapshot_key unique | 0 | 0 |  |
| PASS | fact_driver_standing_snapshot.driver_standing_snapshot_key not null | 0 | 0 |  |
| PASS | fact_constructor_standing_snapshot not empty | True | True |  |
| PASS | fact_constructor_standing_snapshot.constructor_standing_snapshot_key unique | 0 | 0 |  |
| PASS | fact_constructor_standing_snapshot.constructor_standing_snapshot_key not null | 0 | 0 |  |
| PASS | FK fact_race_result.date_key -> dim_date.date_key | 0 | 0 |  |
| PASS | FK fact_race_result.race_key -> dim_race.race_key | 0 | 0 |  |
| PASS | FK fact_race_result.driver_key -> dim_driver.driver_key | 0 | 0 |  |
| PASS | FK fact_race_result.constructor_key -> dim_constructor.constructor_key | 0 | 0 |  |
| PASS | FK fact_race_result.circuit_key -> dim_circuit.circuit_key | 0 | 0 |  |
| PASS | FK fact_race_result.status_key -> dim_status.status_key | 0 | 0 |  |
| PASS | FK fact_race_result.weather_key -> dim_weather.weather_key | 0 | 0 |  |
| PASS | FK fact_pit_stop.date_key -> dim_date.date_key | 0 | 0 |  |
| PASS | FK fact_pit_stop.race_key -> dim_race.race_key | 0 | 0 |  |
| PASS | FK fact_pit_stop.driver_key -> dim_driver.driver_key | 0 | 0 |  |
| PASS | FK fact_pit_stop.constructor_key -> dim_constructor.constructor_key | 0 | 0 |  |
| PASS | FK fact_pit_stop.circuit_key -> dim_circuit.circuit_key | 0 | 0 |  |
| PASS | FK fact_pit_stop.tyre_key -> dim_tyre.tyre_key | 0 | 0 |  |
| PASS | FK fact_pit_stop.weather_key -> dim_weather.weather_key | 0 | 0 |  |
| PASS | FK fact_driver_standing_snapshot.date_key -> dim_date.date_key | 0 | 0 |  |
| PASS | FK fact_driver_standing_snapshot.race_key -> dim_race.race_key | 0 | 0 |  |
| PASS | FK fact_driver_standing_snapshot.driver_key -> dim_driver.driver_key | 0 | 0 |  |
| PASS | FK fact_constructor_standing_snapshot.date_key -> dim_date.date_key | 0 | 0 |  |
| PASS | FK fact_constructor_standing_snapshot.race_key -> dim_race.race_key | 0 | 0 |  |
| PASS | FK fact_constructor_standing_snapshot.constructor_key -> dim_constructor.constructor_key | 0 | 0 |  |
| PASS | Race fact row count matches scoped source | 10079 | 10079 |  |
| PASS | positions_gained formula | 0 | 0 |  |
| PASS | is_win formula | 0 | 0 |  |
| PASS | is_podium formula | 0 | 0 |  |
| PASS | No negative winner gaps | 0 | 0 |  |
| PASS | Race-result business identifier unique | 0 | 0 |  |
| PASS | Total points preserved | 37069.0 | 37069.0 |  |
| PASS | Pit fact row count matches scoped source | 11371 | 11371 |  |
| PASS | Pit duration unit conversion | 0 | 0 |  |
| PASS | Valid pit-stop flag | 0 | 0 |  |
| PASS | Race progress range | 0 | 0 |  |
| PASS | Pit-stop business grain unique | 0 | 0 |  |
| PASS | Total pit duration preserved | 969155965 | 969155965 |  |
| PASS | OpenF1 pit-stop match coverage | 1472 | 1472 |  |
| PASS | OpenF1 pit-stop source used (>=99% matched) | True | True | 1,472/1,480 = 99.46% |
| PASS | OpenF1 pit-stop delta formula | 0 | 0 |  |
| PASS | OpenF1 pit-stop verification flag | 0 | 0 |  |
| PASS | OpenF1 matched pit durations agree within 100 ms | 0 | 0 |  |
| PASS | Driver-standing fact row count matches Ergast staging | 981 | 981 |  |
| PASS | Driver-standing snapshot grain unique | 0 | 0 |  |
| PASS | Driver-standing measures valid | 0 | 0 |  |
| PASS | Constructor-standing fact row count matches Ergast staging | 460 | 460 |  |
| PASS | Constructor-standing snapshot grain unique | 0 | 0 |  |
| PASS | Constructor-standing measures valid | 0 | 0 |  |
| PASS | Ergast race verification coverage | 46 | 46 |  |
