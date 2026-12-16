# Data model

All tables live in one DuckDB file (`data/simulator.duckdb` by default,
or the path in the `TRC_DB_PATH` environment variable). The schema is in
[`storage/schema.sql`](../storage/schema.sql).

| Table | One row per | Key |
|---|---|---|
| `hospitals` | hospital | `hospital_id` |
| `cost_report_headers` | cost report (hospital + fiscal year + version) | `hospital_id, report_id` |
| `cost_report_cells` | cost report cell (worksheet, line, column) | `hospital_id, report_id, worksheet_code, line_code, column_code` |
| `import_log` | file load | `import_id` (plus `hospital_id`) |
| `cost_report_dictionary` | named figure (e.g. net patient revenue) | `item_id` (not hospital data; shared) |

Cost report cells imported from CMS keep the raw HCRIS codes:
`worksheet_code` is the 7-character `WKSHT_CD` (for example `G300000` for
Worksheet G-3), and `line_code` / `column_code` are the 5-character
`LINE_NUM` / `CLMN_NUM` (`00300` is line 3; `00201` is line 2.01). Text
cells such as Worksheet A cost center names (column `00000`) are stored
in `value_text`. `report_id` is `HCRIS-<RPT_REC_NUM>`, with `-v2`, `-v3`
added if CMS re-releases the same report. HCRIS leaves out cells whose
value is zero, so a missing cell means zero or blank.

## Rules

1. **Every record carries `hospital_id`.** It is part of every key and
   every query filter. The `storage.Database` class refuses to run a
   query without one.
2. **Only `storage/` talks to the database.** Screens and calculations
   call `Database` methods, never DuckDB directly.
3. **Identifiers are text.** CCNs, report IDs and worksheet/line/column
   codes keep their leading zeros (`00100`, not `100`).
4. **Never overwrite silently.** Loading the same cell twice is an error.
   New report versions get a new `report_id` or `version`.
5. **Every load is logged** in `import_log`.

## Why this matters later

DuckDB is a good fit for a single-hospital prototype. If other TRC
hospitals upload data, a server database (for example PostgreSQL with
row-level security) can enforce "each login sees only its hospital's
rows" as a second layer of protection. Because every row already has a
`hospital_id` and all access is in `storage/`, that move should be
contained to one folder rather than a rewrite.
