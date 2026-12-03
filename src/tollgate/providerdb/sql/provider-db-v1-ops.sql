-- A03 addendum to provider-db-v1.sql: operations tables of the Hausmeister (update system).
CREATE TABLE schedule (                                  -- per source; default daily on the server, adjustable per provider
  provider_id TEXT NOT NULL, source_id TEXT NOT NULL, interval_s INTEGER NOT NULL DEFAULT 86400,
  enabled INTEGER NOT NULL DEFAULT 1, tier TEXT NOT NULL DEFAULT 'T2',   -- T1 machine-readable | T2 human-readable page
  PRIMARY KEY (provider_id, source_id));
CREATE TABLE source_health (
  provider_id TEXT NOT NULL, source_id TEXT NOT NULL, last_ok_at TEXT, last_try_at TEXT,
  consecutive_failures INTEGER NOT NULL DEFAULT 0, stale INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (provider_id, source_id));
CREATE TABLE update_run (
  run_id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, trigger TEXT NOT NULL CHECK (trigger IN ('schedule','manual','start')),
  provider_id TEXT NOT NULL, source_id TEXT NOT NULL,
  outcome TEXT NOT NULL,        -- unchanged | applied | held | invalid | unreachable | needs_review
  fetch_id INTEGER, rev_id INTEGER, detail TEXT);
CREATE TABLE held_change (                               -- valid but implausible/unconfirmed changes; NOT applied to current data
  held_id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, table_name TEXT NOT NULL, row_key TEXT NOT NULL,
  new_data TEXT NOT NULL, reason TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'held' CHECK (state IN ('held','applied','rejected')));
CREATE TABLE update_event (                              -- what TollGate shows (U07)
  event_id INTEGER PRIMARY KEY, run_id INTEGER, level TEXT NOT NULL CHECK (level IN ('info','change','anomaly','problem')),
  kind TEXT NOT NULL, provider_id TEXT, ref TEXT, message TEXT NOT NULL, created_at TEXT NOT NULL, ack_at TEXT);
