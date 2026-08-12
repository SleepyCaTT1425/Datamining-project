"""Data access and metric helpers for the Formula 1 Streamlit dashboard."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict

import duckdb
import pandas as pd


class KPIValues(TypedDict):
    total_points: float
    dnf_rate_pct: float | None
    avg_valid_pit_sec: float | None
    race_entries: int
    valid_pit_stops: int


RACE_RESULT_SQL = """
SELECT
    f.race_result_key,
    f.race_key,
    f.driver_key,
    f.constructor_key,
    r.season_year,
    r.round_no,
    r.race_name,
    c.constructor_name,
    c.team_lineage_name,
    d.full_name AS driver_name,
    ci.circuit_name,
    ci.country,
    s.status_group,
    w.track_condition,
    CAST(f.points AS DOUBLE) AS points,
    f.grid_position,
    f.finish_position,
    f.positions_gained,
    f.laps_completed,
    CAST(f.fastest_lap_speed_kph AS DOUBLE) AS fastest_lap_speed_kph,
    f.is_win,
    f.is_podium,
    f.is_dnf
FROM fact_race_result AS f
JOIN dim_race AS r USING (race_key)
JOIN dim_constructor AS c USING (constructor_key)
JOIN dim_driver AS d USING (driver_key)
JOIN dim_circuit AS ci USING (circuit_key)
JOIN dim_status AS s USING (status_key)
JOIN dim_weather AS w USING (weather_key)
"""


PIT_STOP_SQL = """
SELECT
    f.pit_stop_key,
    f.race_key,
    f.driver_key,
    f.constructor_key,
    r.season_year,
    r.round_no,
    r.race_name,
    c.constructor_name,
    c.team_lineage_name,
    d.full_name AS driver_name,
    ci.circuit_name,
    ci.country,
    t.compound,
    t.compound_group,
    w.track_condition,
    w.air_temp_band,
    w.track_temp_band,
    w.is_rain_affected,
    f.stop_number,
    f.lap_number,
    CAST(f.pit_duration_sec AS DOUBLE) AS pit_duration_sec,
    f.is_valid_pitstop,
    f.tyre_age_at_start_laps,
    f.stint_length_laps,
    CAST(f.race_progress_pct AS DOUBLE) AS race_progress_pct
FROM fact_pit_stop AS f
JOIN dim_race AS r USING (race_key)
JOIN dim_constructor AS c USING (constructor_key)
JOIN dim_driver AS d USING (driver_key)
JOIN dim_circuit AS ci USING (circuit_key)
JOIN dim_tyre AS t USING (tyre_key)
JOIN dim_weather AS w USING (weather_key)
"""


DRIVER_STANDING_SQL = """
SELECT
    f.driver_standing_snapshot_key,
    f.race_key,
    f.driver_key,
    r.season_year,
    r.round_no,
    r.race_name,
    d.full_name AS driver_name,
    f.championship_position,
    CAST(f.championship_points AS DOUBLE) AS championship_points,
    f.championship_wins,
    'Ergast API' AS source_name
FROM fact_driver_standing_snapshot AS f
JOIN dim_race AS r USING (race_key)
JOIN dim_driver AS d USING (driver_key)
"""


CONSTRUCTOR_STANDING_SQL = """
SELECT
    f.constructor_standing_snapshot_key,
    f.race_key,
    f.constructor_key,
    r.season_year,
    r.round_no,
    r.race_name,
    c.constructor_name,
    c.team_lineage_name,
    f.championship_position,
    CAST(f.championship_points AS DOUBLE) AS championship_points,
    f.championship_wins,
    'Ergast API' AS source_name
FROM fact_constructor_standing_snapshot AS f
JOIN dim_race AS r USING (race_key)
JOIN dim_constructor AS c USING (constructor_key)
"""


def load_dashboard_data(
    database_path: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load dashboard facts with conformed dimensions and source lineage.

    Standing facts contain cumulative snapshots. Callers must select a round or
    plot the snapshot series; they must not sum championship points across rounds.
    """
    if not database_path.is_file():
        raise FileNotFoundError(f"Data warehouse not found: {database_path}")

    connection = duckdb.connect(str(database_path), read_only=True)
    try:
        race_results = connection.execute(RACE_RESULT_SQL).fetchdf()
        pit_stops = connection.execute(PIT_STOP_SQL).fetchdf()
        driver_standings = connection.execute(DRIVER_STANDING_SQL).fetchdf()
        constructor_standings = connection.execute(CONSTRUCTOR_STANDING_SQL).fetchdf()
    finally:
        connection.close()
    return race_results, pit_stops, driver_standings, constructor_standings


def filter_standing_progression(
    standings: pd.DataFrame,
    entity_type: str,
    season_year: int,
    entities: Iterable[str] = (),
) -> pd.DataFrame:
    """Return one season's cumulative standings snapshots for selected entities.

    ``championship_points`` and ``championship_wins`` are already cumulative at
    each round. This helper only filters and sorts rows; it intentionally never
    aggregates or sums across rounds.
    """
    entity_column = {
        "Driver": "driver_name",
        "Constructor": "constructor_name",
    }.get(entity_type)
    if entity_column is None:
        raise ValueError("entity_type must be 'Driver' or 'Constructor'")

    required = {
        "season_year",
        "round_no",
        entity_column,
        "championship_position",
        "championship_points",
        "championship_wins",
    }
    missing = required.difference(standings.columns)
    if missing:
        raise ValueError(f"Standing data is missing columns: {sorted(missing)}")

    filtered = standings[standings["season_year"].eq(season_year)].copy()
    selected = list(entities)
    if selected:
        filtered = filtered[filtered[entity_column].isin(selected)]
    return filtered.sort_values([entity_column, "round_no"], kind="stable").reset_index(
        drop=True
    )


def apply_filters(
    data: pd.DataFrame,
    season_range: tuple[int, int],
    constructors: Iterable[str] = (),
    drivers: Iterable[str] = (),
    circuits: Iterable[str] = (),
) -> pd.DataFrame:
    """Apply the dashboard's global filters; an empty selection means all."""
    filtered = data[data["season_year"].between(*season_range)].copy()
    selections = {
        "constructor_name": list(constructors),
        "driver_name": list(drivers),
        "circuit_name": list(circuits),
    }
    for column, values in selections.items():
        if values:
            filtered = filtered[filtered[column].isin(values)]
    return filtered


def calculate_kpis(race_results: pd.DataFrame, pit_stops: pd.DataFrame) -> KPIValues:
    """Return the three assignment headline measures plus coverage counts."""
    valid_pits = pit_stops[pit_stops["is_valid_pitstop"].fillna(False)]
    dnf_rate = None
    if not race_results.empty:
        dnf_rate = float(race_results["is_dnf"].fillna(False).mean() * 100)
    avg_pit = None
    if not valid_pits.empty:
        avg_pit = float(valid_pits["pit_duration_sec"].mean())

    return {
        "total_points": float(race_results["points"].fillna(0).sum()),
        "dnf_rate_pct": dnf_rate,
        "avg_valid_pit_sec": avg_pit,
        "race_entries": len(race_results),
        "valid_pit_stops": len(valid_pits),
    }


def team_points_by_season(race_results: pd.DataFrame) -> pd.DataFrame:
    return (
        race_results.groupby(
            ["season_year", "constructor_name"], as_index=False, observed=True
        )
        .agg(points=("points", "sum"))
        .sort_values(["season_year", "points"], ascending=[True, False])
    )


def pit_time_by_team_season(pit_stops: pd.DataFrame) -> pd.DataFrame:
    valid = pit_stops[pit_stops["is_valid_pitstop"].fillna(False)]
    return (
        valid.groupby(
            ["season_year", "constructor_name"], as_index=False, observed=True
        )
        .agg(
            avg_pit_sec=("pit_duration_sec", "mean"),
            valid_stops=("pit_stop_key", "size"),
        )
        .sort_values(["season_year", "avg_pit_sec"])
    )


def dnf_by_circuit(race_results: pd.DataFrame) -> pd.DataFrame:
    if race_results.empty:
        return pd.DataFrame(
            columns=["circuit_name", "entries", "dnfs", "dnf_rate_pct", "top_cause"]
        )

    totals = race_results.groupby("circuit_name", as_index=False, observed=True).agg(
        entries=("race_result_key", "size"), dnfs=("is_dnf", "sum")
    )
    totals["dnf_rate_pct"] = totals["dnfs"] * 100 / totals["entries"]

    failures = race_results[race_results["is_dnf"].fillna(False)]
    if failures.empty:
        totals["top_cause"] = "No DNF"
    else:
        cause_counts = (
            failures.groupby(
                ["circuit_name", "status_group"], as_index=False, observed=True
            )
            .size()
            .sort_values(
                ["circuit_name", "size", "status_group"],
                ascending=[True, False, True],
            )
        )
        top_causes = cause_counts.drop_duplicates("circuit_name").rename(
            columns={"status_group": "top_cause"}
        )[["circuit_name", "top_cause"]]
        totals = totals.merge(top_causes, on="circuit_name", how="left")
        totals["top_cause"] = totals["top_cause"].fillna("No DNF")

    return totals.sort_values(["dnf_rate_pct", "entries"], ascending=False)


def tyre_weather_strategy(pit_stops: pd.DataFrame) -> pd.DataFrame:
    known = pit_stops[
        pit_stops["compound"].notna()
        & pit_stops["track_condition"].notna()
        & pit_stops["track_temp_band"].notna()
        & pit_stops["stint_length_laps"].notna()
        & pit_stops["compound"].astype(str).str.upper().ne("UNKNOWN")
        & pit_stops["track_condition"].astype(str).str.upper().ne("UNKNOWN")
        & pit_stops["track_temp_band"].astype(str).str.upper().ne("UNKNOWN")
    ]
    summary = known.groupby(
        ["track_temp_band", "track_condition", "compound"],
        as_index=False,
        observed=True,
    ).agg(
        avg_stint_laps=("stint_length_laps", "mean"),
        pit_stops=("pit_stop_key", "size"),
        races=("race_key", "nunique"),
    )
    summary["pit_stops_per_race"] = summary["pit_stops"] / summary["races"]
    return summary.sort_values(
        ["track_temp_band", "pit_stops_per_race"], ascending=[True, False]
    )


def _strategy_finish_rows(
    race_results: pd.DataFrame, pit_stops: pd.DataFrame
) -> pd.DataFrame:
    if race_results.empty or pit_stops.empty:
        return pd.DataFrame()

    stop_counts = pit_stops.groupby(
        ["race_key", "driver_key"], as_index=False, observed=True
    ).agg(pit_stops=("pit_stop_key", "size"))
    finishes = race_results[
        ["race_key", "driver_key", "circuit_name", "finish_position"]
    ].dropna(subset=["finish_position"])
    joined = finishes.merge(stop_counts, on=["race_key", "driver_key"], how="inner")
    joined["strategy"] = joined["pit_stops"].map(
        lambda value: (
            "1 stop" if value == 1 else "2 stops" if value == 2 else "3+ stops"
        )
    )
    return joined


def driver_positions_gained(race_results: pd.DataFrame) -> pd.DataFrame:
    valid = race_results[race_results["positions_gained"].notna()]
    return (
        valid.groupby("driver_name", as_index=False, observed=True)
        .agg(
            avg_positions_gained=("positions_gained", "mean"),
            race_entries=("race_result_key", "size"),
        )
        .sort_values(["avg_positions_gained", "race_entries"], ascending=False)
    )


def strategy_finish_comparison(
    race_results: pd.DataFrame, pit_stops: pd.DataFrame
) -> pd.DataFrame:
    """Compare finishing position for one-, two-, and three-plus-stop strategies."""
    if race_results.empty or pit_stops.empty:
        return pd.DataFrame(columns=["strategy", "avg_finish_position", "entries"])

    joined = _strategy_finish_rows(race_results, pit_stops)
    summary = joined.groupby("strategy", as_index=False, observed=True).agg(
        avg_finish_position=("finish_position", "mean"),
        entries=("race_key", "size"),
    )
    order = {"1 stop": 1, "2 stops": 2, "3+ stops": 3}
    summary["sort_order"] = summary["strategy"].map(order)
    return summary.sort_values("sort_order").drop(columns="sort_order")


def strategy_finish_by_circuit(
    race_results: pd.DataFrame, pit_stops: pd.DataFrame
) -> pd.DataFrame:
    """Compare pit strategies within each circuit instead of pooling circuits."""
    joined = _strategy_finish_rows(race_results, pit_stops)
    if joined.empty:
        return pd.DataFrame(
            columns=["circuit_name", "strategy", "avg_finish_position", "entries"]
        )
    return (
        joined.groupby(["circuit_name", "strategy"], as_index=False, observed=True)
        .agg(
            avg_finish_position=("finish_position", "mean"),
            entries=("race_key", "size"),
        )
        .sort_values(["circuit_name", "strategy"])
    )


def build_insights(race_results: pd.DataFrame, pit_stops: pd.DataFrame) -> list[str]:
    """Generate evidence-backed insights and action prompts for the active filters."""
    insights: list[str] = []

    points = team_points_by_season(race_results)
    if not points.empty:
        team_totals = points.groupby("constructor_name", as_index=False)["points"].sum()
        leader = team_totals.loc[team_totals["points"].idxmax()]
        insights.append(
            f"{leader['constructor_name']} ทำคะแนนรวมสูงสุด {leader['points']:,.1f} คะแนน "
            "ในช่วงที่เลือก — ใช้เป็น benchmark เปรียบเทียบความสม่ำเสมอของทีมอื่น"
        )

    pit_trend = pit_time_by_team_season(pit_stops)
    valid_pits = pit_stops[pit_stops["is_valid_pitstop"].fillna(False)]
    if not pit_trend.empty and not valid_pits.empty:
        team_pits = valid_pits.groupby(
            "constructor_name", as_index=False, observed=True
        ).agg(
            avg_pit_sec=("pit_duration_sec", "mean"),
            valid_stops=("pit_stop_key", "size"),
        )
        eligible_pits = team_pits[team_pits["valid_stops"] >= 5]
        if not eligible_pits.empty:
            fastest = eligible_pits.loc[eligible_pits["avg_pit_sec"].idxmin()]
            insights.append(
                f"{fastest['constructor_name']} มีเวลาเข้าพิทเฉลี่ยต่ำสุด "
                f"{fastest['avg_pit_sec']:.2f} วินาที — "
                "ควรศึกษากระบวนการทีมช่างเป็นแนวทางลดเวลาพิท"
            )

    circuits = dnf_by_circuit(race_results)
    eligible_circuits = circuits[circuits["entries"] >= 10]
    if not eligible_circuits.empty:
        risky = eligible_circuits.iloc[0]
        insights.append(
            f"{risky['circuit_name']} มี DNF Rate สูงสุดในกลุ่มที่มีอย่างน้อย 10 entries "
            f"({risky['dnf_rate_pct']:.1f}%, สาเหตุหลัก: {risky['top_cause']}) — "
            "ควรเพิ่มแผนบริหารความเสี่ยงเฉพาะสนาม"
        )

    drivers = driver_positions_gained(race_results)
    eligible_drivers = drivers[drivers["race_entries"] >= 5]
    if not eligible_drivers.empty:
        mover = eligible_drivers.iloc[0]
        insights.append(
            f"{mover['driver_name']} ไต่อันดับเฉลี่ยดีที่สุด "
            f"{mover['avg_positions_gained']:.2f} ตำแหน่งต่อการแข่งขัน — "
            "ควรวิเคราะห์รูปแบบการออกตัวและการแซงเพิ่มเติม"
        )

    tyre = tyre_weather_strategy(pit_stops)
    eligible_tyre = tyre[tyre["pit_stops"] >= 5]
    if not eligible_tyre.empty:
        durable = eligible_tyre.loc[eligible_tyre["avg_stint_laps"].idxmax()]
        insights.append(
            f"ยาง {durable['compound']} ที่อุณหภูมิแทร็กระดับ "
            f"{durable['track_temp_band']} และสภาพ {durable['track_condition']} "
            f"มี stint เฉลี่ยยาวสุด {durable['avg_stint_laps']:.1f} รอบ — "
            "ใช้เป็นจุดตั้งต้นวางแผนช่วงเข้าพิท โดยตรวจร่วมกับสนามและอุณหภูมิ"
        )

    strategies = strategy_finish_comparison(race_results, pit_stops)
    eligible_strategies = strategies[strategies["entries"] >= 5]
    if not eligible_strategies.empty:
        best = eligible_strategies.loc[
            eligible_strategies["avg_finish_position"].idxmin()
        ]
        insights.append(
            f"กลยุทธ์ {best['strategy']} มีอันดับเข้าเส้นชัยเฉลี่ยดีที่สุด "
            f"({best['avg_finish_position']:.2f}) ในช่วงที่เลือก — "
            "ควรใช้เป็นสมมติฐาน ไม่ใช่ข้อสรุปเชิงเหตุผล เพราะผลยังขึ้นกับรถและสนาม"
        )

    fallback_insights = [
        (
            f"ช่วงที่เลือกมี {len(race_results):,} race entries — "
            "ควรแสดงขนาดตัวอย่างร่วมกับอัตราหรือค่าเฉลี่ยทุกครั้ง"
        ),
        (
            f"ช่วงที่เลือกมี {len(pit_stops):,} pit-stop records — "
            "หากตัวอย่างน้อยควรขยายช่วงปี ก่อนเปรียบเทียบประสิทธิภาพทีมช่าง"
        ),
        (
            "ผลทั้งหมดเป็นความสัมพันธ์เชิงพรรณนา — ควรควบคุมความต่างของรถ สนาม "
            "และฤดูกาลก่อนสรุปเชิงเหตุและผล"
        ),
        (
            "ข้อมูลยางและอากาศละเอียดครอบคลุมหลักในปี 2023–2024 — "
            "ควรจำกัดข้อเสนอแนะด้านกลยุทธ์ยางให้อยู่ในช่วงที่มีข้อมูล"
        ),
        (
            "ควรเปรียบเทียบผลหลังใช้ Filter กับภาพรวมโดยไม่กรอง "
            "เพื่อป้องกันการสรุปจากกลุ่มย่อยที่ผิดไปจากแนวโน้มหลัก"
        ),
    ]
    for fallback in fallback_insights:
        if len(insights) >= 5:
            break
        insights.append(fallback)

    return insights
