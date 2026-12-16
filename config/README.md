# config

Data mappings and reimbursement rules live here.

- `sample_line_labels.csv`: plain-English labels for the fictional sample
  cells. The worksheet, line and column codes are illustrative only and have
  not been verified against CMS instructions. Stage 1 replaces this with a
  verified cost report dictionary.

Stage 1 files:

- `cost_report_dictionary.csv`: the cost report dictionary. One row per
  number the app shows by name (for example "Net patient revenue"), with the
  exact CMS worksheet code, line and column it comes from, the source of that
  coordinate, and how far it has been verified. Coordinates come from CMS's
  published Hospital Cost Report data dictionary; none has yet been checked
  against Mason Health's printed cost report. Update the `verification`
  column as each one is confirmed. The app reloads this file on every start.
- `hcris_worksheets.csv`: friendly names for HCRIS worksheet codes
  (`G300000` is Worksheet G-3) used by the worksheet browser. Codes not
  listed are still shown, by their raw code.
- `known_hospitals.csv`: public identifiers for hospitals the importer
  should recognize by CCN (Mason Health is CCN 501336).
