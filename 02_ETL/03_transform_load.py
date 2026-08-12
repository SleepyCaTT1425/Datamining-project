"""Clean, transform, integrate, and load the Formula 1 mini data warehouse.

Inputs:
  - 01_Raw_Data/*.csv
  - 02_ETL/staging/*.csv
Output:
  - 03_Data_Warehouse/f1_dw.duckdb
  - 03_Data_Warehouse/etl_run_summary.json

The database is rebuilt in a temporary file and atomically replaced. Re-running
the script therefore produces the same warehouse without duplicate rows.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import duckdb
import pandas as pd


sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "01_Raw_Data"
STAGE = ROOT / "02_ETL" / "staging"
WAREHOUSE = ROOT / "03_Data_Warehouse"
DDL_PATH = WAREHOUSE / "create_tables.sql"
DEFAULT_DB = WAREHOUSE / "f1_dw.duckdb"
SUMMARY_PATH = WAREHOUSE / "etl_run_summary.json"
NULL_TOKEN = r"\N"
SCOPE_FROM = 2000
SCOPE_TO = 2024


LINEAGES = {
    "sauber": "Sauber",
    "bmw_sauber": "Sauber",
    "alfa": "Sauber",
    "minardi": "Red Bull Junior Team",
    "toro_rosso": "Red Bull Junior Team",
    "alphatauri": "Red Bull Junior Team",
    "rb": "Red Bull Junior Team",
    "jordan": "Aston Martin",
    "mf1": "Aston Martin",
    "spyker_mf1": "Aston Martin",
    "spyker": "Aston Martin",
    "force_india": "Aston Martin",
    "racing_point": "Aston Martin",
    "aston_martin": "Aston Martin",
    "benetton": "Alpine",
    "renault": "Alpine",
    "lotus_f1": "Alpine",
    "alpine": "Alpine",
    "bar": "Mercedes",
    "honda": "Mercedes",
    "brawn": "Mercedes",
    "mercedes": "Mercedes",
    "jaguar": "Red Bull Racing",
    "red_bull": "Red Bull Racing",
    "virgin": "Manor",
    "marussia": "Manor",
    "manor": "Manor",
    "lotus_racing": "Caterham",
    "caterham": "Caterham",
}

CONTINENTS = {
    "Argentina": "South America", "Australia": "Oceania", "Austria": "Europe",
    "Azerbaijan": "Asia", "Bahrain": "Asia", "Belgium": "Europe", "Brazil": "South America",
    "Canada": "North America", "China": "Asia", "France": "Europe", "Germany": "Europe",
    "Hungary": "Europe", "India": "Asia", "Italy": "Europe", "Japan": "Asia",
    "Malaysia": "Asia", "Mexico": "North America", "Monaco": "Europe", "Morocco": "Africa",
    "Netherlands": "Europe", "Portugal": "Europe", "Qatar": "Asia", "Russia": "Europe",
    "Saudi Arabia": "Asia", "Singapore": "Asia", "South Africa": "Africa", "South Korea": "Asia",
    "Spain": "Europe", "Sweden": "Europe", "Switzerland": "Europe", "Turkey": "Asia",
    "UAE": "Asia", "UK": "Europe", "USA": "North America", "United States": "North America",
}

MECHANICAL_WORDS = {
    "engine", "gearbox", "transmission", "clutch", "hydraulics", "electrical",
    "radiator", "suspension", "brakes", "differential", "overheating", "mechanical",
    "fuel", "oil", "water", "power", "driveshaft", "wheel", "throttle", "turbo",
    "tyre", "steering", "electronics", "exhaust", "rear wing", "battery", "ers",
    "front wing", "pneumatics", "undertray", "vibrations", "technical", "drivetrain",
    "ignition", "alternator", "injection", "distributor", "cv joint", "spark plugs",
    "axle", "magneto", "supercharger", "brake duct", "cooling system", "track rod",
    "broken wing", "heat shield fire", "chassis", "halfshaft", "crankshaft", "stalled",
    "fire", "launch control", "driver seat", "seat",
}
ACCIDENT_WORDS = {"accident", "collision", "spun", "damage", "puncture", "debris"}
NON_START_STATUSES = {"did not qualify", "did not prequalify", "107% rule", "withdrew"}


def normalize_text(value):
    if pd.isna(value):
        return None
    return unicodedata.normalize("NFC", html.unescape(str(value))).strip()


def read_raw(name: str) -> pd.DataFrame:
    return pd.read_csv(RAW / name, na_values=[NULL_TOKEN], low_memory=False)


def read_stage(name: str) -> pd.DataFrame:
    path = STAGE / name
    if not path.exists():
        raise FileNotFoundError(f"Missing staging file: {path}")
    return pd.read_csv(path, low_memory=False)


def summary_path_for_database(database_path: Path) -> Path:
    return database_path.with_name("etl_run_summary.json")


def nullable_int(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").round().astype("Int64")


def openf1_pit_lane_duration(frame: pd.DataFrame) -> pd.Series:
    """Return total pit-lane time without mixing in stationary stop time."""
    duration_columns = [
        column
        for column in ["pit_duration", "lane_duration"]
        if column in frame.columns
    ]
    if not duration_columns:
        raise ValueError(
            "OpenF1 pit stops contain neither pit_duration nor lane_duration"
        )
    return (
        frame[duration_columns]
        .apply(pd.to_numeric, errors="coerce")
        .bfill(axis=1)
        .iloc[:, 0]
    )


def duration_to_ms(value):
    """Parse s.mmm, m:ss.mmm, or h:mm:ss.mmm into integer milliseconds."""
    if value is None or pd.isna(value):
        return pd.NA
    text_value = str(value).strip().lstrip("+")
    if not text_value:
        return pd.NA
    try:
        parts = [float(part) for part in text_value.split(":")]
    except ValueError:
        return pd.NA
    if len(parts) == 1:
        seconds = parts[0]
    elif len(parts) == 2:
        seconds = parts[0] * 60 + parts[1]
    elif len(parts) == 3:
        seconds = parts[0] * 3600 + parts[1] * 60 + parts[2]
    else:
        return pd.NA
    return int(round(seconds * 1000))


def temperature_band(value) -> str:
    if value is None or pd.isna(value):
        return "Unknown"
    if value < 20:
        return "Cool"
    if value <= 30:
        return "Mild"
    return "Hot"


def local_hour(date_start, gmt_offset) -> int | None:
    stamp = pd.to_datetime(date_start, utc=True, errors="coerce")
    if pd.isna(stamp):
        return None
    try:
        sign = -1 if str(gmt_offset).startswith("-") else 1
        hours, minutes, seconds = [int(x) for x in str(gmt_offset).lstrip("+-").split(":")]
        stamp += sign * timedelta(hours=hours, minutes=minutes, seconds=seconds)
    except (ValueError, AttributeError):
        pass
    return int(stamp.hour)


def status_attributes(status_text: str) -> tuple[str, bool, bool]:
    text_value = (status_text or "").lower()
    if text_value == "finished":
        return "Finished", True, False
    if text_value.startswith("+") and "lap" in text_value:
        return "Lapped", True, False
    if "disqual" in text_value or "excluded" in text_value:
        return "Disqualified", False, False
    if any(word in text_value for word in ACCIDENT_WORDS):
        return "Accident", False, False
    if any(word in text_value for word in MECHANICAL_WORDS):
        return "Mechanical", False, True
    return "Other", False, False


def is_race_dnf(status_text: str, status_group: str) -> bool:
    text_value = (status_text or "").lower()
    if text_value in NON_START_STATUSES:
        return False
    return status_group not in {"Finished", "Lapped"}


def load_sources(scope_from: int, scope_to: int) -> dict[str, pd.DataFrame]:
    raw_names = [
        "races.csv", "results.csv", "drivers.csv", "constructors.csv",
        "circuits.csv", "status.csv", "pit_stops.csv",
    ]
    sources = {name: read_raw(name) for name in raw_names}
    sources.update({
        "ergast_races.csv": read_stage("ergast_races.csv"),
        "ergast_driver_standings_by_round.csv": read_stage("ergast_driver_standings_by_round.csv"),
        "ergast_constructor_standings_by_round.csv": read_stage("ergast_constructor_standings_by_round.csv"),
        "openf1_sessions.csv": read_stage("openf1_sessions.csv"),
        "openf1_drivers.csv": read_stage("openf1_drivers.csv"),
        "openf1_pit_stops.csv": read_stage("openf1_pit_stops.csv"),
        "openf1_stints.csv": read_stage("openf1_stints.csv"),
        "openf1_weather.csv": read_stage("openf1_weather.csv"),
    })
    races = sources["races.csv"]
    sources["races_scope"] = races[races["year"].between(scope_from, scope_to)].copy()
    race_ids = set(sources["races_scope"]["raceId"])
    sources["results_scope"] = sources["results.csv"][sources["results.csv"]["raceId"].isin(race_ids)].copy()
    sources["pit_scope"] = sources["pit_stops.csv"][sources["pit_stops.csv"]["raceId"].isin(race_ids)].copy()
    for source_name, scope_name in [
        ("ergast_races.csv", "ergast_races_scope"),
        ("ergast_driver_standings_by_round.csv", "ergast_driver_standings_scope"),
        ("ergast_constructor_standings_by_round.csv", "ergast_constructor_standings_scope"),
    ]:
        frame = sources[source_name].copy()
        seasons = pd.to_numeric(frame["season"], errors="raise")
        sources[scope_name] = frame[seasons.between(scope_from, scope_to)].copy()
    openf1_pits = sources["openf1_pit_stops.csv"].copy()
    openf1_pit_years = pd.to_numeric(openf1_pits["_year"], errors="raise")
    sources["openf1_pit_stops_scope"] = openf1_pits[
        openf1_pit_years.between(scope_from, scope_to)
    ].copy()
    return sources


def build_openf1_race_map(sources: dict[str, pd.DataFrame]) -> pd.DataFrame:
    sessions = sources["openf1_sessions.csv"].copy()
    cancelled = sessions.get("is_cancelled", pd.Series(False, index=sessions.index)).fillna(False).astype(bool)
    sessions = sessions[(sessions["session_name"] == "Race") & ~cancelled].copy()
    sessions["race_date"] = pd.to_datetime(sessions["date_start"], utc=True, errors="coerce").dt.date
    sessions["local_hour"] = [local_hour(d, o) for d, o in zip(sessions["date_start"], sessions["gmt_offset"])]
    sessions["is_night_race"] = sessions["local_hour"].map(lambda h: False if h is None else h >= 18 or h < 6)
    sessions = sessions.sort_values(["year", "race_date", "session_key"]).drop_duplicates(["year", "race_date"])
    sessions["season_ordinal"] = sessions.groupby("year").cumcount() + 1

    race_map = sources["races_scope"][["raceId", "year", "round", "circuitId", "date"]].copy()
    race_map["race_date"] = pd.to_datetime(race_map["date"], errors="coerce").dt.date
    race_map = race_map.merge(
        sessions[["year", "race_date", "meeting_key", "session_key", "location", "gmt_offset", "is_night_race"]],
        on=["year", "race_date"], how="left", validate="one_to_one",
    )
    # Midnight UTC can move a night race to the next calendar day. Fill those
    # misses by official season order; OpenF1 contains completed races only.
    fallback = sources["races_scope"][["raceId", "year", "round"]].merge(
        sessions[["year", "season_ordinal", "meeting_key", "session_key", "location", "gmt_offset", "is_night_race"]],
        left_on=["year", "round"], right_on=["year", "season_ordinal"], how="left", validate="one_to_one",
        suffixes=("", "_fallback"),
    ).set_index("raceId")
    race_map = race_map.set_index("raceId")
    for column in ["meeting_key", "session_key", "location", "gmt_offset", "is_night_race"]:
        race_map[column] = race_map[column].fillna(fallback[column])
    race_map = race_map.reset_index()
    return race_map


def build_ergast_race_map(sources: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Match Ergast/Jolpica race records to scoped CSV races and verify identity."""
    api = sources["ergast_races_scope"].copy()
    api["season"] = pd.to_numeric(api["season"], errors="raise").astype(int)
    api["round"] = pd.to_numeric(api["round"], errors="raise").astype(int)
    if api.duplicated(["season", "round"]).any():
        raise ValueError("Duplicate Ergast race grain: season + round")

    csv_races = sources["races_scope"][["raceId", "year", "round", "date", "circuitId"]].copy()
    csv_races = csv_races.merge(
        sources["circuits.csv"][["circuitId", "circuitRef"]],
        on="circuitId",
        how="left",
        validate="many_to_one",
    )
    api = api.rename(columns={
        "season": "year",
        "date": "ergast_date",
        "circuit_id": "ergast_circuit_ref",
        "url": "ergast_race_url",
    })
    matched = csv_races.merge(
        api[["year", "round", "ergast_date", "ergast_circuit_ref", "ergast_race_url"]],
        on=["year", "round"],
        how="left",
        validate="one_to_one",
    )
    has_api = matched["ergast_date"].notna()
    date_matches = pd.to_datetime(matched["date"], errors="coerce").eq(
        pd.to_datetime(matched["ergast_date"], errors="coerce")
    )
    circuit_matches = matched["circuitRef"].eq(matched["ergast_circuit_ref"])
    matched["ergast_verified"] = has_api & date_matches & circuit_matches

    mismatches = matched[has_api & ~matched["ergast_verified"]]
    if not mismatches.empty:
        examples = mismatches[["year", "round", "date", "ergast_date", "circuitRef", "ergast_circuit_ref"]]
        raise ValueError(f"Ergast race mismatch:\n{examples.to_string(index=False)}")

    return matched[["raceId", "ergast_verified", "ergast_race_url"]]


def build_weather(sources: dict[str, pd.DataFrame], race_map: pd.DataFrame):
    weather = sources["openf1_weather.csv"].copy()
    for column in ["rainfall", "track_temperature", "air_temperature"]:
        weather[column] = pd.to_numeric(weather[column], errors="coerce")
    grouped = weather.groupby("session_key", as_index=False).agg(
        rain_fraction=("rainfall", lambda s: float((s.fillna(0) > 0).mean())),
        air_temperature=("air_temperature", "mean"),
        track_temperature=("track_temperature", "mean"),
    )
    grouped["track_condition"] = grouped["rain_fraction"].map(
        lambda x: "Wet" if x >= 0.10 else ("Damp" if x > 0 else "Dry")
    )
    grouped["air_temp_band"] = grouped["air_temperature"].map(temperature_band)
    grouped["track_temp_band"] = grouped["track_temperature"].map(temperature_band)
    grouped = grouped.merge(
        race_map[["session_key", "is_night_race"]].dropna(subset=["session_key"]).drop_duplicates("session_key"),
        on="session_key", how="left", validate="one_to_one",
    )
    grouped["is_night_race"] = grouped["is_night_race"].fillna(False).astype(bool)
    grouped["is_rain_affected"] = grouped["rain_fraction"] > 0

    attrs = ["track_condition", "air_temp_band", "track_temp_band", "is_rain_affected", "is_night_race"]
    unique = grouped[attrs].drop_duplicates().sort_values(attrs).reset_index(drop=True)
    unique.insert(0, "weather_key", range(1, len(unique) + 1))
    unknown = pd.DataFrame([{
        "weather_key": -1, "track_condition": "Unknown", "air_temp_band": "Unknown",
        "track_temp_band": "Unknown", "is_rain_affected": False, "is_night_race": False,
    }])
    dim_weather = pd.concat([unknown, unique], ignore_index=True)
    grouped = grouped.merge(dim_weather, on=attrs, how="left", validate="many_to_one")
    weather_by_session = grouped[["session_key", "weather_key"]]
    return dim_weather, weather_by_session


def build_dimensions(
    sources: dict[str, pd.DataFrame],
    race_map: pd.DataFrame,
    ergast_race_map: pd.DataFrame,
):
    races = sources["races_scope"].copy().sort_values(["year", "round"])
    results = sources["results_scope"]

    dates = pd.date_range(f"{int(races['year'].min())}-01-01", f"{int(races['year'].max())}-12-31", freq="D")
    dim_date = pd.DataFrame({"full_date": dates})
    dim_date.insert(0, "date_key", dim_date["full_date"].dt.strftime("%Y%m%d").astype(int))
    dim_date["year"] = dim_date["full_date"].dt.year
    dim_date["quarter"] = dim_date["full_date"].dt.quarter
    dim_date["month"] = dim_date["full_date"].dt.month
    dim_date["month_name"] = dim_date["full_date"].dt.month_name()
    dim_date["day_of_month"] = dim_date["full_date"].dt.day
    dim_date["day_of_week"] = dim_date["full_date"].dt.dayofweek + 1
    dim_date["day_name"] = dim_date["full_date"].dt.day_name()
    dim_date["week_of_year"] = dim_date["full_date"].dt.isocalendar().week.astype(int)
    dim_date["is_weekend"] = dim_date["day_of_week"] >= 6
    dim_date["season_year"] = dim_date["year"]
    dim_date["season_phase"] = dim_date["month"].map(lambda m: "Early" if m <= 5 else ("Mid" if m <= 8 else "Late"))
    dim_date["full_date"] = dim_date["full_date"].dt.date

    driver_ids = sorted(results["driverId"].dropna().astype(int).unique())
    drivers = sources["drivers.csv"][sources["drivers.csv"]["driverId"].isin(driver_ids)].copy()
    open_drivers = sources["openf1_drivers.csv"].sort_values("_date_start").dropna(subset=["name_acronym"])
    open_drivers = open_drivers.drop_duplicates("name_acronym", keep="last")
    drivers = drivers.merge(
        open_drivers[["name_acronym", "headshot_url"]], left_on="code", right_on="name_acronym",
        how="left", validate="many_to_one",
    ).sort_values("driverId").reset_index(drop=True)
    dim_driver = pd.DataFrame({
        "driver_key": range(1, len(drivers) + 1),
        "driver_id": drivers["driverId"].astype(int),
        "driver_ref": drivers["driverRef"].map(normalize_text),
        "driver_code": drivers["code"].map(normalize_text),
        "full_name": (drivers["forename"].fillna("") + " " + drivers["surname"].fillna("")).map(normalize_text),
        "nationality": drivers["nationality"].map(normalize_text),
        "date_of_birth": pd.to_datetime(drivers["dob"], errors="coerce").dt.date,
        "permanent_number": nullable_int(drivers["number"]),
        "headshot_url": drivers["headshot_url"].map(normalize_text),
        "has_openf1_data": drivers["headshot_url"].notna(),
    })

    constructor_ids = sorted(results["constructorId"].dropna().astype(int).unique())
    constructors = sources["constructors.csv"][sources["constructors.csv"]["constructorId"].isin(constructor_ids)].copy()
    race_years = sources["races_scope"][["raceId", "year"]]
    active = results[["raceId", "constructorId"]].merge(race_years, on="raceId", validate="many_to_one")
    active = active.groupby("constructorId")["year"].agg(["min", "max"]).reset_index()
    constructors = constructors.merge(active, on="constructorId", how="left", validate="one_to_one")
    constructors["lineage"] = constructors.apply(
        lambda row: LINEAGES.get(row["constructorRef"], normalize_text(row["name"])), axis=1
    )
    lineage_keys = {name: i + 1 for i, name in enumerate(sorted(constructors["lineage"].unique()))}
    constructors = constructors.sort_values(
        ["lineage", "min", "max", "constructorId"]
    ).reset_index(drop=True)
    constructors["era_seq"] = constructors.groupby("lineage").cumcount() + 1
    constructors = constructors.sort_values("constructorId").reset_index(drop=True)
    dim_constructor = pd.DataFrame({
        "constructor_key": range(1, len(constructors) + 1),
        "constructor_id": constructors["constructorId"].astype(int),
        "constructor_name": constructors["name"].map(normalize_text),
        "team_lineage_key": constructors["lineage"].map(lineage_keys),
        "team_lineage_name": constructors["lineage"],
        "era_seq": constructors["era_seq"],
        "era_start_year": constructors["min"].astype(int),
        "era_end_year": constructors["max"].astype(int),
        "nationality": constructors["nationality"].map(normalize_text),
        "is_current": constructors["max"].eq(races["year"].max()),
    })

    circuit_ids = sorted(races["circuitId"].dropna().astype(int).unique())
    circuits = sources["circuits.csv"][sources["circuits.csv"]["circuitId"].isin(circuit_ids)].copy()
    locations = race_map.dropna(subset=["location"]).sort_values("year").drop_duplicates("circuitId", keep="last")
    circuits = circuits.merge(locations[["circuitId", "location"]], on="circuitId", how="left", validate="one_to_one")
    circuits = circuits.sort_values("circuitId").reset_index(drop=True)
    dim_circuit = pd.DataFrame({
        "circuit_key": range(1, len(circuits) + 1),
        "circuit_id": circuits["circuitId"].astype(int),
        "circuit_ref": circuits["circuitRef"].map(normalize_text),
        "circuit_name": circuits["name"].map(normalize_text),
        "city": circuits["location_x"].map(normalize_text),
        "country": circuits["country"].map(normalize_text),
        "continent": circuits["country"].map(CONTINENTS).fillna("Other"),
        "latitude": pd.to_numeric(circuits["lat"], errors="coerce"),
        "longitude": pd.to_numeric(circuits["lng"], errors="coerce"),
        "altitude_m": nullable_int(circuits["alt"]),
        "openf1_location": circuits["location_y"].map(normalize_text),
    })

    status = sources["status.csv"].sort_values("statusId").reset_index(drop=True)
    status_attrs = status["status"].map(lambda x: status_attributes(normalize_text(x)))
    dim_status = pd.DataFrame({
        "status_key": range(1, len(status) + 1),
        "status_id": status["statusId"].astype(int),
        "status_text": status["status"].map(normalize_text),
        "status_group": status_attrs.map(lambda x: x[0]),
        "is_finished": status_attrs.map(lambda x: x[1]),
        "is_mechanical_failure": status_attrs.map(lambda x: x[2]),
    })

    compounds = sorted(set(sources["openf1_stints.csv"]["compound"].dropna().astype(str)) - {"UNKNOWN"})
    tyre_rows = [{"tyre_key": -1, "compound": "UNKNOWN", "compound_group": "Unknown", "is_slick": False, "relative_softness": None}]
    softness = {"HARD": 1, "MEDIUM": 2, "SOFT": 3}
    for key, compound in enumerate(compounds, 1):
        tyre_rows.append({
            "tyre_key": key, "compound": compound,
            "compound_group": "Slick" if compound in softness else "Wet",
            "is_slick": compound in softness, "relative_softness": softness.get(compound),
        })
    dim_tyre = pd.DataFrame(tyre_rows)

    lap_totals = results.groupby("raceId", as_index=False)["laps"].max().rename(columns={"laps": "total_laps"})
    race_base = races.merge(race_map[["raceId", "meeting_key", "session_key"]], on="raceId", how="left", validate="one_to_one")
    race_base = race_base.merge(ergast_race_map, on="raceId", how="left", validate="one_to_one")
    race_base = race_base.merge(lap_totals, on="raceId", how="left", validate="one_to_one")
    race_base = race_base.sort_values(["year", "round"]).reset_index(drop=True)
    date_text = race_base["date"].astype(str) + " " + race_base["time"].fillna("00:00:00").astype(str).str.rstrip("Z")
    race_datetime = pd.to_datetime(date_text, errors="coerce", utc=True).dt.tz_localize(None)
    dim_race = pd.DataFrame({
        "race_key": range(1, len(race_base) + 1),
        "race_id": race_base["raceId"].astype(int),
        "season_year": race_base["year"].astype(int),
        "round_no": race_base["round"].astype(int),
        "race_name": race_base["name"].map(normalize_text),
        "race_datetime_utc": race_datetime,
        "is_sprint_weekend": race_base["sprint_date"].notna(),
        "total_laps": nullable_int(race_base["total_laps"]),
        "openf1_meeting_key": nullable_int(race_base["meeting_key"]),
        "openf1_session_key": nullable_int(race_base["session_key"]),
        "ergast_verified": race_base["ergast_verified"].fillna(False).astype(bool),
        "ergast_race_url": race_base["ergast_race_url"].map(normalize_text),
    })

    dim_weather, weather_by_session = build_weather(sources, race_map)
    dims = {
        "dim_date": dim_date, "dim_driver": dim_driver, "dim_constructor": dim_constructor,
        "dim_circuit": dim_circuit, "dim_race": dim_race, "dim_status": dim_status,
        "dim_tyre": dim_tyre, "dim_weather": dim_weather,
    }
    return dims, weather_by_session


def build_facts(sources, dims, race_map, weather_by_session):
    results = sources["results_scope"].copy()
    races = sources["races_scope"][["raceId", "date", "circuitId"]].copy()

    race_lookup = dims["dim_race"][["race_id", "race_key", "openf1_session_key", "total_laps"]]
    driver_lookup = dims["dim_driver"][["driver_id", "driver_key", "driver_code"]]
    constructor_lookup = dims["dim_constructor"][["constructor_id", "constructor_key"]]
    circuit_lookup = dims["dim_circuit"][["circuit_id", "circuit_key"]]
    status_lookup = dims["dim_status"][["status_id", "status_key", "status_text", "status_group"]]

    fact = results.merge(races, on="raceId", how="left", validate="many_to_one")
    fact = fact.merge(race_lookup, left_on="raceId", right_on="race_id", validate="many_to_one")
    fact = fact.merge(driver_lookup, left_on="driverId", right_on="driver_id", validate="many_to_one")
    fact = fact.merge(constructor_lookup, left_on="constructorId", right_on="constructor_id", validate="many_to_one")
    fact = fact.merge(circuit_lookup, left_on="circuitId", right_on="circuit_id", validate="many_to_one")
    fact = fact.merge(status_lookup, left_on="statusId", right_on="status_id", validate="many_to_one")
    fact = fact.merge(weather_by_session, left_on="openf1_session_key", right_on="session_key", how="left", validate="many_to_one")
    fact["weather_key"] = fact["weather_key"].fillna(-1).astype(int)
    fact["date_key"] = pd.to_datetime(fact["date"]).dt.strftime("%Y%m%d").astype(int)
    fact["fastest_lap_ms"] = fact["fastestLapTime"].map(duration_to_ms).astype("Int64")
    fact["race_time_ms"] = nullable_int(fact["milliseconds"])
    winner_ms = fact.loc[fact["positionOrder"] == 1, ["raceId", "milliseconds"]].drop_duplicates("raceId")
    winner_ms = winner_ms.rename(columns={"milliseconds": "winner_ms"})
    fact = fact.merge(winner_ms, on="raceId", how="left", validate="many_to_one")
    fact["gap_to_winner_ms"] = nullable_int(fact["milliseconds"] - fact["winner_ms"])
    fact["started_from_pitlane"] = fact["grid"].eq(0)
    fact["grid_position"] = nullable_int(fact["grid"].where(fact["grid"].gt(0)))
    fact["finish_position"] = nullable_int(fact["position"])
    fact["positions_gained"] = nullable_int(fact["grid_position"] - fact["finish_position"])
    fact["is_classified"] = fact["position"].notna()
    fact["is_win"] = fact["position"].eq(1)
    fact["is_podium"] = fact["position"].between(1, 3)
    fact["is_points_finish"] = fact["points"].fillna(0).gt(0)
    fact["is_dnf"] = fact.apply(
        lambda row: is_race_dnf(row["status_text"], row["status_group"]),
        axis=1,
    )
    fact = fact.sort_values("resultId").reset_index(drop=True)
    fact_race_result = pd.DataFrame({
        "race_result_key": range(1, len(fact) + 1), "result_id": fact["resultId"].astype(int),
        "date_key": fact["date_key"], "race_key": fact["race_key"], "driver_key": fact["driver_key"],
        "constructor_key": fact["constructor_key"], "circuit_key": fact["circuit_key"],
        "status_key": fact["status_key"], "weather_key": fact["weather_key"],
        "driver_number": nullable_int(fact["number"]), "grid_position": fact["grid_position"],
        "finish_position": fact["finish_position"], "positions_gained": fact["positions_gained"],
        "points": pd.to_numeric(fact["points"], errors="coerce"), "laps_completed": nullable_int(fact["laps"]),
        "race_time_ms": fact["race_time_ms"], "gap_to_winner_ms": fact["gap_to_winner_ms"],
        "fastest_lap_ms": fact["fastest_lap_ms"],
        "fastest_lap_speed_kph": pd.to_numeric(fact["fastestLapSpeed"], errors="coerce"),
        "is_classified": fact["is_classified"], "is_win": fact["is_win"], "is_podium": fact["is_podium"],
        "is_points_finish": fact["is_points_finish"], "is_dnf": fact["is_dnf"],
        "started_from_pitlane": fact["started_from_pitlane"],
    })

    pits = sources["pit_scope"].copy()
    result_car = results.sort_values("resultId").drop_duplicates(["raceId", "driverId"], keep="last")
    result_car = result_car[["raceId", "driverId", "constructorId", "number"]]
    pits = pits.merge(result_car, on=["raceId", "driverId"], how="left", validate="many_to_one")
    pits = pits.merge(races, on="raceId", how="left", validate="many_to_one")
    pits = pits.merge(race_lookup, left_on="raceId", right_on="race_id", validate="many_to_one")
    pits = pits.merge(driver_lookup, left_on="driverId", right_on="driver_id", validate="many_to_one")
    pits = pits.merge(constructor_lookup, left_on="constructorId", right_on="constructor_id", validate="many_to_one")
    pits = pits.merge(circuit_lookup, left_on="circuitId", right_on="circuit_id", validate="many_to_one")
    pits = pits.merge(weather_by_session, left_on="openf1_session_key", right_on="session_key", how="left", validate="many_to_one")
    pits["weather_key"] = pits["weather_key"].fillna(-1).astype(int)

    # Driver codes are reused across eras (for example VER). For recent OpenF1
    # sessions, race + car number is the unambiguous bridge to results.csv.
    of_driver = results[["raceId", "driverId", "number"]].merge(
        race_lookup[["race_id", "openf1_session_key"]],
        left_on="raceId", right_on="race_id", how="left", validate="many_to_one",
    )
    of_driver = of_driver.dropna(subset=["openf1_session_key", "number"])
    of_driver = of_driver.rename(columns={
        "openf1_session_key": "session_key", "number": "driver_number", "driverId": "driver_id",
    })
    of_driver = of_driver.drop_duplicates(["session_key", "driver_number"])
    stints = sources["openf1_stints.csv"].merge(
        of_driver[["session_key", "driver_number", "driver_id"]],
        on=["session_key", "driver_number"], how="left", validate="many_to_one",
    )
    stints["stop"] = pd.to_numeric(stints["stint_number"], errors="coerce") - 1
    stints = stints[stints["stop"] >= 1].copy()
    stints["stint_length_laps"] = pd.to_numeric(stints["lap_end"], errors="coerce") - pd.to_numeric(stints["lap_start"], errors="coerce") + 1
    stints = stints.sort_values(["session_key", "driver_id", "stop"]).drop_duplicates(["session_key", "driver_id", "stop"])
    pits = pits.merge(
        stints[["session_key", "driver_id", "stop", "compound", "tyre_age_at_start", "stint_length_laps"]],
        left_on=["openf1_session_key", "driverId", "stop"], right_on=["session_key", "driver_id", "stop"],
        how="left", validate="many_to_one",
    )
    tyre_lookup = dims["dim_tyre"][["compound", "tyre_key"]]
    pits = pits.merge(tyre_lookup, on="compound", how="left", validate="many_to_one")
    pits["tyre_key"] = pits["tyre_key"].fillna(-1).astype(int)

    openf1_pits = sources["openf1_pit_stops_scope"].copy()
    openf1_pits["openf1_pit_duration_sec"] = openf1_pit_lane_duration(
        openf1_pits
    )
    openf1_pits["session_key"] = nullable_int(openf1_pits["session_key"])
    openf1_pits["driver_number"] = nullable_int(openf1_pits["driver_number"])
    openf1_pits["lap_number"] = nullable_int(openf1_pits["lap_number"])
    openf1_grain = ["session_key", "driver_number", "lap_number"]
    if openf1_pits.duplicated(openf1_grain).any():
        raise ValueError("Duplicate OpenF1 pit-stop grain: session + driver number + lap")
    pits = pits.merge(
        openf1_pits[openf1_grain + ["openf1_pit_duration_sec"]],
        left_on=["openf1_session_key", "number", "lap"],
        right_on=openf1_grain,
        how="left",
        validate="many_to_one",
    )
    pits["date_key"] = pd.to_datetime(pits["date"]).dt.strftime("%Y%m%d").astype(int)
    pits["pit_duration_ms"] = nullable_int(pits["milliseconds"])
    pits["pit_duration_sec"] = pd.to_numeric(pits["milliseconds"], errors="coerce") / 1000
    pits["pit_duration_delta_ms"] = nullable_int(
        pits["openf1_pit_duration_sec"] * 1000 - pits["pit_duration_ms"]
    )
    pits["is_openf1_verified"] = (
        pits["openf1_pit_duration_sec"].notna()
        & pits["pit_duration_delta_ms"].abs().le(100)
    )
    pits["is_valid_pitstop"] = pits["pit_duration_sec"].between(15, 60)
    pits["race_progress_pct"] = (pd.to_numeric(pits["lap"], errors="coerce") / pd.to_numeric(pits["total_laps"], errors="coerce") * 100).round(2)
    pits = pits.sort_values(["raceId", "driverId", "stop"]).reset_index(drop=True)
    fact_pit_stop = pd.DataFrame({
        "pit_stop_key": range(1, len(pits) + 1), "date_key": pits["date_key"],
        "race_key": pits["race_key"], "driver_key": pits["driver_key"],
        "constructor_key": pits["constructor_key"], "circuit_key": pits["circuit_key"],
        "tyre_key": pits["tyre_key"], "weather_key": pits["weather_key"],
        "stop_number": nullable_int(pits["stop"]), "lap_number": nullable_int(pits["lap"]),
        "pit_duration_ms": pits["pit_duration_ms"], "pit_duration_sec": pits["pit_duration_sec"],
        "openf1_pit_duration_sec": pits["openf1_pit_duration_sec"],
        "pit_duration_delta_ms": pits["pit_duration_delta_ms"],
        "is_openf1_verified": pits["is_openf1_verified"],
        "is_valid_pitstop": pits["is_valid_pitstop"],
        "tyre_age_at_start_laps": nullable_int(pits["tyre_age_at_start"]),
        "stint_length_laps": nullable_int(pits["stint_length_laps"]),
        "race_progress_pct": pits["race_progress_pct"],
    })
    return {"fact_race_result": fact_race_result, "fact_pit_stop": fact_pit_stop}


def build_standing_facts(
    sources: dict[str, pd.DataFrame],
    dims: dict[str, pd.DataFrame],
) -> dict[str, pd.DataFrame]:
    """Build periodic snapshot facts from Ergast standings after each round."""
    race_lookup = sources["races_scope"][["raceId", "year", "round", "date"]].merge(
        dims["dim_race"][["race_id", "race_key"]],
        left_on="raceId",
        right_on="race_id",
        how="left",
        validate="one_to_one",
    )
    race_lookup["date_key"] = pd.to_datetime(race_lookup["date"]).dt.strftime("%Y%m%d").astype(int)

    driver_lookup = dims["dim_driver"][["driver_key", "driver_ref"]]
    constructor_lookup = sources["constructors.csv"][["constructorId", "constructorRef"]].merge(
        dims["dim_constructor"][["constructor_id", "constructor_key"]],
        left_on="constructorId",
        right_on="constructor_id",
        how="inner",
        validate="one_to_one",
    )[["constructorRef", "constructor_key"]]

    driver_stage = sources["ergast_driver_standings_scope"].copy()
    driver_stage["season"] = pd.to_numeric(driver_stage["season"], errors="raise").astype(int)
    driver_stage["round"] = pd.to_numeric(driver_stage["round"], errors="raise").astype(int)
    if driver_stage.duplicated(["season", "round", "driver_id"]).any():
        raise ValueError("Duplicate Ergast driver-standing grain: season + round + driver")
    driver_stage = driver_stage.merge(
        race_lookup[["year", "round", "date_key", "race_key"]],
        left_on=["season", "round"],
        right_on=["year", "round"],
        how="left",
        validate="many_to_one",
    )
    driver_stage = driver_stage.merge(
        driver_lookup,
        left_on="driver_id",
        right_on="driver_ref",
        how="left",
        validate="many_to_one",
    )
    driver_keys = ["date_key", "race_key", "driver_key"]
    if driver_stage[driver_keys].isna().any().any():
        missing = driver_stage[driver_stage[driver_keys].isna().any(axis=1)]
        raise ValueError(f"Unmatched Ergast driver standings: {len(missing)} rows")
    driver_stage = driver_stage.sort_values(["season", "round", "position", "driver_id"]).reset_index(drop=True)
    fact_driver_standing = pd.DataFrame({
        "driver_standing_snapshot_key": range(1, len(driver_stage) + 1),
        "date_key": driver_stage["date_key"].astype(int),
        "race_key": driver_stage["race_key"].astype(int),
        "driver_key": driver_stage["driver_key"].astype(int),
        "championship_position": nullable_int(driver_stage["position"]),
        "championship_points": pd.to_numeric(driver_stage["points"], errors="raise"),
        "championship_wins": nullable_int(driver_stage["wins"]),
    })

    constructor_stage = sources["ergast_constructor_standings_scope"].copy()
    constructor_stage["season"] = pd.to_numeric(constructor_stage["season"], errors="raise").astype(int)
    constructor_stage["round"] = pd.to_numeric(constructor_stage["round"], errors="raise").astype(int)
    if constructor_stage.duplicated(["season", "round", "constructor_id"]).any():
        raise ValueError("Duplicate Ergast constructor-standing grain: season + round + constructor")
    constructor_stage = constructor_stage.merge(
        race_lookup[["year", "round", "date_key", "race_key"]],
        left_on=["season", "round"],
        right_on=["year", "round"],
        how="left",
        validate="many_to_one",
    )
    constructor_stage = constructor_stage.merge(
        constructor_lookup,
        left_on="constructor_id",
        right_on="constructorRef",
        how="left",
        validate="many_to_one",
    )
    constructor_keys = ["date_key", "race_key", "constructor_key"]
    if constructor_stage[constructor_keys].isna().any().any():
        missing = constructor_stage[constructor_stage[constructor_keys].isna().any(axis=1)]
        raise ValueError(f"Unmatched Ergast constructor standings: {len(missing)} rows")
    constructor_stage = constructor_stage.sort_values(["season", "round", "position", "constructor_id"]).reset_index(drop=True)
    fact_constructor_standing = pd.DataFrame({
        "constructor_standing_snapshot_key": range(1, len(constructor_stage) + 1),
        "date_key": constructor_stage["date_key"].astype(int),
        "race_key": constructor_stage["race_key"].astype(int),
        "constructor_key": constructor_stage["constructor_key"].astype(int),
        "championship_position": nullable_int(constructor_stage["position"]),
        "championship_points": pd.to_numeric(constructor_stage["points"], errors="raise"),
        "championship_wins": nullable_int(constructor_stage["wins"]),
    })

    return {
        "fact_driver_standing_snapshot": fact_driver_standing,
        "fact_constructor_standing_snapshot": fact_constructor_standing,
    }


def load_database(db_path: Path, tables: dict[str, pd.DataFrame]) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = db_path.with_suffix(db_path.suffix + ".tmp")
    if temp_path.exists():
        temp_path.unlink()
    try:
        with duckdb.connect(str(temp_path)) as connection:
            connection.execute(DDL_PATH.read_text(encoding="utf-8"))
            order = [
                "dim_date", "dim_driver", "dim_constructor", "dim_circuit", "dim_race",
                "dim_status", "dim_tyre", "dim_weather", "fact_race_result", "fact_pit_stop",
                "fact_driver_standing_snapshot", "fact_constructor_standing_snapshot",
            ]
            for table_name in order:
                frame = tables[table_name]
                connection.register("load_frame", frame)
                connection.execute(f"INSERT INTO {table_name} BY NAME SELECT * FROM load_frame")
                connection.unregister("load_frame")
        temp_path.replace(db_path)
    except Exception:
        if temp_path.exists():
            temp_path.unlink()
        raise


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Transform and load Formula 1 data into DuckDB")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--scope-from", type=int, default=SCOPE_FROM)
    parser.add_argument("--scope-to", type=int, default=SCOPE_TO)
    args = parser.parse_args()
    if args.scope_from > args.scope_to:
        parser.error("--scope-from must be <= --scope-to")

    started = datetime.now(timezone.utc)
    print(f"Scope : {args.scope_from}-{args.scope_to}")
    print(f"Target: {args.db}")
    sources = load_sources(args.scope_from, args.scope_to)
    race_map = build_openf1_race_map(sources)
    ergast_race_map = build_ergast_race_map(sources)
    dims, weather_by_session = build_dimensions(sources, race_map, ergast_race_map)
    facts = build_facts(sources, dims, race_map, weather_by_session)
    standing_facts = build_standing_facts(sources, dims)
    tables = {**dims, **facts, **standing_facts}
    load_database(args.db, tables)

    table_rows = {name: len(frame) for name, frame in tables.items()}
    openf1_pit_stops_staged = int(len(sources["openf1_pit_stops_scope"]))
    openf1_pit_stops_matched = int(
        facts["fact_pit_stop"]["openf1_pit_duration_sec"].notna().sum()
    )
    openf1_pit_stops_verified = int(
        facts["fact_pit_stop"]["is_openf1_verified"].sum()
    )
    summary = {
        "started_at_utc": started.isoformat(timespec="seconds"),
        "finished_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": {"from": args.scope_from, "to": args.scope_to},
        "database": str(args.db.relative_to(ROOT) if args.db.is_relative_to(ROOT) else args.db),
        "database_sha256": file_sha256(args.db),
        "source_rows": {
            "races_scope": len(sources["races_scope"]),
            "results_scope": len(sources["results_scope"]),
            "pit_scope": len(sources["pit_scope"]),
            "openf1_pit_stops": openf1_pit_stops_staged,
            "ergast_races": len(sources["ergast_races_scope"]),
            "ergast_driver_standings": len(sources["ergast_driver_standings_scope"]),
            "ergast_constructor_standings": len(sources["ergast_constructor_standings_scope"]),
        },
        "source_metrics": {
            "total_points": float(pd.to_numeric(sources["results_scope"]["points"], errors="coerce").sum()),
            "total_pit_duration_ms": int(pd.to_numeric(sources["pit_scope"]["milliseconds"], errors="coerce").sum()),
        },
        "table_rows": table_rows,
        "openf1_races_matched": int(race_map["session_key"].notna().sum()),
        "openf1_pit_stops_matched": openf1_pit_stops_matched,
        "openf1_pit_stops_verified": openf1_pit_stops_verified,
        "openf1_pit_stops_unmatched": (
            openf1_pit_stops_staged - openf1_pit_stops_matched
        ),
        "ergast_races_verified": int(ergast_race_map["ergast_verified"].sum()),
    }
    summary_path = summary_path_for_database(args.db)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nLoaded:")
    for name, count in table_rows.items():
        print(f"  {name:<22} {count:>8,}")
    print(f"OpenF1 race matches: {summary['openf1_races_matched']}")
    print(
        "OpenF1 pit matches: "
        f"{openf1_pit_stops_matched} / {openf1_pit_stops_staged} "
        f"({openf1_pit_stops_verified} verified)"
    )
    print(f"Ergast race verifications: {summary['ergast_races_verified']}")
    summary_display = summary_path.relative_to(ROOT) if summary_path.is_relative_to(ROOT) else summary_path
    print(f"Summary: {summary_display}")


if __name__ == "__main__":
    main()
