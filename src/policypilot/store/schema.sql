PRAGMA foreign_keys = ON;

  -- Logical identity of a document (stable across versions and file moves)
  CREATE TABLE IF NOT EXISTS document (
      doc_id  TEXT PRIMARY KEY,               -- POL-001, CPS-SOP-211, JA-114, WI-031, MEMO-2021-08, OB-2026-21, IA-2021-07, EML-008
      title   TEXT NOT NULL,                  -- document name
      type    TEXT NOT NULL CHECK (type IN (
                  'policy', 'standard', 'procedure', 'work_instruction',
                  'memo', 'minutes', 'report', 'customer_facing',
                  'training', 'law'))         -- work_instruction = WI / job aid; memo = memo / bulletin / email
  );

  -- One file on disk, as found by the walk
  CREATE TABLE IF NOT EXISTS physical_file (
      file_id        TEXT PRIMARY KEY,        -- uuid4 as text
      file_path      TEXT NOT NULL,    -- location of the file, relative to the data root
      sha256         TEXT NOT NULL,           -- content hash, to detect a changed source
      deleted_on     DATE,                    -- set when the file disappears; row is kept for history
      source_system  TEXT NOT NULL CHECK (source_system IN (
                         'PolicyHub', 'Disputes Ops Library', 'Consumer Compliance Committee',
                         'OpsWiki', 'Exchange archive', 'Shared drive', 'eCFR')),
      is_official    BOOLEAN NOT NULL,        -- derived from source_system at ingestion
      version_id     TEXT REFERENCES versions(version_id)   -- nullable: not every file maps to a version
  );
  CREATE UNIQUE INDEX IF NOT EXISTS physical_file_live_path  ON physical_file (file_path) WHERE deleted_on IS NULL;

  -- One version of a document
  CREATE TABLE IF NOT EXISTS versions (
      version_id             TEXT PRIMARY KEY,                           -- uuid4 as text
      doc_id                 TEXT NOT NULL REFERENCES document(doc_id),  -- document this version belongs to
      version                INTEGER NOT NULL CHECK (version > 0),
      valid_from             DATE,            -- change feed > file header > registry
      valid_to               DATE,            -- next version's valid_from, retire date, or NULL (current)
      owner                  TEXT,
      content_file_id        TEXT REFERENCES physical_file(file_id),     -- official file, or the unofficial copy if that's all there is
      supersedes_version_id  TEXT REFERENCES versions(version_id),       -- NULL for the first version; can cross doc_ids (DOP-xxx -> CPS-SOP-xxx)
      UNIQUE (doc_id, version),
      CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
  );

  -- Audit trail of every ingestion decision
  CREATE TABLE IF NOT EXISTS recon_log (
      log_id          INTEGER PRIMARY KEY AUTOINCREMENT,
      run_id          INTEGER NOT NULL REFERENCES runs,          -- separates the baseline run from M5 / change-feed / re-runs
      step            TEXT NOT NULL CHECK (step IN ('walk', 'registry', 'reconcile', 'link', 'change_feed')),
      path            TEXT,                   -- file path the decision is about
      field           TEXT,                   -- field being decided (valid_from, owner, title, ...)
      header_value    TEXT,                   -- value found in the file header
      registry_value  TEXT,                   -- value found in the registry
      chosen          TEXT,                   -- value picked from either header or registry  or a default
      reason          TEXT,                   -- why that value was chosen
      logged_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
      event_id        TEXT                    -- change event that produced this row; NULL for baseline
  );

  CREATE TABLE IF NOT EXISTS runs(
    run_id          INTEGER PRIMARY KEY AUTOINCREMENT, 
    started_at      DATE, 
    kind            TEXT NOT NULL CHECK (kind IN ('baseline', 'change_feed'))
  );



  CREATE TABLE IF NOT EXISTS chunks(
    chunk_id        INTEGER PRIMARY KEY AUTOINCREMENT, 
    version_id      TEXT NOT NULL REFERENCES versions(version_id), 
    seq             INTEGER NOT NULL,
    heading         TEXT NOT NULL,
    text            TEXT NOT NULL,
    embedding       BLOB,
    UNIQUE (version_id, seq)        
  );

  CREATE TABLE IF NOT EXISTS links(
    from_version_id     TEXT NOT NULL REFERENCES versions(version_id),
    to_doc_id           TEXT NOT NULL REFERENCES document(doc_id),
    kind                TEXT NOT NULL CHECK (kind IN ('mentions', 'changes', 'cites_regulation', 'retires', 'supersedes', 'supplement')),
    chunk_id            INTEGER NOT NULL REFERENCES chunks(chunk_id),
    UNIQUE (from_version_id, to_doc_id, kind)
  ); 

