-- A04: client-only sync state (local offline copy). Server has schema_info.epoch instead.
CREATE TABLE sync_state (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  epoch TEXT,                                   -- server data epoch (changes on restore/rebuild)
  rev INTEGER NOT NULL DEFAULT 0,               -- last fully applied revision
  fetch_id INTEGER NOT NULL DEFAULT 0, event_id INTEGER NOT NULL DEFAULT 0,
  last_ok_at TEXT, last_try_at TEXT, consecutive_failures INTEGER NOT NULL DEFAULT 0, last_error TEXT);
INSERT INTO sync_state(id) VALUES (1);
