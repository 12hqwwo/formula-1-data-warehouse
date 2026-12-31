"""Turn the raw CSV files into typed rows for each warehouse table."""

import csv
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

LAP_TIME = re.compile(r"(?:(\d+):)?(\d{1,2})\.(\d{3})")


def clean(value: str) -> str | None:
    """Strip a CSV cell; the source writes missing values as \\N."""
    value = value.strip()
    return None if value in ("", r"\N") else value


def lap_to_ms(value: str | None) -> int | None:
    """Convert "m:ss.sss" or "ss.sss" to milliseconds."""
    if value is None:
        return None
    match = LAP_TIME.fullmatch(value)
    if match is None:
        raise ValueError(f"unknown lap time format: {value!r}")
    minutes, seconds, millis = match.groups()
    return (int(minutes or 0) * 60 + int(seconds)) * 1000 + int(millis)


@dataclass
class TableSpec:
    table: str
    csv_name: str
    # (target column, CSV column, converter applied to non-missing values)
    columns: list[tuple[str, str, Callable]]
    expected_rows: int


def read_rows(spec: TableSpec, data_dir: Path) -> Iterator[tuple]:
    """Yield one tuple per CSV row, in the order of spec.columns."""
    with open(Path(data_dir) / spec.csv_name, encoding="utf-8-sig", newline="") as file:
        for record in csv.DictReader(file):
            values = ((clean(record[source]), convert) for _, source, convert in spec.columns)
            yield tuple(None if value is None else convert(value) for value, convert in values)


def _results_columns() -> list[tuple[str, str, Callable]]:
    """Columns shared by the race and sprint result files."""
    return [
        ("result_id", "resultId", int),
        ("race_id", "raceId", int),
        ("driver_id", "driverId", int),
        ("constructor_id", "constructorId", int),
        ("car_number", "number", int),
        ("grid", "grid", int),
        ("position", "position", int),
        ("position_text", "positionText", str),
        ("position_order", "positionOrder", int),
        ("points", "points", Decimal),
        ("laps", "laps", int),
        ("race_time_ms", "milliseconds", int),
        ("fastest_lap_number", "fastestLap", int),
        ("fastest_lap_ms", "fastestLapTime", lap_to_ms),
        ("status_id", "statusId", int),
    ]


TABLES: list[TableSpec] = [
    TableSpec(
        "dim_circuit",
        "circuits.csv",
        [
            ("circuit_id", "circuitId", int),
            ("circuit_ref", "circuitRef", str),
            ("name", "name", str),
            ("location", "location", str),
            ("country", "country", str),
            ("lat", "lat", Decimal),
            ("lng", "lng", Decimal),
            ("alt", "alt", int),
        ],
        77,
    ),
    TableSpec(
        "dim_constructor",
        "constructors.csv",
        [
            ("constructor_id", "constructorId", int),
            ("constructor_ref", "constructorRef", str),
            ("name", "name", str),
            ("nationality", "nationality", str),
        ],
        212,
    ),
    TableSpec(
        "dim_driver",
        "drivers.csv",
        [
            ("driver_id", "driverId", int),
            ("driver_ref", "driverRef", str),
            ("number", "number", int),
            ("code", "code", str),
            ("forename", "forename", str),
            ("surname", "surname", str),
            ("dob", "dob", date.fromisoformat),
            ("nationality", "nationality", str),
        ],
        861,
    ),
    TableSpec(
        "dim_race",
        "races.csv",
        [
            ("race_id", "raceId", int),
            ("year", "year", int),
            ("round", "round", int),
            ("circuit_id", "circuitId", int),
            ("name", "name", str),
            ("race_date", "date", date.fromisoformat),
        ],
        1125,
    ),
    TableSpec(
        "dim_status",
        "status.csv",
        [
            ("status_id", "statusId", int),
            ("status", "status", str),
        ],
        139,
    ),
    TableSpec(
        "fact_race_result",
        "results.csv",
        _results_columns()
        + [
            ("fastest_lap_rank", "rank", int),
            ("fastest_lap_speed", "fastestLapSpeed", Decimal),
        ],
        26759,
    ),
    TableSpec("fact_sprint_result", "sprint_results.csv", _results_columns(), 360),
    TableSpec(
        "fact_qualifying",
        "qualifying.csv",
        [
            ("qualify_id", "qualifyId", int),
            ("race_id", "raceId", int),
            ("driver_id", "driverId", int),
            ("constructor_id", "constructorId", int),
            ("car_number", "number", int),
            ("position", "position", int),
            ("q1_ms", "q1", lap_to_ms),
            ("q2_ms", "q2", lap_to_ms),
            ("q3_ms", "q3", lap_to_ms),
        ],
        10494,
    ),
    TableSpec(
        "fact_pit_stop",
        "pit_stops.csv",
        [
            ("race_id", "raceId", int),
            ("driver_id", "driverId", int),
            ("stop", "stop", int),
            ("lap", "lap", int),
            # "duration" mixes ss.sss and m:ss.sss, so only milliseconds is loaded.
            ("duration_ms", "milliseconds", int),
        ],
        11371,
    ),
    TableSpec(
        "fact_driver_standing",
        "driver_standings.csv",
        [
            ("driver_standing_id", "driverStandingsId", int),
            ("race_id", "raceId", int),
            ("driver_id", "driverId", int),
            ("points", "points", Decimal),
            ("position", "position", int),
            ("position_text", "positionText", str),
            ("wins", "wins", int),
        ],
        34863,
    ),
    TableSpec(
        "fact_constructor_standing",
        "constructor_standings.csv",
        [
            ("constructor_standing_id", "constructorStandingsId", int),
            ("race_id", "raceId", int),
            ("constructor_id", "constructorId", int),
            ("points", "points", Decimal),
            ("position", "position", int),
            ("position_text", "positionText", str),
            ("wins", "wins", int),
        ],
        13391,
    ),
]
