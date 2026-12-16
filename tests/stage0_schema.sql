-- Database schema for the Rural Hospital Financial Simulator.
--
-- Rule: every table that holds hospital data has a hospital_id column,
-- and every key includes it. This keeps each hospital's data separable
-- from day one, so a later move to a multi-hospital server database
-- (for example PostgreSQL with row-level security) is contained.
--
-- Identifiers (CCN, report IDs, worksheet/line/column codes) are TEXT
-- so leading zeros are never lost.

CREATE TABLE IF NOT EXISTS hospitals (
    hospital_id   TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    ccn           TEXT,            -- CMS Certification Number
    state         TEXT,
    hospital_type TEXT,            -- e.g. 'Critical Access Hospital'
    is_sample     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMP NOT NULL DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS cost_report_headers (
    hospital_id     TEXT NOT NULL REFERENCES hospitals (hospital_id),
    report_id       TEXT NOT NULL,
    fiscal_year_begin DATE NOT NULL,
    fiscal_year_end   DATE NOT NULL,
    status          TEXT NOT NULL, -- e.g. 'submitted', 'settled'
    version         INTEGER NOT NULL DEFAULT 1,
    source          TEXT NOT NULL, -- where the data came from
    created_at      TIMESTAMP NOT NULL DEFAULT current_timestamp,
    PRIMARY KEY (hospital_id, report_id)
);

-- One row per cost report cell (worksheet / line / column), the
-- "universal cost report database" design from the roadmap.
CREATE TABLE IF NOT EXISTS cost_report_cells (
    hospital_id    TEXT NOT NULL,
    report_id      TEXT NOT NULL,
    worksheet_code TEXT NOT NULL,
    line_code      TEXT NOT NULL,
    column_code    TEXT NOT NULL,
    value_numeric  DOUBLE,
    value_text     TEXT,
    source         TEXT NOT NULL,
    PRIMARY KEY (hospital_id, report_id, worksheet_code, line_code, column_code),
    FOREIGN KEY (hospital_id, report_id)
        REFERENCES cost_report_headers (hospital_id, report_id)
);

CREATE SEQUENCE IF NOT EXISTS import_log_seq;

CREATE TABLE IF NOT EXISTS import_log (
    import_id    BIGINT PRIMARY KEY DEFAULT nextval('import_log_seq'),
    hospital_id  TEXT NOT NULL REFERENCES hospitals (hospital_id),
    source_file  TEXT NOT NULL,
    rows_loaded  INTEGER NOT NULL,
    status       TEXT NOT NULL,   -- 'success' or 'error'
    message      TEXT,
    imported_at  TIMESTAMP NOT NULL DEFAULT current_timestamp
);
