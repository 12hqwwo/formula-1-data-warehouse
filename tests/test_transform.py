from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from f1_agent.etl.transform import TABLES, TableSpec, clean, lap_to_ms, read_rows

DATA = Path(__file__).resolve().parents[1] / "data"
SPECS = {spec.table: spec for spec in TABLES}


def column_index(spec: TableSpec, column: str) -> int:
    return [target for target, _, _ in spec.columns].index(column)


def first_row(table: str) -> dict:
    spec = SPECS[table]
    row = next(read_rows(spec, DATA))
    return {target: value for (target, _, _), value in zip(spec.columns, row)}


def test_clean():
    assert clean(r"\N") is None
    assert clean("") is None
    assert clean(" Monza ") == "Monza"


def test_lap_to_ms():
    assert lap_to_ms("1:26.572") == 86572
    assert lap_to_ms("59.037") == 59037
    assert lap_to_ms(None) is None


def test_tables_list_dimensions_before_facts():
    assert [spec.table for spec in TABLES] == [
        "dim_circuit",
        "dim_constructor",
        "dim_driver",
        "dim_race",
        "dim_status",
        "fact_race_result",
        "fact_sprint_result",
        "fact_qualifying",
        "fact_pit_stop",
        "fact_driver_standing",
        "fact_constructor_standing",
    ]


def test_all_files_match_expected_rows():
    for spec in TABLES:
        assert sum(1 for _ in read_rows(spec, DATA)) == spec.expected_rows, spec.table


def test_accents_survive():
    spec = SPECS["dim_driver"]
    surname = column_index(spec, "surname")
    assert "Pérez" in {row[surname] for row in read_rows(spec, DATA)}


def test_values_are_typed():
    result = first_row("fact_race_result")
    assert result["result_id"] == 1
    assert result["points"] == Decimal("10")
    assert result["fastest_lap_ms"] == 87452
    assert first_row("dim_race")["race_date"] == date(2009, 3, 29)
    qualifying = first_row("fact_qualifying")
    assert (qualifying["q1_ms"], qualifying["q2_ms"], qualifying["q3_ms"]) == (86572, 85187, 86714)
    assert first_row("fact_pit_stop")["duration_ms"] == 26898


def test_read_rows_handles_bom_and_missing_values(tmp_path):
    (tmp_path / "status.csv").write_text('statusId,status\n1,\\N\n', encoding="utf-8-sig")
    assert list(read_rows(SPECS["dim_status"], tmp_path)) == [(1, None)]


@pytest.mark.parametrize("value", ["1:2:03.000", "abc"])
def test_lap_to_ms_rejects_unknown_format(value):
    with pytest.raises(ValueError):
        lap_to_ms(value)


def test_ambiguous_csv_columns_are_renamed():
    for table in ("fact_race_result", "fact_sprint_result"):
        columns = {target: source for target, source, _ in SPECS[table].columns}
        assert columns["race_time_ms"] == "milliseconds"
        assert columns["fastest_lap_number"] == "fastestLap"
        assert columns["car_number"] == "number"
        assert not {"milliseconds", "fastest_lap", "number"} & columns.keys()
    qualifying = {target: source for target, source, _ in SPECS["fact_qualifying"].columns}
    assert qualifying["car_number"] == "number"
    assert "number" not in qualifying
    assert "number" in {target for target, _, _ in SPECS["dim_driver"].columns}
