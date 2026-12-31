"""Check the gold SQL of the graded questions against answers computed from the CSV files.

    python eval/crosscheck.py [--dsn DSN]

Each answer is worked out again with pandas, from the wording of the question and
without the database. A tie raises an error: such a question has no single answer.
"""

import argparse
import sys
from functools import cache
from pathlib import Path

import pandas as pd

from f1_agent.agent import sql_runner
from f1_agent.config import get_settings
from run import gold_values, load_questions
from score import contains

DATA = Path(__file__).resolve().parents[1] / "data"


@cache
def read(name: str) -> pd.DataFrame:
    return pd.read_csv(DATA / f"{name}.csv", na_values=r"\N", keep_default_na=False)


def only(values) -> object:
    """The one distinct value of values."""
    found = set(values)
    if len(found) != 1:
        raise ValueError(f"expected one value, found {sorted(map(str, found))[:5]}")
    return found.pop()


def top(scores: pd.Series, lowest: bool = False) -> object:
    """The index label with the highest (or lowest) score, refusing ties."""
    best = scores.min() if lowest else scores.max()
    return only(scores[scores == best].index)


def driver(driver_id: int) -> pd.Series:
    return read("drivers").set_index("driverId").loc[driver_id]


def driver_id(forename: str, surname: str) -> int:
    drivers = read("drivers")
    return only(drivers[(drivers.forename == forename) & (drivers.surname == surname)].driverId)


def team_name(constructor_id: int) -> str:
    return read("constructors").set_index("constructorId").loc[constructor_id, "name"]


def results(name: str = "results") -> pd.DataFrame:
    races = read("races")[["raceId", "year", "round", "name", "date", "circuitId"]]
    frame = read(name).merge(races, on="raceId")
    # positionText is a number for classified drivers and a letter otherwise.
    return frame.assign(place=pd.to_numeric(frame.positionText, errors="coerce"))


def race(year: int, name: str) -> int:
    races = read("races")
    return only(races[(races.year == year) & (races.name == name)].raceId)


def final_standings(name: str) -> pd.DataFrame:
    """The standing rows after the last round of every season."""
    races = read("races")
    last = races.loc[races.groupby("year")["round"].idxmax(), ["raceId", "year"]]
    return read(name).merge(last, on="raceId")


def champion(name: str, key: str, year: int) -> int:
    """The entry with the most championship points at the end of the season."""
    table = final_standings(name)
    return top(table[table.year == year].set_index(key).points)


def wins(column: str, value: int) -> int:
    frame = results()
    return frame[(frame[column] == value) & (frame.place == 1)].raceId.nunique()


def winner(year: int, name: str, table: str = "results") -> str:
    frame = results(table)
    rows = frame[(frame.raceId == race(year, name)) & (frame.place == 1)]
    return driver(only(rows.driverId)).surname


def podiums(forename: str, surname: str) -> int:
    frame = results()
    mine = frame[(frame.driverId == driver_id(forename, surname)) & frame.place.isin([1, 2, 3])]
    return mine.raceId.nunique()


def grid_first(forename: str, surname: str) -> int:
    frame = results()
    return frame[(frame.driverId == driver_id(forename, surname)) & (frame.grid == 1)][
        "raceId"
    ].nunique()


def most_wins(year: int) -> list:
    frame = results()
    counts = frame[(frame.year == year) & (frame.place == 1)].groupby("driverId").raceId.nunique()
    best = top(counts)
    return [driver(best).surname, counts[best]]


def season_points(forename: str, surname: str, year: int) -> float:
    table = final_standings("driver_standings")
    rows = table[(table.year == year) & (table.driverId == driver_id(forename, surname))]
    return only(rows.points)


def busiest_circuit() -> str:
    circuit_id = top(read("races").circuitId.value_counts())
    return read("circuits").set_index("circuitId").loc[circuit_id, "location"]


def champion_nationality() -> str:
    years = final_standings("driver_standings").year.unique()
    champions = {champion("driver_standings", "driverId", year) for year in years}
    return top(pd.Series([driver(c).nationality for c in champions]).value_counts())


def shortest_stop(year: int, name: str) -> str:
    stops = read("pit_stops")
    stops = stops[stops.raceId == race(year, name)]
    return driver(top(stops.groupby("driverId").milliseconds.min(), lowest=True)).surname


def quickest_team(year: int) -> str:
    frame = results()
    entries = frame[frame.year == year][["raceId", "driverId", "constructorId"]]
    stops = read("pit_stops").merge(
        entries.drop_duplicates(), on=["raceId", "driverId"], validate="many_to_one"
    )
    return team_name(top(stops.groupby("constructorId").milliseconds.mean(), lowest=True))


def pole(year: int, name: str) -> str:
    """First on the grid; the fastest qualifier must agree, or the wording is unclear."""
    race_id = race(year, name)
    frame = results()
    starter = only(frame[(frame.raceId == race_id) & (frame.grid == 1)].driverId)
    qualifying = read("qualifying")
    fastest = only(
        qualifying[(qualifying.raceId == race_id) & (qualifying.position == 1)].driverId
    )
    return driver(only([starter, fastest])).surname


def retirements(year: int, status: str) -> int:
    frame = results().merge(read("status"), on="statusId")
    return len(frame[(frame.year == year) & (frame.status == status) & (frame.positionText == "R")])


def youngest_winner() -> list:
    frame = results()
    won = frame[frame.place == 1].merge(read("drivers")[["driverId", "dob"]], on="driverId")
    age = pd.to_datetime(won.date) - pd.to_datetime(won.dob)
    best = driver(top(age.groupby(won.driverId).min(), lowest=True))
    return [best.forename, best.surname]


ANSWERS = {
    "sql-01": lambda: [wins("driverId", driver_id("Ayrton", "Senna"))],
    "sql-02": lambda: [
        wins("constructorId", only(read("constructors").query("name == 'Williams'").constructorId))
    ],
    "sql-03": lambda: [driver(champion("driver_standings", "driverId", 2008)).surname],
    "sql-04": lambda: [team_name(champion("constructor_standings", "constructorId", 1999))],
    "sql-05": lambda: [winner(2011, "Canadian Grand Prix")],
    "sql-06": lambda: [podiums("Fernando", "Alonso")],
    "sql-07": lambda: [grid_first("Nigel", "Mansell")],
    "sql-08": lambda: most_wins(2013),
    "sql-09": lambda: [season_points("Kimi", "Räikkönen", 2007)],
    "sql-10": lambda: [(read("races").year == 2012).sum()],
    "sql-11": lambda: [busiest_circuit()],
    "sql-12": lambda: [champion_nationality()],
    "sql-13": lambda: [shortest_stop(2021, "British Grand Prix")],
    "sql-14": lambda: [quickest_team(2018)],
    "sql-15": lambda: [pole(2016, "Monaco Grand Prix")],
    "sql-16": lambda: [winner(2022, "Austrian Grand Prix", "sprint_results")],
    "sql-17": lambda: [retirements(2005, "Engine")],
    "sql-18": youngest_winner,
}


def same(gold: list[str], computed: list) -> bool:
    """Equal value by value; numbers are compared as numbers."""
    if len(gold) != len(computed):
        return False
    return all(
        g == c if isinstance(c, str) else float(g) == float(c)
        for g, c in zip(gold, computed)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dsn", help="database to run the gold SQL on (default READER_DSN)")
    dsn = parser.parse_args(argv).dsn or get_settings().reader_dsn
    if not dsn:
        print("set READER_DSN or pass --dsn", file=sys.stderr)
        return 1
    questions = [q for q in load_questions("test") if q["type"] == "sql"]
    matched = echoed = 0
    for question in questions:
        gold = gold_values(sql_runner.run(dsn, question["gold_sql"]).rows)
        computed = ANSWERS[question["id"]]()
        ok = same(gold, computed)
        matched += ok
        shown = [str(value) for value in computed]
        print(f"{question['id']}: {'match' if ok else 'MISMATCH'} sql={gold} csv={shown}")
        # A value already in the question would be passed by repeating the question.
        if any(contains(question["question"], value) for value in gold):
            echoed += 1
            print(f"{question['id']}: a gold value appears in the question")
    print(f"{matched}/{len(questions)} match")
    return 0 if matched == len(questions) and not echoed else 1


if __name__ == "__main__":
    sys.exit(main())
