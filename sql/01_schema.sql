-- Warehouse tables. Every statement is safe to run again.
CREATE EXTENSION IF NOT EXISTS unaccent;

CREATE SCHEMA IF NOT EXISTS f1;

CREATE TABLE IF NOT EXISTS f1.dim_circuit (
    circuit_id  integer PRIMARY KEY,
    circuit_ref text    NOT NULL,
    name        text    NOT NULL,
    location    text    NOT NULL,
    country     text    NOT NULL,
    lat         numeric NOT NULL,
    lng         numeric NOT NULL,
    alt         integer
);

CREATE TABLE IF NOT EXISTS f1.dim_constructor (
    constructor_id  integer PRIMARY KEY,
    constructor_ref text    NOT NULL,
    name            text    NOT NULL,
    nationality     text    NOT NULL
);

CREATE TABLE IF NOT EXISTS f1.dim_driver (
    driver_id   integer PRIMARY KEY,
    driver_ref  text    NOT NULL,
    number      integer,
    code        text,
    forename    text    NOT NULL,
    surname     text    NOT NULL,
    dob         date    NOT NULL,
    nationality text    NOT NULL
);

CREATE TABLE IF NOT EXISTS f1.dim_race (
    race_id    integer PRIMARY KEY,
    year       integer NOT NULL,
    round      integer NOT NULL,
    circuit_id integer NOT NULL REFERENCES f1.dim_circuit,
    name       text    NOT NULL,
    race_date  date    NOT NULL
);

CREATE TABLE IF NOT EXISTS f1.dim_status (
    status_id integer PRIMARY KEY,
    status    text    NOT NULL
);

CREATE TABLE IF NOT EXISTS f1.fact_race_result (
    result_id          integer PRIMARY KEY,
    race_id            integer NOT NULL REFERENCES f1.dim_race,
    driver_id          integer NOT NULL REFERENCES f1.dim_driver,
    constructor_id     integer NOT NULL REFERENCES f1.dim_constructor,
    car_number         integer,
    grid               integer NOT NULL,
    position           integer,
    position_text      text    NOT NULL,
    position_order     integer NOT NULL,
    points             numeric(8,2) NOT NULL,
    laps               integer NOT NULL,
    race_time_ms       integer,
    fastest_lap_number integer,
    fastest_lap_ms     integer,
    status_id          integer NOT NULL REFERENCES f1.dim_status,
    fastest_lap_rank   integer,
    fastest_lap_speed  numeric(6,3)
);

CREATE TABLE IF NOT EXISTS f1.fact_sprint_result (
    result_id          integer PRIMARY KEY,
    race_id            integer NOT NULL REFERENCES f1.dim_race,
    driver_id          integer NOT NULL REFERENCES f1.dim_driver,
    constructor_id     integer NOT NULL REFERENCES f1.dim_constructor,
    car_number         integer,
    grid               integer NOT NULL,
    position           integer,
    position_text      text    NOT NULL,
    position_order     integer NOT NULL,
    points             numeric(8,2) NOT NULL,
    laps               integer NOT NULL,
    race_time_ms       integer,
    fastest_lap_number integer,
    fastest_lap_ms     integer,
    status_id          integer NOT NULL REFERENCES f1.dim_status
);

CREATE TABLE IF NOT EXISTS f1.fact_qualifying (
    qualify_id     integer PRIMARY KEY,
    race_id        integer NOT NULL REFERENCES f1.dim_race,
    driver_id      integer NOT NULL REFERENCES f1.dim_driver,
    constructor_id integer NOT NULL REFERENCES f1.dim_constructor,
    car_number     integer,
    position       integer,
    q1_ms          integer,
    q2_ms          integer,
    q3_ms          integer
);

CREATE TABLE IF NOT EXISTS f1.fact_pit_stop (
    race_id     integer NOT NULL REFERENCES f1.dim_race,
    driver_id   integer NOT NULL REFERENCES f1.dim_driver,
    stop        integer NOT NULL,
    lap         integer NOT NULL,
    duration_ms integer NOT NULL,
    PRIMARY KEY (race_id, driver_id, stop)
);

CREATE TABLE IF NOT EXISTS f1.fact_driver_standing (
    driver_standing_id integer PRIMARY KEY,
    race_id            integer NOT NULL REFERENCES f1.dim_race,
    driver_id          integer NOT NULL REFERENCES f1.dim_driver,
    points             numeric(8,2) NOT NULL,
    position           integer,
    position_text      text    NOT NULL,
    wins               integer NOT NULL
);

CREATE TABLE IF NOT EXISTS f1.fact_constructor_standing (
    constructor_standing_id integer PRIMARY KEY,
    race_id                 integer NOT NULL REFERENCES f1.dim_race,
    constructor_id          integer NOT NULL REFERENCES f1.dim_constructor,
    points                  numeric(8,2) NOT NULL,
    position                integer,
    position_text           text    NOT NULL,
    wins                    integer NOT NULL
);

-- Columns that are easy to misread.
COMMENT ON COLUMN f1.fact_race_result.grid IS
    'Starting position; 0 means a pit lane start or that the driver did not start.';
COMMENT ON COLUMN f1.fact_race_result.position IS
    'Finishing position; NULL when the driver was not classified.';
COMMENT ON COLUMN f1.fact_race_result.fastest_lap_speed IS
    'Average speed of this result''s fastest lap, in km/h.';
COMMENT ON COLUMN f1.fact_race_result.fastest_lap_rank IS
    'Rank of this result''s fastest lap within the race; 1 is the fastest of the race.';
COMMENT ON COLUMN f1.fact_sprint_result.grid IS
    'Starting position; 0 means a pit lane start or that the driver did not start.';
COMMENT ON COLUMN f1.fact_sprint_result.position IS
    'Finishing position in the sprint; NULL when the driver was not classified.';
COMMENT ON COLUMN f1.fact_pit_stop.duration_ms IS
    'Pit stop duration in milliseconds; can be very long, for example many minutes.';
COMMENT ON COLUMN f1.fact_driver_standing.points IS
    'Cumulative championship points after this race; do not sum across races.';
COMMENT ON COLUMN f1.fact_constructor_standing.points IS
    'Cumulative championship points after this race; do not sum across races.';
