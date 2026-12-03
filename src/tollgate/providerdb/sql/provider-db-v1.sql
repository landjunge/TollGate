-- TollGate provider database v1 (A01 design; SQLite/PostgreSQL-neutral SQL).
-- One schema for server and local offline copy. NO secrets, NO personal usage data.
-- Versioning: every fact row is valid for revisions [rev_from, rev_to); rev_to IS NULL = current.
-- Sync cursor = revision.rev_id (monotonic). Delta = rows/changes with rev > client cursor.

CREATE TABLE schema_info (k TEXT PRIMARY KEY, v TEXT NOT NULL);          -- schema_version, record_schema

CREATE TABLE revision (                                                  -- one row per committed update batch
  rev_id       INTEGER PRIMARY KEY,                                      -- monotonic; sync cursor
  created_at   TEXT NOT NULL,                                            -- UTC ISO-8601
  actor        TEXT NOT NULL,                                            -- 'hausmeister' | 'import' | 'manual:<id>'
  reason       TEXT NOT NULL,
  batch_sha256 TEXT                                                      -- hash over the change set (integrity)
);

CREATE TABLE provider (
  provider_id TEXT PRIMARY KEY,
  kind        TEXT NOT NULL,                                             -- api | cli | gateway | mixed
  rev_from    INTEGER NOT NULL REFERENCES revision(rev_id)
);

CREATE TABLE source (                                                    -- where a fact came from
  source_id         TEXT NOT NULL,
  provider_id       TEXT NOT NULL REFERENCES provider(provider_id),
  url               TEXT NOT NULL,
  kind              TEXT NOT NULL,                                       -- official_docs | official_page | changelog | machine_directory | third_party
  update_mechanism  TEXT,
  rev_from          INTEGER NOT NULL DEFAULT 1,                          -- sync: row appears in the delta of this revision
  PRIMARY KEY (provider_id, source_id)
);

CREATE TABLE source_fetch (                                              -- raw retrieval evidence (hash chain)
  fetch_id       INTEGER PRIMARY KEY,
  provider_id    TEXT NOT NULL,
  source_id      TEXT NOT NULL,
  retrieved_at   TEXT NOT NULL,
  http_status    INTEGER,
  content_sha256 TEXT,                                                   -- NULL only for legacy rows (R05 finding 1)
  prev_sha256    TEXT,                                                   -- previous fetch of same source -> change detection
  FOREIGN KEY (provider_id, source_id) REFERENCES source(provider_id, source_id)
);

-- Common columns of all fact tables (status = official|measured|derived|unknown; never estimated):
--   status, source_ids (JSON array of source_id), checked_at, rev_from, rev_to, data (JSON: full v1 record)
CREATE TABLE access (
  row_id INTEGER PRIMARY KEY, provider_id TEXT NOT NULL REFERENCES provider(provider_id),
  kind TEXT NOT NULL, name TEXT, auth TEXT NOT NULL, automation_terms TEXT,
  status TEXT NOT NULL CHECK (status IN ('official','measured','derived','unknown')), source_ids TEXT NOT NULL, checked_at TEXT, rev_from INTEGER NOT NULL, rev_to INTEGER, data TEXT NOT NULL);

CREATE TABLE model (
  row_id INTEGER PRIMARY KEY, provider_id TEXT NOT NULL REFERENCES provider(provider_id),
  model_id TEXT NOT NULL, capabilities TEXT, context_tokens INTEGER, max_output_tokens INTEGER,
  lifecycle_state TEXT, retire_on TEXT, successor TEXT,
  status TEXT NOT NULL CHECK (status IN ('official','measured','derived','unknown')), source_ids TEXT NOT NULL, checked_at TEXT, rev_from INTEGER NOT NULL, rev_to INTEGER, data TEXT NOT NULL);

CREATE TABLE plan (
  row_id INTEGER PRIMARY KEY, provider_id TEXT NOT NULL REFERENCES provider(provider_id),
  plan_id TEXT NOT NULL, price_amount TEXT, currency TEXT, price_unit TEXT, included TEXT,
  status TEXT NOT NULL CHECK (status IN ('official','measured','derived','unknown')), source_ids TEXT NOT NULL, checked_at TEXT, rev_from INTEGER NOT NULL, rev_to INTEGER, data TEXT NOT NULL);

CREATE TABLE price (                                                     -- one row per model x component x tier
  row_id INTEGER PRIMARY KEY, provider_id TEXT NOT NULL REFERENCES provider(provider_id),
  model_id TEXT NOT NULL, component TEXT NOT NULL, quality_tier TEXT NOT NULL DEFAULT '',
  variant TEXT NOT NULL DEFAULT '',                                      -- stable key slug for price variants (fast mode, 1h cache, batch); '' = base price. conditions = free text only
  amount TEXT,                                                           -- decimal string, NULL = unknown
  currency TEXT, unit TEXT, conditions TEXT, min_topup TEXT, credit_expiry TEXT, tax_note TEXT, discounts TEXT,
  status TEXT NOT NULL CHECK (status IN ('official','measured','derived','unknown')), source_ids TEXT NOT NULL, checked_at TEXT, rev_from INTEGER NOT NULL, rev_to INTEGER, data TEXT NOT NULL,
  CHECK ((amount IS NULL) = (status = 'unknown')));

CREATE TABLE limit_rule (
  row_id INTEGER PRIMARY KEY, provider_id TEXT NOT NULL REFERENCES provider(provider_id),
  scope TEXT NOT NULL, scope_id TEXT NOT NULL DEFAULT '', metric TEXT NOT NULL, win TEXT, value REAL, reset_rule TEXT, hard_budget_support INTEGER,
  status TEXT NOT NULL CHECK (status IN ('official','measured','derived','unknown')), source_ids TEXT NOT NULL, checked_at TEXT, rev_from INTEGER NOT NULL, rev_to INTEGER, data TEXT NOT NULL);

CREATE TABLE usage_interface (
  row_id INTEGER PRIMARY KEY, provider_id TEXT NOT NULL REFERENCES provider(provider_id),
  kind TEXT NOT NULL, endpoint TEXT, freshness TEXT, reliability TEXT, own_measurement_needed INTEGER,
  status TEXT NOT NULL CHECK (status IN ('official','measured','derived','unknown')), source_ids TEXT NOT NULL, checked_at TEXT, rev_from INTEGER NOT NULL, rev_to INTEGER, data TEXT NOT NULL);

CREATE TABLE operations_fact (                                           -- privacy/region + MEASURED quality; official and measured stay apart
  row_id INTEGER PRIMARY KEY, provider_id TEXT NOT NULL REFERENCES provider(provider_id),
  topic TEXT NOT NULL,                                                   -- privacy | measured
  model_id TEXT, task_class TEXT,
  status TEXT NOT NULL CHECK (status IN ('official','measured','derived','unknown')), source_ids TEXT NOT NULL, checked_at TEXT, rev_from INTEGER NOT NULL, rev_to INTEGER, data TEXT NOT NULL);

CREATE TABLE change_log (                                                -- append-only history; delta feed
  change_id   INTEGER PRIMARY KEY,
  rev_id      INTEGER NOT NULL REFERENCES revision(rev_id),
  table_name  TEXT NOT NULL, row_key TEXT NOT NULL,                      -- natural key, e.g. 'claude|claude-fable-5-2|input|'
  op          TEXT NOT NULL CHECK (op IN ('insert','update','close')),
  old_data    TEXT, new_data TEXT,
  fetch_id    INTEGER REFERENCES source_fetch(fetch_id)                  -- evidence of the change
);

-- Current-row uniqueness (one open row per natural key)
CREATE UNIQUE INDEX u_model  ON model(provider_id, model_id)                                  WHERE rev_to IS NULL;
CREATE UNIQUE INDEX u_plan   ON plan(provider_id, plan_id)                                    WHERE rev_to IS NULL;
CREATE UNIQUE INDEX u_price  ON price(provider_id, model_id, component, quality_tier, variant, unit) WHERE rev_to IS NULL;
CREATE INDEX i_change_rev ON change_log(rev_id);
CREATE INDEX i_fetch_src ON source_fetch(provider_id, source_id, retrieved_at);

-- Current views (what clients read)
CREATE VIEW v_price AS SELECT * FROM price WHERE rev_to IS NULL;
CREATE VIEW v_model AS SELECT * FROM model WHERE rev_to IS NULL;
CREATE VIEW v_plan  AS SELECT * FROM plan  WHERE rev_to IS NULL;
