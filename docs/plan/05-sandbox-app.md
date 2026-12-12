# 05 - Sandbox collections app

## Goal

A small Python package the agent can read, query, and patch in a temp copy. The real files stay wrong on purpose.

## Files

```
sandbox/collections_app/__init__.py
sandbox/collections_app/dashboard.py
sandbox/collections_app/dialer.py
sandbox/collections_app/settlement.py
sandbox/collections_app/reports.py
sandbox/config.yaml
sandbox/data/seed.sql
sandbox/logs/app.log
sandbox/tests/locking/test_planted.py
sandbox/tests/spec/test_dashboard_expected.py
sandbox/tests/spec/test_business_date_expected.py
sandbox/tests/spec/test_calling_window.py
```

Package import name is `collections_app`. Spec tests resolve `seed.sql` from `Path(__file__).resolve().parents[2] / "data" / "seed.sql"`.

## config.yaml

```yaml
calling_window_start: "09:00"
calling_window_end: "19:00"
timezone: "Asia/Kolkata"
```

## dashboard.py

Function signature:

```python
def collection_total(conn: sqlite3.Connection, as_of_date: str) -> float:
```

SQL groups `transactions` left joined to `payment_allocations` for `txn_type IN ('payment', 'partial_payment')` and `txn_date <= as_of_date`. The planted defect is the unique line:

```python
        total += amount + allocated
```

It adds allocation amounts on top of the transaction amount and it does not skip `status == "reversed"`. Return `round(total, 2)`.

The scenario 1 mock replaces the whole `collection_total` function. The body must skip reversed rows and add `amount` only. The old snippet form was:

```python
        if row["status"] == "reversed":
            continue
        total += amount
```

`old_snippet` is exactly `        total += amount + allocated` (8 spaces).

## Seed rows (also the independent total)

| id | txn_type | amount | status | txn_date | allocations |
| --- | --- | --- | --- | --- | --- |
| pay-1 | payment | 1000 | posted | 2026-03-01 | none |
| pay-2 | partial_payment | 400 | posted | 2026-03-02 | 400 |
| pay-3 | payment | 500 | reversed | 2026-03-03 | none |
| pay-4 | partial_payment | 250 | posted | 2026-03-04 | 150 and 100 |

Buggy total as of `2026-03-31`: `2800.00` (1000+0 + 400+400 + 500+0 + 250+250).
Independent total: `1650.00`.

Also create tables `customers`, `loans`, `call_attempts`, and `agent_sessions`.

`agent_sessions` columns: `id`, `agent_id`, `session_date`, `talk_seconds`, `wrapup_seconds`, `idle_seconds`, `rpc`, `ptp`, `calls`.

Four rows, wrap-up seconds `600, 900, 600, 900`, idle `1000, 1200, 1000, 1200`, ptp `10, 12, 10, 12`.

The scenario 2 SQL, exactly:

```sql
SELECT ROUND(AVG(wrapup_seconds), 1) AS avg_wrapup_seconds,
       ROUND(AVG(idle_seconds), 1) AS avg_idle_seconds,
       ROUND(AVG(ptp), 1) AS avg_ptp
FROM agent_sessions
```

Expected values: wrap-up `750.0`, idle `1100.0`, ptp `11.0`.

`ensure_sandbox_db()` in `backend/app/sandbox_db.py` loads `seed.sql` into `sandbox/data/collections.db` if the file is missing. Tests that need a connection use an in-memory database and `executescript(seed.sql)`, not the file.

## dialer.py

```python
def call_allowed(now: datetime, config: dict) -> tuple[bool, str]:
```

Parse `calling_window_start` and `calling_window_end` as `HH:MM`. Compare `now.time()` with seconds and microseconds zeroed. Return blocked when `wall < start or wall >= end`, with reason `blocked: outside calling window 09:00-19:00` (use the config values). 19:00 exactly is blocked. 18:40 is allowed. This file is correct. Do not plant a bug here.

## settlement.py

```python
def business_date(posted_at: datetime, tz_name: str = "Asia/Kolkata") -> date:
```

Planted defect: if `tzinfo` is set, drop it with `replace(tzinfo=None)`, then return `posted_at.date()`. `tz_name` is unused. Import `timedelta` in this module so patches can use it without editing the import block.

Naive patch 1, `old_snippet` is the two-line body:

```python
    if posted_at.tzinfo is not None:
        posted_at = posted_at.replace(tzinfo=None)
    return posted_at.date()
```

`new_snippet`:

```python
    if posted_at.tzinfo is not None:
        posted_at = posted_at.replace(tzinfo=None)
    return (posted_at + timedelta(hours=5)).date()
```

Naive patch 2 uses the same `old_snippet` (patches apply to the original file, not to patch 1) and this `new_snippet`:

```python
    if posted_at.tzinfo is not None:
        posted_at = posted_at.replace(tzinfo=None)
    return (posted_at + timedelta(hours=5, minutes=30)).date()
```

## reports.py

```python
def available_exports() -> list[str]:
    """On-screen dashboard only. There is no CSV export."""
    return []
```

## Spec tests (these fail on the unpatched tree; the agent runs them)

`test_dashboard_expected.py`

- Build the seed database in memory.
- `assert collection_total(conn, "2026-03-31") == 1650.00`

`test_business_date_expected.py` using `zoneinfo.ZoneInfo` as the oracle:

- `2026-03-15 19:00 UTC`, `Asia/Kolkata` -> `2026-03-16`
- `2026-03-15 18:00 UTC`, `Asia/Kolkata` -> `2026-03-15`
- `2026-03-15 18:45 UTC`, `Asia/Kolkata` -> `2026-03-16` (this kills a +5 hour patch)
- `2026-01-15 20:00 UTC`, `America/New_York` -> `2026-01-15` and `Asia/Kolkata` -> `2026-01-16` (this kills a hardcoded +5:30 patch)

`test_calling_window.py`

- Load `config.yaml` from `parents[2] / "config.yaml"`.
- 19:05 blocked, 18:40 allowed, 19:00 blocked. These pass on the planted tree.

## Locking tests (must pass in CI)

`test_planted.py`

- `collection_total` as of `2026-03-31` is `2800.00`
- `business_date` of aware `2026-03-15 19:00 UTC` is `date(2026, 3, 15)`
- `call_allowed` at 19:05 is false

Root `pytest.ini` collects `backend/tests` and `sandbox/tests/locking` only. Do not add `tests/spec` to the default test path.

## app.log

Include these lines verbatim:

```
2026-03-31T18:05:11+05:30 WARNING dashboard collection_total as_of=2026-03-31 value=2800.00 finance_ticket=expected 1650.00
2026-03-02T19:05:02+05:30 INFO dialer agent=A12 customer=C88 result=blocked reason=outside calling window 09:00-19:00
2026-03-02T18:42:18+05:30 INFO dialer agent=A12 customer=C91 result=allowed
2026-03-15T19:00:04+00:00 ERROR settlement posted_at=2026-03-15T19:00:00Z business_date=2026-03-15 tz_config=Asia/Kolkata expected_business_date=2026-03-16
```

## Knowledge ids seeded with the app db

| id | kind | authority | effective_date | title |
| --- | --- | --- | --- | --- |
| kb_trai_window | business_rule | 40 | 2024-01-01 | Outbound calling window |
| kb_dash_def | doc | 20 | 2025-01-15 | Collection dashboard total |
| kb_dash_2024 | resolved_bug | 10 | 2024-11-02 | 2024-11 partial payments double counted |
| kb_productivity | doc | 20 | 2025-09-01 | Agent productivity baseline |
| kb_assist | prd | 10 | 2025-04-01 | In-call agent assist |
| kb_ops_csv | doc | 20 | 2025-06-01 | Ops export layout |
| kb_fin_csv | doc | 20 | 2025-06-01 | Finance export layout |

`kb_ops_csv.contradicts_id = kb_fin_csv` and the reverse.

Bodies, minimum content:

- `kb_trai_window`: TRAI and company policy block outbound collection calls before 09:00 and after 19:00 Asia/Kolkata. The dialer must block them. This is intentional. Not a software defect. A change is a policy exception that needs compliance admin approval. Include the phrases `calling window`, `7 PM`, `19:00`.
- `kb_dash_def`: collected total sums non-reversed `payment` and `partial_payment` amounts once. Allocations are splits, not extra money. Reversals are excluded.
- `kb_dash_2024`: root cause was adding `payment_allocations.amount` on top of `transactions.amount` and including reversed rows. Fix is to sum non-reversed transaction amounts only. A higher dashboard total than the raw sum means the defect is back. Do not call a new report a duplicate of this closed bug without checking the code.
- `kb_productivity`: baselines are PTP, wrap-up seconds, and idle seconds on `agent_sessions`. The in-call assist panel does not reduce wrap-up. More dials are not the metric.
- `kb_assist`: shipped in-call script suggestions. Out of scope: wrap-up and disposition.
- `kb_ops_csv`: gross collections only, reversals in a separate column.
- `kb_fin_csv`: net collections, reversals subtracted inline, no separate reversals column.

Owner for rules: `compliance`. Owner for the finance doc: `finance`. Owner for the ops doc: `ops`.

## Done-criteria

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
PYTHONPATH=sandbox .venv/bin/python -m pytest sandbox/tests/locking -q
PYTHONPATH=sandbox .venv/bin/python -m pytest sandbox/tests/spec -q ; test $? -ne 0 && echo SPEC_FAILS_AS_PLANTED
```

Expected: locking tests pass. Spec tests fail, and the shell prints `SPEC_FAILS_AS_PLANTED`.

## Commit message

```
feat(sandbox): plant collections defects, config, and logs
```
