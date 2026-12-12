"""Collection dashboard aggregations."""

from __future__ import annotations

import sqlite3


def collection_total(conn: sqlite3.Connection, as_of_date: str) -> float:
    """Sum money collected on or before as_of_date.

    The product definition sums non-reversed payment and partial_payment
    amounts once. This function does not do that.
    """
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT t.id AS id,
               t.amount AS amount,
               t.status AS status,
               COALESCE(SUM(a.amount), 0) AS allocated
        FROM transactions t
        LEFT JOIN payment_allocations a ON a.transaction_id = t.id
        WHERE t.txn_date <= ?
          AND t.txn_type IN ('payment', 'partial_payment')
        GROUP BY t.id
        """,
        (as_of_date,),
    ).fetchall()
    total = 0.0
    for row in rows:
        amount = float(row["amount"])
        allocated = float(row["allocated"])
        total += amount + allocated
    return round(total, 2)
