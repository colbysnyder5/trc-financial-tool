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

-- ---------------------------------------------------------------------
-- Stage 1 additions. Written so they also upgrade a Stage 0 database
-- in place (ADD COLUMN IF NOT EXISTS), without losing anything.
-- ---------------------------------------------------------------------

-- Extra facts about where a cost report came from (CMS HCRIS fields).
ALTER TABLE cost_report_headers ADD COLUMN IF NOT EXISTS ccn TEXT;
ALTER TABLE cost_report_headers ADD COLUMN IF NOT EXISTS status_code TEXT;     -- HCRIS RPT_STUS_CD
ALTER TABLE cost_report_headers ADD COLUMN IF NOT EXISTS processed_date DATE;  -- HCRIS PROC_DT
ALTER TABLE cost_report_headers ADD COLUMN IF NOT EXISTS npr_date DATE;        -- HCRIS NPR_DT
ALTER TABLE cost_report_headers ADD COLUMN IF NOT EXISTS source_file TEXT;

-- What a worksheet / line / column means. Not hospital data, so no
-- hospital_id: the same dictionary applies to every hospital. Refreshed
-- from config/cost_report_dictionary.csv every time the app starts.
CREATE TABLE IF NOT EXISTS cost_report_dictionary (
    item_id          TEXT PRIMARY KEY,  -- internal variable name, e.g. net_patient_revenue
    label            TEXT NOT NULL,
    category         TEXT NOT NULL,
    worksheet_code   TEXT NOT NULL,     -- HCRIS WKSHT_CD, e.g. G300000
    worksheet_label  TEXT NOT NULL,     -- as printed on the form, e.g. G-3
    line_code        TEXT NOT NULL,
    column_code      TEXT NOT NULL,
    data_type        TEXT NOT NULL,     -- currency, count, ratio, text
    description      TEXT,
    source_reference TEXT NOT NULL,     -- where the coordinate came from
    verification     TEXT NOT NULL      -- how far it has been checked
);
