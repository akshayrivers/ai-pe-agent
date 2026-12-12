CREATE TABLE customers (
  id TEXT PRIMARY KEY,
  name TEXT,
  city TEXT,
  dpd INTEGER
);

CREATE TABLE loans (
  id TEXT PRIMARY KEY,
  customer_id TEXT,
  principal REAL,
  outstanding REAL,
  bucket TEXT
);

CREATE TABLE transactions (
  id TEXT PRIMARY KEY,
  loan_id TEXT,
  txn_type TEXT,
  amount REAL,
  status TEXT,
  txn_date TEXT,
  posted_at_utc TEXT
);

CREATE TABLE payment_allocations (
  id TEXT PRIMARY KEY,
  transaction_id TEXT,
  loan_id TEXT,
  amount REAL
);

CREATE TABLE call_attempts (
  id TEXT PRIMARY KEY,
  agent_id TEXT,
  customer_id TEXT,
  attempted_at TEXT,
  result TEXT,
  reason TEXT
);

CREATE TABLE agent_sessions (
  id TEXT PRIMARY KEY,
  agent_id TEXT,
  session_date TEXT,
  talk_seconds INTEGER,
  wrapup_seconds INTEGER,
  idle_seconds INTEGER,
  rpc INTEGER,
  ptp INTEGER,
  calls INTEGER
);

INSERT INTO customers (id, name, city, dpd) VALUES
  ('C88', 'Meera Iyer', 'Mumbai', 42),
  ('C91', 'Rahul Das', 'Pune', 15),
  ('C12', 'Anita Paul', 'San Jose', 8);

INSERT INTO loans (id, customer_id, principal, outstanding, bucket) VALUES
  ('L1', 'C88', 20000, 14000, 'B2'),
  ('L2', 'C91', 8000, 5000, 'B1'),
  ('L3', 'C12', 12000, 9000, 'B1'),
  ('L4', 'C88', 4000, 2500, 'B3');

INSERT INTO transactions (id, loan_id, txn_type, amount, status, txn_date, posted_at_utc) VALUES
  ('pay-1', 'L1', 'payment', 1000, 'posted', '2026-03-01', '2026-03-01T10:00:00Z'),
  ('pay-2', 'L2', 'partial_payment', 400, 'posted', '2026-03-02', '2026-03-02T11:00:00Z'),
  ('pay-3', 'L3', 'payment', 500, 'reversed', '2026-03-03', '2026-03-03T12:00:00Z'),
  ('pay-4', 'L4', 'partial_payment', 250, 'posted', '2026-03-04', '2026-03-04T09:30:00Z');

INSERT INTO payment_allocations (id, transaction_id, loan_id, amount) VALUES
  ('al-1', 'pay-2', 'L2', 400),
  ('al-2', 'pay-4', 'L4', 150),
  ('al-3', 'pay-4', 'L1', 100);

INSERT INTO call_attempts (id, agent_id, customer_id, attempted_at, result, reason) VALUES
  ('call-1', 'A12', 'C88', '2026-03-02T19:05:00+05:30', 'blocked', 'outside calling window 09:00-19:00'),
  ('call-2', 'A12', 'C91', '2026-03-02T18:42:00+05:30', 'allowed', '');

INSERT INTO agent_sessions (
  id, agent_id, session_date, talk_seconds, wrapup_seconds, idle_seconds, rpc, ptp, calls
) VALUES
  ('s1', 'A12', '2026-03-01', 2400, 600, 1000, 40, 10, 80),
  ('s2', 'A12', '2026-03-02', 2500, 900, 1200, 44, 12, 82),
  ('s3', 'A18', '2026-03-01', 2300, 600, 1000, 38, 10, 76),
  ('s4', 'A18', '2026-03-02', 2600, 900, 1200, 46, 12, 84);
