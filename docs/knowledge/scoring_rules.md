# Scoring rules by era

How many points Formula 1 awarded in each period. The `points` column already holds what each driver scored.

## Points for a race win: summary

A Grand Prix win was worth 8 points from 1950 to 1960, 9 points from 1961 to 1990, 10 points from 1991 to 2009, and 25 points from 2010. These are the values without bonuses. The highest race score in the data is higher in some seasons: 9 in 1950 to 1959 (fastest lap bonus), 26 in 2019 to 2024 (fastest lap bonus) and 50 in 2014 (double points).

Sources: https://www.planetf1.com/news/explained-f1-points-system-and-how-drivers-earned-points-in-the-past and https://en.wikipedia.org/wiki/List_of_Formula_One_World_Championship_points_scoring_systems

## 1950 to 1960: 8 points for a win

From 1950 to 1959 the top five scored 8, 6, 4, 3, 2, and the fastest lap earned 1 point. In 1960 the fastest lap point was dropped and sixth place scored instead: 8, 6, 4, 3, 2, 1.

Sources: https://www.planetf1.com/news/explained-f1-points-system-and-how-drivers-earned-points-in-the-past and https://www.formula1.com/en/latest/article/bonus-point-to-be-awarded-for-fastest-lap-in-2019.4gwBT6QW1NR1AlrlzAkKSP

## 1961 to 1990: 9 points for a win

In the 1960s, 1970s and 1980s, up to 1990, a race win was worth 9 points. The top six drivers scored 9, 6, 4, 3, 2, 1. The constructors' championship did not always use the same values.

Sources: https://www.planetf1.com/news/explained-f1-points-system-and-how-drivers-earned-points-in-the-past and https://en.wikipedia.org/wiki/List_of_Formula_One_World_Championship_points_scoring_systems

## Before 1991: only the best results counted

Until 1990, a driver's championship total used only a limited number of best results, so it can be lower than the sum of the race points. The limit was 4 results in 1950 to 1953, 5 in 1954 to 1957, 6 in 1958, 5 in 1959, 5 in 1961, 1962 and 1966, 6 in 1963 to 1965, and 11 in 1981 to 1990. From 1967 to 1980 it changed almost every year. Example from the data: in 1988 Prost scored 105 race points but only 87 counted, and Senna was champion with 90 of 94.

Sources: https://www.planetf1.com/news/explained-f1-points-system-and-how-drivers-earned-points-in-the-past and https://en.wikipedia.org/wiki/List_of_Formula_One_World_Championship_points_scoring_systems

## 1991 to 2002: 10 points for a win

In the 1990s and early 2000s, from 1991 to 2002, a race win was worth 10 points. The top six scored 10, 6, 4, 3, 2, 1, and all results counted.

Source: https://www.planetf1.com/news/explained-f1-points-system-and-how-drivers-earned-points-in-the-past

## 2003 to 2009: 10 points for a win, top eight score

A win was still worth 10 points. The top eight scored 10, 8, 6, 5, 4, 3, 2, 1.

Source: https://www.planetf1.com/news/explained-f1-points-system-and-how-drivers-earned-points-in-the-past

## From 2010: 25 points for a win

The top ten score 25, 18, 15, 12, 10, 8, 6, 4, 2, 1.

Source: https://www.planetf1.com/news/explained-f1-points-system-and-how-drivers-earned-points-in-the-past

## 2014 double points at the last race

In 2014 only, the last race of the season (Abu Dhabi) awarded double points, so the winner scored 50.

Sources: https://www.skysports.com/f1/news/12433/9065961/f1-regulations-change-double-points-to-be-awarded-in-the-final-race-of-the-season and https://www.motorsport.com/f1/news/controversy-explodes-with-new-double-points-finale/444010/

## Fastest lap bonus point, 1950 to 1959 and 2019 to 2024

One point went to the fastest lap from 1950 to 1959. In the 1950s the point was split when several drivers set the same time. It returned in 2019 for a driver who also finished in the top ten, and was removed from 2025.

Sources: https://www.formula1.com/en/latest/article/bonus-point-to-be-awarded-for-fastest-lap-in-2019.4gwBT6QW1NR1AlrlzAkKSP, https://www.fia.com/news/championship-point-fastest-race-lap-returns-formula-1 and https://www.formula1.com/en/latest/article/fastest-lap-point-to-be-scrapped-in-2025-after-latest-fia-world-motor-sport.4pUjDzWnGRN7KVWENLc1BY

## Sprint points, from 2021

In 2021 only the top three of a sprint scored: 3, 2, 1. From 2022 the top eight score 8, 7, 6, 5, 4, 3, 2, 1. Sprint points count for the championship and are stored in `fact_sprint_result`, not in race results.

Source: https://www.formula1.com/en/latest/article/formula-1-to-hold-three-sprint-events-in-2022-with-more-points-on-offer.4UXmrMDm6We04ZFlW0Ieo9 (the 2021 values 3, 2, 1 are also what the data shows)

## Exceptions: half points for shortened races

Six races awarded half points, so the winner scored less than usual: Spain 1975 and Austria 1975 (4.5), Monaco 1984 (4.5), Australia 1991 (5), Malaysia 2009 (5) and Belgium 2021 (12.5).

Sources: https://www.the-race.com/formula-1/the-five-other-times-half-points-were-awarded-in-f1.md and https://www.fia.com/news/f1-verstappen-takes-half-points-victory-spa-francorchamps-washout

## Exceptions: shared drives in the 1950s

Until 1957, drivers who shared a car split its points. From 1958 shared drives scored no points. So some winners in the data have 4 or 5 points (France 1951, Argentina 1956, Britain 1957). Shared fastest laps give odd values such as 8.5, or 8.14 at the 1954 British Grand Prix, where seven drivers shared the bonus point.

Sources: https://en.wikipedia.org/wiki/List_of_Formula_One_World_Championship_points_scoring_systems and https://www.formula1.com/en/latest/article/bonus-point-to-be-awarded-for-fastest-lap-in-2019.4gwBT6QW1NR1AlrlzAkKSP
