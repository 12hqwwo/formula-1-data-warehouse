"""Accept only a single read query.

Defence in depth: the main protection is the read-only role f1_reader. This
check looks at the statement shape, not at which functions the query calls.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

FORBIDDEN = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Into, exp.Lock)


class UnsafeSQL(ValueError):
    """The query is not a single read-only SELECT."""


def check(query: str) -> None:
    """Raise UnsafeSQL unless the query is one SELECT (WITH and UNION allowed)."""
    try:
        statements = sqlglot.parse(query, read="postgres")
    except (SqlglotError, RecursionError) as error:
        raise UnsafeSQL(f"cannot parse the query: {error}") from error
    if len(statements) != 1 or not isinstance(statements[0], exp.Query):
        raise UnsafeSQL("only a single SELECT statement is allowed")
    found = statements[0].find(*FORBIDDEN)
    if found is not None:
        raise UnsafeSQL(f"{found.key.upper()} is not allowed in a query")
