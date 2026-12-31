# Metric definitions

These definitions say how this project counts results. Unless a question says otherwise, they use main races only, not sprints.

## Win

A win is a row in `fact_race_result` with `position = 1`. Three early races have two winners, because two drivers shared the winning car. Count team wins with `count(DISTINCT race_id)`. Sprint wins are counted separately.

## Podium

A podium is a finish in first, second or third place: `position <= 3` in `fact_race_result`. In a few early races cars were shared, so one driver can have two rows in one race and one finishing place can have two drivers. Never use `count(*)`. Count a driver's podiums with `count(DISTINCT race_id)`. For a team, two cars on the podium of one race are two podium finishes: count `count(DISTINCT (race_id, position))`. Sprint results are not podiums.

## Pole position

Pole position means starting first on the grid: `grid = 1` in `fact_race_result`. This works for all seasons from 1950. Shared cars can give one driver two rows with `grid = 1` in one race, so count driver poles and team poles with `count(DISTINCT race_id)`, not `count(*)`. The fastest qualifier (`position = 1` in `fact_qualifying`) is usually the same driver, but grid penalties can make them different, and qualifying data starts in 1994.

## DNF (did not finish)

A DNF is a retirement without classification: `position_text = 'R'`. Disqualifications (D), exclusions (E), withdrawals (W), failures to qualify (F) and unclassified finishers (N) are not counted as DNF. A driver who retires late can still be classified, with a `position`, and is then not a DNF. Shared cars can give one driver two retirements in one race, so count the races a driver did not finish with `count(DISTINCT race_id)`.

## Race entries and starts

A row in `fact_race_result` is an entry, not always a start. To count starts, exclude `position_text IN ('F', 'W')` (failed to qualify, withdrawn). Count races with `count(DISTINCT race_id)`.

## Championship points and champions

The official season points and rank come from the standing tables at the last round of the year. The champion has `position = 1` there. Do not sum race points for this: sprint points are missing from race results, and before 1991 only a driver's best results counted.

## Fastest lap

The fastest lap of a race is `fastest_lap_rank = 1` in `fact_race_result`. It is available from 2004.
