"""Integration tests for source-to-warehouse ETL lineage."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "02_ETL" / "03_transform_load.py"


def load_etl_module():
    spec = importlib.util.spec_from_file_location("transform_load", MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ergast_races_enrich_race_dimension() -> None:
    etl = load_etl_module()
    sources = etl.load_sources(2000, 2024)

    openf1_race_map = etl.build_openf1_race_map(sources)
    ergast_race_map = etl.build_ergast_race_map(sources)
    dimensions, _ = etl.build_dimensions(
        sources, openf1_race_map, ergast_race_map
    )

    races = dimensions["dim_race"]
    verified = races[races["ergast_verified"]]

    assert len(verified) == 46
    assert verified["race_key"].is_unique
    assert verified["ergast_race_url"].notna().all()


def test_ergast_standings_become_snapshot_facts() -> None:
    etl = load_etl_module()
    sources = etl.load_sources(2000, 2024)
    openf1_race_map = etl.build_openf1_race_map(sources)
    ergast_race_map = etl.build_ergast_race_map(sources)
    dimensions, _ = etl.build_dimensions(
        sources, openf1_race_map, ergast_race_map
    )

    facts = etl.build_standing_facts(sources, dimensions)
    drivers = facts["fact_driver_standing_snapshot"]
    constructors = facts["fact_constructor_standing_snapshot"]

    assert len(drivers) == 981
    assert len(constructors) == 460
    assert not drivers.duplicated(["race_key", "driver_key"]).any()
    assert not constructors.duplicated(["race_key", "constructor_key"]).any()
    assert drivers[["date_key", "race_key", "driver_key"]].notna().all().all()
    assert constructors[["date_key", "race_key", "constructor_key"]].notna().all().all()

    driver_final = (
        drivers.merge(
            dimensions["dim_race"][["race_key", "season_year", "round_no"]],
            on="race_key",
            validate="many_to_one",
        )
        .merge(
            dimensions["dim_driver"][["driver_key", "driver_ref"]],
            on="driver_key",
            validate="many_to_one",
        )
        .query("season_year == 2024 and round_no == 24 and driver_ref == 'max_verstappen'")
        .iloc[0]
    )
    assert driver_final["championship_position"] == 1
    assert driver_final["championship_points"] == 437


def test_ergast_standings_respect_requested_year_scope() -> None:
    etl = load_etl_module()
    sources = etl.load_sources(2023, 2023)
    openf1_race_map = etl.build_openf1_race_map(sources)
    ergast_race_map = etl.build_ergast_race_map(sources)
    dimensions, _ = etl.build_dimensions(
        sources, openf1_race_map, ergast_race_map
    )

    facts = etl.build_standing_facts(sources, dimensions)

    assert len(facts["fact_driver_standing_snapshot"]) == 462
    assert len(facts["fact_constructor_standing_snapshot"]) == 220


def test_openf1_pit_stops_reconcile_without_changing_fact_grain() -> None:
    etl = load_etl_module()
    sources = etl.load_sources(2000, 2024)
    openf1_race_map = etl.build_openf1_race_map(sources)
    ergast_race_map = etl.build_ergast_race_map(sources)
    dimensions, weather_by_session = etl.build_dimensions(
        sources, openf1_race_map, ergast_race_map
    )

    facts = etl.build_facts(
        sources, dimensions, openf1_race_map, weather_by_session
    )
    pits = facts["fact_pit_stop"]

    assert len(pits) == 11_371
    assert pits["pit_stop_key"].is_unique
    assert pits["openf1_pit_duration_sec"].notna().sum() == 1_472
    assert pits["is_openf1_verified"].sum() == 1_472
    assert pits.loc[
        pits["is_openf1_verified"], "pit_duration_delta_ms"
    ].abs().max() <= 100
    assert pits.loc[
        pits["openf1_pit_duration_sec"].isna(), "pit_duration_ms"
    ].notna().all()


def test_openf1_pit_duration_falls_back_to_lane_duration() -> None:
    etl = load_etl_module()
    frame = pd.DataFrame(
        {
            "pit_duration": ["24.125", None, "invalid"],
            "lane_duration": [24.125, 25.25, 26.375],
            "stop_duration": [3.1, 3.2, 3.3],
        }
    )

    actual = etl.openf1_pit_lane_duration(frame)

    assert actual.tolist() == [24.125, 25.25, 26.375]


def test_openf1_stationary_stop_duration_is_not_used_as_pit_lane_time() -> None:
    etl = load_etl_module()
    frame = pd.DataFrame({"stop_duration": [3.1, 3.2]})

    with pytest.raises(ValueError, match="pit_duration nor lane_duration"):
        etl.openf1_pit_lane_duration(frame)


def test_status_grouping_keeps_common_mechanical_failures_out_of_other() -> None:
    etl = load_etl_module()

    for status in [
        "Tyre",
        "Steering",
        "Electronics",
        "Exhaust",
        "Rear wing",
        "Battery",
        "ERS",
        "Front wing",
        "Pneumatics",
        "Undertray",
        "Vibrations",
        "Technical",
    ]:
        group, is_finished, is_mechanical = etl.status_attributes(status)
        assert group == "Mechanical"
        assert not is_finished
        assert is_mechanical


def test_non_start_statuses_are_not_race_dnfs() -> None:
    etl = load_etl_module()

    assert not etl.is_race_dnf("Did not qualify", "Other")
    assert not etl.is_race_dnf("Withdrew", "Other")
    assert etl.is_race_dnf("Engine", "Mechanical")


def test_constructor_era_sequence_is_ordered_within_lineage() -> None:
    etl = load_etl_module()
    sources = etl.load_sources(2000, 2024)
    openf1_race_map = etl.build_openf1_race_map(sources)
    ergast_race_map = etl.build_ergast_race_map(sources)
    dimensions, _ = etl.build_dimensions(
        sources, openf1_race_map, ergast_race_map
    )

    junior_team = (
        dimensions["dim_constructor"]
        .query("team_lineage_name == 'Red Bull Junior Team'")
        .sort_values("era_start_year")
    )

    assert junior_team["constructor_name"].tolist() == [
        "Minardi",
        "Toro Rosso",
        "AlphaTauri",
        "RB F1 Team",
    ]
    assert junior_team["era_seq"].tolist() == [1, 2, 3, 4]


def test_summary_path_follows_database_argument(tmp_path: Path) -> None:
    etl = load_etl_module()
    custom_db = tmp_path / "custom.duckdb"

    assert etl.summary_path_for_database(custom_db) == tmp_path / "etl_run_summary.json"
