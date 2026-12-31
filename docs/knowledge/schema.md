# Database schema

The warehouse is in the PostgreSQL schema `f1`. It holds Formula 1 World Championship data as star-style dimension and fact tables. The IDs are the ones from the source files.

## Dimension tables: drivers, teams, circuits, races

- `f1.dim_driver`: one row per driver (`driver_id`, `forename`, `surname`, `code`, `number`, `dob`, `nationality`).
- `f1.dim_constructor`: one row per team, called a constructor (`constructor_id`, `name`, `nationality`).
- `f1.dim_circuit`: one row per track (`circuit_id`, `name`, `location`, `country`, `lat`, `lng`, `alt`).
- `f1.dim_race`: one row per Grand Prix (`race_id`, `year`, `round`, `circuit_id`, `name`, `race_date`). The season is `year`.
- `f1.dim_status`: how a result ended (`status_id`, `status`), for example "Finished", "+1 Lap" or "Engine".

## Race result table

`f1.fact_race_result` has one row per result record of a main race, including drivers who did not qualify. Important columns:

- `race_id`, `driver_id`, `constructor_id`, `status_id`: links to the dimensions.
- `grid`: starting position. 0 means a pit lane start or that the driver never started.
- `position`: finishing position, NULL if not classified.
- `position_text`: the position as text, or a letter code (R retired, D disqualified, E excluded, W withdrawn, F failed to qualify, N not classified).
- `position_order`: sorting order, always filled.
- `points`: points scored in this race.
- `fastest_lap_ms`, `fastest_lap_rank`: the driver's fastest lap and its rank in the race.

The key is `result_id`. A driver can appear twice in one race (shared cars, 1950 to 1978).

## Sprint, qualifying and pit stop tables

- `f1.fact_sprint_result`: sprint races, with the same main columns as race results, but no `fastest_lap_rank` and no `fastest_lap_speed`. Sprints are not Grands Prix, so sprint winners are not race winners.
- `f1.fact_qualifying`: qualifying position and lap times `q1_ms`, `q2_ms`, `q3_ms` in milliseconds.
- `f1.fact_pit_stop`: one row per stop (`race_id`, `driver_id`, `stop`, `lap`, `duration_ms`).

## Championship standing tables

`f1.fact_driver_standing` and `f1.fact_constructor_standing` hold the championship table after each race: `points`, `position`, `wins`. The values are cumulative within a season, so never sum them across races. For a season total, take the row of the last round of that year.

## Joining tables

Join facts to `dim_race` on `race_id` to filter by season, to `dim_driver` on `driver_id` and to `dim_constructor` on `constructor_id`. Circuits are reached through `dim_race.circuit_id`. Driver full name is `forename || ' ' || surname`. The extension `unaccent` helps to match names with accents, such as Räikkönen.
