"""Focused tests for dashboard metrics and filtering."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import duckdb
import pandas as pd
from dashboard_queries import (
    apply_filters,
    build_insights,
    calculate_kpis,
    dnf_by_circuit,
    filter_standing_progression,
    load_dashboard_data,
    strategy_finish_by_circuit,
    strategy_finish_comparison,
)


class DashboardDataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.races = pd.DataFrame(
            {
                "race_result_key": [1, 2, 3, 4],
                "race_key": [10, 10, 11, 11],
                "driver_key": [100, 101, 100, 101],
                "season_year": [2023, 2023, 2024, 2024],
                "constructor_name": ["A", "B", "A", "B"],
                "driver_name": ["One", "Two", "One", "Two"],
                "circuit_name": ["X", "X", "Y", "Y"],
                "points": [25.0, 18.0, 15.0, 12.0],
                "finish_position": [1, 2, 3, 4],
                "positions_gained": [1.0, -1.0, 2.0, 0.0],
                "is_dnf": [False, True, False, True],
                "status_group": ["Finished", "Mechanical", "Finished", "Collision"],
            }
        )
        self.pits = pd.DataFrame(
            {
                "pit_stop_key": [1, 2, 3, 4, 5],
                "race_key": [10, 10, 10, 11, 11],
                "driver_key": [100, 101, 101, 100, 101],
                "season_year": [2023, 2023, 2023, 2024, 2024],
                "constructor_name": ["A", "B", "B", "A", "B"],
                "driver_name": ["One", "Two", "Two", "One", "Two"],
                "circuit_name": ["X", "X", "X", "Y", "Y"],
                "pit_duration_sec": [20.0, 21.0, 80.0, 19.0, 22.0],
                "is_valid_pitstop": [True, True, False, True, True],
                "compound": ["MEDIUM"] * 5,
                "track_condition": ["DRY"] * 5,
                "track_temp_band": ["HOT"] * 5,
                "stint_length_laps": [20, 22, 21, 25, 23],
            }
        )

    def test_filters_apply_across_global_dimensions(self) -> None:
        filtered = apply_filters(
            self.races,
            (2024, 2024),
            constructors=["A"],
            drivers=["One"],
            circuits=["Y"],
        )
        self.assertEqual(filtered["race_result_key"].tolist(), [3])

    def test_dashboard_queries_is_the_deployable_import_boundary(self) -> None:
        """Catch a deployment mixing app.py with an obsolete query module."""
        self.assertTrue(callable(filter_standing_progression))
        self.assertFalse(Path(__file__).with_name("dashboard_data.py").exists())

    def test_kpis_use_valid_pit_stops_only(self) -> None:
        kpis = calculate_kpis(self.races, self.pits)
        self.assertEqual(kpis["total_points"], 70.0)
        self.assertEqual(kpis["dnf_rate_pct"], 50.0)
        avg_valid_pit = kpis["avg_valid_pit_sec"]
        self.assertIsNotNone(avg_valid_pit)
        assert avg_valid_pit is not None
        self.assertAlmostEqual(avg_valid_pit, 20.5)
        self.assertEqual(kpis["valid_pit_stops"], 4)

    def test_dnf_summary_includes_rate_and_main_cause(self) -> None:
        summary = dnf_by_circuit(self.races).set_index("circuit_name")
        self.assertEqual(summary.loc["X", "dnf_rate_pct"], 50.0)
        self.assertEqual(summary.loc["X", "top_cause"], "Mechanical")
        self.assertEqual(summary.loc["Y", "top_cause"], "Collision")

    def test_strategy_comparison_counts_stops_per_driver_and_race(self) -> None:
        summary = strategy_finish_comparison(self.races, self.pits).set_index(
            "strategy"
        )
        self.assertEqual(summary.loc["1 stop", "entries"], 3)
        self.assertEqual(summary.loc["2 stops", "entries"], 1)
        self.assertEqual(summary.loc["2 stops", "avg_finish_position"], 2.0)

        by_circuit = strategy_finish_by_circuit(self.races, self.pits)
        self.assertEqual(set(by_circuit["circuit_name"]), {"X", "Y"})

    def test_insights_always_meet_assignment_minimum(self) -> None:
        insights = build_insights(self.races.iloc[:1], self.pits.iloc[:1])
        self.assertGreaterEqual(len(insights), 5)

    def test_standing_progression_filters_without_summing_snapshots(self) -> None:
        standings = pd.DataFrame(
            {
                "season_year": [2024, 2024, 2024, 2024],
                "round_no": [1, 2, 1, 2],
                "driver_name": ["One", "One", "Two", "Two"],
                "championship_position": [2, 1, 1, 2],
                "championship_points": [18.0, 43.0, 25.0, 37.0],
                "championship_wins": [0, 1, 1, 1],
            }
        )
        result = filter_standing_progression(standings, "Driver", 2024, ["One"])
        self.assertEqual(result["round_no"].tolist(), [1, 2])
        self.assertEqual(result["championship_points"].tolist(), [18.0, 43.0])
        self.assertNotIn("points_sum", result.columns)

    def test_standing_progression_rejects_unknown_entity_type(self) -> None:
        with self.assertRaises(ValueError):
            filter_standing_progression(pd.DataFrame(), "Team", 2024)

    def test_loader_queries_current_warehouse_schema(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        ddl = (project_root / "03_Data_Warehouse" / "create_tables.sql").read_text(
            encoding="utf-8"
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "dashboard_fixture.duckdb"
            connection = duckdb.connect(str(database))
            try:
                connection.execute(ddl)
                connection.execute("INSERT INTO dim_date (date_key) VALUES (20240302)")
                connection.execute(
                    "INSERT INTO dim_driver (driver_key, full_name) VALUES (1, 'Driver One')"
                )
                connection.execute(
                    "INSERT INTO dim_constructor "
                    "(constructor_key, constructor_name, team_lineage_name) "
                    "VALUES (1, 'Team One', 'Team One')"
                )
                connection.execute(
                    "INSERT INTO dim_circuit (circuit_key, circuit_name, country) "
                    "VALUES (1, 'Circuit One', 'Country One')"
                )
                connection.execute(
                    "INSERT INTO dim_race "
                    "(race_key, season_year, round_no, race_name) "
                    "VALUES (1, 2024, 1, 'Race One')"
                )
                connection.execute(
                    "INSERT INTO dim_status (status_key, status_group) "
                    "VALUES (1, 'Finished')"
                )
                connection.execute(
                    "INSERT INTO dim_tyre (tyre_key, compound, compound_group) "
                    "VALUES (1, 'MEDIUM', 'SLICK')"
                )
                connection.execute(
                    "INSERT INTO dim_weather "
                    "(weather_key, track_condition, air_temp_band, track_temp_band, "
                    "is_rain_affected) VALUES (1, 'DRY', 'WARM', 'HOT', FALSE)"
                )
                connection.execute(
                    "INSERT INTO fact_race_result "
                    "(race_result_key, date_key, race_key, driver_key, constructor_key, "
                    "circuit_key, status_key, weather_key, points, grid_position, "
                    "finish_position, positions_gained, laps_completed, "
                    "fastest_lap_speed_kph, is_win, is_podium, is_dnf) "
                    "VALUES (1, 20240302, 1, 1, 1, 1, 1, 1, 25, 2, 1, 1, 57, "
                    "210.5, TRUE, TRUE, FALSE)"
                )
                connection.execute(
                    "INSERT INTO fact_pit_stop "
                    "(pit_stop_key, date_key, race_key, driver_key, constructor_key, "
                    "circuit_key, tyre_key, weather_key, stop_number, lap_number, "
                    "pit_duration_sec, is_valid_pitstop, tyre_age_at_start_laps, "
                    "stint_length_laps, race_progress_pct) "
                    "VALUES (1, 20240302, 1, 1, 1, 1, 1, 1, 1, 20, 21.5, TRUE, 0, 20, 35.1)"
                )
                connection.execute(
                    "INSERT INTO fact_driver_standing_snapshot "
                    "(driver_standing_snapshot_key, date_key, race_key, driver_key, "
                    "championship_position, championship_points, championship_wins) "
                    "VALUES (1, 20240302, 1, 1, 1, 25, 1)"
                )
                connection.execute(
                    "INSERT INTO fact_constructor_standing_snapshot "
                    "(constructor_standing_snapshot_key, date_key, race_key, constructor_key, "
                    "championship_position, championship_points, championship_wins) "
                    "VALUES (1, 20240302, 1, 1, 1, 25, 1)"
                )
            finally:
                connection.close()

            race_rows, pit_rows, driver_rows, constructor_rows = load_dashboard_data(database)
            self.assertEqual(race_rows.loc[0, "constructor_name"], "Team One")
            self.assertEqual(race_rows.loc[0, "points"], 25.0)
            self.assertEqual(pit_rows.loc[0, "compound"], "MEDIUM")
            self.assertEqual(pit_rows.loc[0, "pit_duration_sec"], 21.5)
            self.assertEqual(driver_rows.loc[0, "driver_name"], "Driver One")
            self.assertEqual(driver_rows.loc[0, "championship_points"], 25.0)
            self.assertEqual(constructor_rows.loc[0, "constructor_name"], "Team One")
            self.assertEqual(constructor_rows.loc[0, "source_name"], "Ergast API")


if __name__ == "__main__":
    unittest.main()
