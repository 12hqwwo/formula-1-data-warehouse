import pytest

from f1_agent.agent.sql_guard import UnsafeSQL, check


@pytest.mark.parametrize(
    "q",
    [
        "SELECT 1",
        "SELECT 1;",
        "SELECT 1 UNION SELECT 2",
        "WITH a AS (SELECT 1 AS x) SELECT x FROM a",
    ],
)
def test_allows(q):
    check(q)


@pytest.mark.parametrize(
    "q",
    [
        "",
        "SELEC 1",
        "DELETE FROM f1.dim_driver",
        "SELECT 1; SELECT 2",
        "WITH a AS (DELETE FROM f1.dim_driver RETURNING *) SELECT * FROM a",
        "SELECT * INTO t FROM f1.dim_driver",
        "SELECT * FROM f1.dim_driver FOR UPDATE",
        "EXPLAIN SELECT 1",
        "SET statement_timeout = 0",
        # Further hostile input.
        "   ",
        ";",
        "-- only a comment",
        "SELECT 'unterminated",
        "SELECT " + "(" * 5000 + "1" + ")" * 5000,
        "SELECT 1; COMMIT",
        "WITH a AS (INSERT INTO t VALUES (1) RETURNING *) SELECT * FROM a",
        "WITH a AS (UPDATE t SET x = 1 RETURNING *) SELECT * FROM a",
        "SELECT * FROM (SELECT * FROM t FOR SHARE) AS s",
        "COPY t TO STDOUT",
    ],
)
def test_blocks(q):
    with pytest.raises(UnsafeSQL):
        check(q)
