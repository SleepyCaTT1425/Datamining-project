"""Validate the loaded Formula 1 DuckDB warehouse and write a Markdown report."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb


sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = ROOT / "03_Data_Warehouse"
DEFAULT_DB = WAREHOUSE / "f1_dw.duckdb"
DEFAULT_REPORT = WAREHOUSE / "validation_report.md"

EXPECTED_TABLES = {
    "dim_date": "date_key", "dim_driver": "driver_key", "dim_constructor": "constructor_key",
    "dim_circuit": "circuit_key", "dim_race": "race_key", "dim_status": "status_key",
    "dim_tyre": "tyre_key", "dim_weather": "weather_key",
    "fact_race_result": "race_result_key", "fact_pit_stop": "pit_stop_key",
    "fact_driver_standing_snapshot": "driver_standing_snapshot_key",
    "fact_constructor_standing_snapshot": "constructor_standing_snapshot_key",
}

FOREIGN_KEYS = [
    ("fact_race_result", "date_key", "dim_date", "date_key"),
    ("fact_race_result", "race_key", "dim_race", "race_key"),
    ("fact_race_result", "driver_key", "dim_driver", "driver_key"),
    ("fact_race_result", "constructor_key", "dim_constructor", "constructor_key"),
    ("fact_race_result", "circuit_key", "dim_circuit", "circuit_key"),
    ("fact_race_result", "status_key", "dim_status", "status_key"),
    ("fact_race_result", "weather_key", "dim_weather", "weather_key"),
    ("fact_pit_stop", "date_key", "dim_date", "date_key"),
    ("fact_pit_stop", "race_key", "dim_race", "race_key"),
    ("fact_pit_stop", "driver_key", "dim_driver", "driver_key"),
    ("fact_pit_stop", "constructor_key", "dim_constructor", "constructor_key"),
    ("fact_pit_stop", "circuit_key", "dim_circuit", "circuit_key"),
    ("fact_pit_stop", "tyre_key", "dim_tyre", "tyre_key"),
    ("fact_pit_stop", "weather_key", "dim_weather", "weather_key"),
    ("fact_driver_standing_snapshot", "date_key", "dim_date", "date_key"),
    ("fact_driver_standing_snapshot", "race_key", "dim_race", "race_key"),
    ("fact_driver_standing_snapshot", "driver_key", "dim_driver", "driver_key"),
    ("fact_constructor_standing_snapshot", "date_key", "dim_date", "date_key"),
    ("fact_constructor_standing_snapshot", "race_key", "dim_race", "race_key"),
    ("fact_constructor_standing_snapshot", "constructor_key", "dim_constructor", "constructor_key"),
]


def scalar(connection, query: str):
    return connection.execute(query).fetchone()[0]


def summary_path_for_database(database_path: Path) -> Path:
    return database_path.with_name("etl_run_summary.json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate Formula 1 DuckDB warehouse")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    if not args.db.exists():
        parser.error(f"Database not found: {args.db}")

    summary_path = summary_path_for_database(args.db)
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
    checks: list[dict] = []

    def check(name: str, actual, expected, detail: str = ""):
        passed = actual == expected
        checks.append({"name": name, "passed": passed, "actual": actual, "expected": expected, "detail": detail})
        return passed

    with duckdb.connect(str(args.db), read_only=True) as connection:
        tables = {row[0] for row in connection.execute("SHOW TABLES").fetchall()}
        check("Expected table set", sorted(tables), sorted(EXPECTED_TABLES), "4 facts + 8 dimensions")

        row_counts = {}
        for table, primary_key in EXPECTED_TABLES.items():
            if table not in tables:
                continue
            count = scalar(connection, f"SELECT COUNT(*) FROM {table}")
            row_counts[table] = count
            check(f"{table} not empty", count > 0, True)
            duplicates = scalar(connection, f"SELECT COUNT(*) - COUNT(DISTINCT {primary_key}) FROM {table}")
            check(f"{table}.{primary_key} unique", duplicates, 0)
            null_keys = scalar(connection, f"SELECT COUNT(*) FROM {table} WHERE {primary_key} IS NULL")
            check(f"{table}.{primary_key} not null", null_keys, 0)

        for child, child_key, parent, parent_key in FOREIGN_KEYS:
            if child not in tables or parent not in tables:
                continue
            orphan_count = scalar(connection, f"""
                SELECT COUNT(*)
                FROM {child} c
                LEFT JOIN {parent} p ON c.{child_key} = p.{parent_key}
                WHERE p.{parent_key} IS NULL
            """)
            check(f"FK {child}.{child_key} -> {parent}.{parent_key}", orphan_count, 0)

        if "fact_race_result" in tables:
            expected = summary.get("source_rows", {}).get("results_scope")
            if expected is not None:
                check("Race fact row count matches scoped source", row_counts["fact_race_result"], expected)
            formula_errors = scalar(connection, """
                SELECT COUNT(*) FROM fact_race_result
                WHERE positions_gained IS NOT NULL
                  AND positions_gained <> grid_position - finish_position
            """)
            check("positions_gained formula", formula_errors, 0)
            win_errors = scalar(connection, """
                SELECT COUNT(*) FROM fact_race_result
                WHERE is_win <> (finish_position = 1)
            """)
            check("is_win formula", win_errors, 0)
            podium_errors = scalar(connection, """
                SELECT COUNT(*) FROM fact_race_result
                WHERE is_podium <> COALESCE(finish_position BETWEEN 1 AND 3, FALSE)
            """)
            check("is_podium formula", podium_errors, 0)
            negative_gaps = scalar(connection, "SELECT COUNT(*) FROM fact_race_result WHERE gap_to_winner_ms < 0")
            check("No negative winner gaps", negative_gaps, 0)
            duplicate_results = scalar(connection, "SELECT COUNT(*) - COUNT(DISTINCT result_id) FROM fact_race_result")
            check("Race-result business identifier unique", duplicate_results, 0)
            expected_points = summary.get("source_metrics", {}).get("total_points")
            if expected_points is not None:
                actual_points = float(scalar(connection, "SELECT COALESCE(SUM(points), 0) FROM fact_race_result"))
                check("Total points preserved", actual_points, expected_points)

        if "fact_pit_stop" in tables:
            expected = summary.get("source_rows", {}).get("pit_scope")
            if expected is not None:
                check("Pit fact row count matches scoped source", row_counts["fact_pit_stop"], expected)
            duration_errors = scalar(connection, """
                SELECT COUNT(*) FROM fact_pit_stop
                WHERE ABS(pit_duration_sec * 1000 - pit_duration_ms) > 0.5
            """)
            check("Pit duration unit conversion", duration_errors, 0)
            flag_errors = scalar(connection, """
                SELECT COUNT(*) FROM fact_pit_stop
                WHERE is_valid_pitstop <> (pit_duration_sec BETWEEN 15 AND 60)
            """)
            check("Valid pit-stop flag", flag_errors, 0)
            progress_errors = scalar(connection, """
                SELECT COUNT(*) FROM fact_pit_stop
                WHERE race_progress_pct < 0 OR race_progress_pct > 100
            """)
            check("Race progress range", progress_errors, 0)
            duplicate_pits = scalar(connection, """
                SELECT COUNT(*) FROM (
                    SELECT race_key, driver_key, stop_number
                    FROM fact_pit_stop
                    GROUP BY ALL HAVING COUNT(*) > 1
                )
            """)
            check("Pit-stop business grain unique", duplicate_pits, 0)
            expected_pit_ms = summary.get("source_metrics", {}).get("total_pit_duration_ms")
            if expected_pit_ms is not None:
                actual_pit_ms = int(scalar(connection, "SELECT COALESCE(SUM(pit_duration_ms), 0) FROM fact_pit_stop"))
                check("Total pit duration preserved", actual_pit_ms, expected_pit_ms)
            expected_openf1_pits = summary.get("openf1_pit_stops_matched")
            matched_openf1_pits = scalar(connection, """
                SELECT COUNT(*) FROM fact_pit_stop
                WHERE openf1_pit_duration_sec IS NOT NULL
            """)
            if expected_openf1_pits is not None:
                check(
                    "OpenF1 pit-stop match coverage",
                    matched_openf1_pits,
                    expected_openf1_pits,
                )
            staged_openf1_pits = summary.get("source_rows", {}).get("openf1_pit_stops")
            if staged_openf1_pits:
                match_rate = matched_openf1_pits / staged_openf1_pits
                check(
                    "OpenF1 pit-stop source used (>=99% matched)",
                    match_rate >= 0.99,
                    True,
                    f"{matched_openf1_pits:,}/{staged_openf1_pits:,} = {match_rate:.2%}",
                )
            delta_errors = scalar(connection, """
                SELECT COUNT(*) FROM fact_pit_stop
                WHERE openf1_pit_duration_sec IS NOT NULL
                  AND pit_duration_delta_ms IS DISTINCT FROM
                      ROUND(openf1_pit_duration_sec * 1000 - pit_duration_ms)
            """)
            check("OpenF1 pit-stop delta formula", delta_errors, 0)
            verification_flag_errors = scalar(connection, """
                SELECT COUNT(*) FROM fact_pit_stop
                WHERE is_openf1_verified IS DISTINCT FROM
                    (openf1_pit_duration_sec IS NOT NULL
                     AND pit_duration_delta_ms IS NOT NULL
                     AND ABS(pit_duration_delta_ms) <= 100)
            """)
            check("OpenF1 pit-stop verification flag", verification_flag_errors, 0)
            duration_disagreements = scalar(connection, """
                SELECT COUNT(*) FROM fact_pit_stop
                WHERE openf1_pit_duration_sec IS NOT NULL
                  AND ABS(pit_duration_delta_ms) > 100
            """)
            check("OpenF1 matched pit durations agree within 100 ms", duration_disagreements, 0)

        if "fact_driver_standing_snapshot" in tables:
            expected = summary.get("source_rows", {}).get("ergast_driver_standings")
            if expected is not None:
                check("Driver-standing fact row count matches Ergast staging", row_counts["fact_driver_standing_snapshot"], expected)
            duplicate_driver_snapshots = scalar(connection, """
                SELECT COUNT(*) FROM (
                    SELECT race_key, driver_key
                    FROM fact_driver_standing_snapshot
                    GROUP BY ALL HAVING COUNT(*) > 1
                )
            """)
            check("Driver-standing snapshot grain unique", duplicate_driver_snapshots, 0)
            invalid_driver_standings = scalar(connection, """
                SELECT COUNT(*) FROM fact_driver_standing_snapshot
                WHERE championship_position < 1 OR championship_points < 0 OR championship_wins < 0
            """)
            check("Driver-standing measures valid", invalid_driver_standings, 0)

        if "fact_constructor_standing_snapshot" in tables:
            expected = summary.get("source_rows", {}).get("ergast_constructor_standings")
            if expected is not None:
                check("Constructor-standing fact row count matches Ergast staging", row_counts["fact_constructor_standing_snapshot"], expected)
            duplicate_constructor_snapshots = scalar(connection, """
                SELECT COUNT(*) FROM (
                    SELECT race_key, constructor_key
                    FROM fact_constructor_standing_snapshot
                    GROUP BY ALL HAVING COUNT(*) > 1
                )
            """)
            check("Constructor-standing snapshot grain unique", duplicate_constructor_snapshots, 0)
            invalid_constructor_standings = scalar(connection, """
                SELECT COUNT(*) FROM fact_constructor_standing_snapshot
                WHERE championship_position < 1 OR championship_points < 0 OR championship_wins < 0
            """)
            check("Constructor-standing measures valid", invalid_constructor_standings, 0)

        openf1_matches = scalar(connection, "SELECT COUNT(*) FROM dim_race WHERE openf1_session_key IS NOT NULL") if "dim_race" in tables else 0
        known_tyre_rows = scalar(connection, "SELECT COUNT(*) FROM fact_pit_stop WHERE tyre_key <> -1") if "fact_pit_stop" in tables else 0
        openf1_pit_matches = scalar(connection, "SELECT COUNT(*) FROM fact_pit_stop WHERE openf1_pit_duration_sec IS NOT NULL") if "fact_pit_stop" in tables else 0
        openf1_pit_verified = scalar(connection, "SELECT COUNT(*) FROM fact_pit_stop WHERE is_openf1_verified") if "fact_pit_stop" in tables else 0
        ergast_verified = scalar(connection, "SELECT COUNT(*) FROM dim_race WHERE ergast_verified") if "dim_race" in tables else 0
        expected_ergast_verified = summary.get("ergast_races_verified")
        if expected_ergast_verified is not None:
            check("Ergast race verification coverage", ergast_verified, expected_ergast_verified)

    passed_count = sum(item["passed"] for item in checks)
    failed = [item for item in checks if not item["passed"]]
    lines = [
        "# Data Warehouse Validation Report", "",
        f"สร้างเมื่อ: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"Database: `{args.db.name}`", "",
        f"## สรุป: {'PASS' if not failed else 'FAIL'} — {passed_count}/{len(checks)} checks ผ่าน", "",
        "## จำนวนแถว", "", "| table | rows |", "|---|---:|",
    ]
    lines += [f"| {table} | {count:,} |" for table, count in row_counts.items()]
    lines += [
        "", "## Coverage", "",
        f"- Race sessions ที่เชื่อม OpenF1 ได้: **{openf1_matches:,}**",
        f"- Races ที่ตรวจตรงกับ Ergast/Jolpica API: **{ergast_verified:,}**",
        f"- Pit-stop rows ที่เชื่อม OpenF1 ได้: **{openf1_pit_matches:,}**",
        f"- Pit-stop rows ที่ระยะเวลาตรงกันภายใน 100 ms: **{openf1_pit_verified:,}**",
        f"- Pit-stop rows ที่เชื่อมชนิดยางได้: **{known_tyre_rows:,}**", "",
        "## Checks", "", "| result | check | actual | expected | detail |", "|---|---|---:|---:|---|",
    ]
    for item in checks:
        mark = "PASS" if item["passed"] else "FAIL"
        actual = str(item["actual"]).replace("|", "\\|")
        expected = str(item["expected"]).replace("|", "\\|")
        lines.append(f"| {mark} | {item['name']} | {actual} | {expected} | {item['detail']} |")
    if failed:
        lines += ["", "## Failures", ""]
        lines += [f"- {item['name']}: actual={item['actual']}, expected={item['expected']}" for item in failed]
    args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{'PASS' if not failed else 'FAIL'}: {passed_count}/{len(checks)} checks")
    print(f"Report: {args.report.relative_to(ROOT) if args.report.is_relative_to(ROOT) else args.report}")
    if failed:
        for item in failed:
            print(f"  X {item['name']}: actual={item['actual']} expected={item['expected']}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
