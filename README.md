# Rural Hospital Financial Simulator (prototype)

A prototype tool for modeling the finances of critical access hospitals
(CAHs): starting from Medicare cost reports, then testing what-if
scenarios such as "what does a $1M expense cut really save?"

This is **Stage 0** of the development roadmap: a working app shell, a
database, made-up sample data, and automated tests. It does not do any
financial calculations yet.

> **Data rule:** this repository holds **fictional sample data only**.
> Do not add Mason Health data, PHI, payer contract rates, or any other
> nonpublic information here until an approved, secure environment exists.
> Public CMS cost report (HCRIS) data is fine.

## What's in Stage 0

- A browser app (Streamlit) with the planned navigation: Dashboard, Data
  Management, Reimbursement, Assumptions, Scenarios, Financial Forecast.
  The first two show sample data; the rest are labeled placeholders.
- A local database (DuckDB) with tables for hospitals, cost reports, cost
  report cells, and an import log. **Every table carries a `hospital_id`**,
  and every database function requires one, so hospitals' data stays
  separate from day one.
- Two fictional sample hospitals ("Sample Valley" and "Sample Ridge") so
  you can see the app working and confirm their data never mixes.
- 28 automated tests, run on every change by GitHub.

## Run it on your computer

You need **Python 3.12** (or newer) and **Git**. In VS Code, open a
terminal in this folder and run:

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

**Mac or Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

Your browser opens at <http://127.0.0.1:8501>. The first time, the app
creates `data/simulator.duckdb` and fills it with the sample hospitals.
The app is only reachable from your own computer.

To rebuild the sample database from scratch:

```bash
python -m ingestion.load_sample_data --reset
```

## Run the tests

```bash
python -m pytest
```

(Use `.\.venv\Scripts\python.exe -m pytest` on Windows.) All tests
should pass. They check, among other things, that asking for one
hospital's data never returns another hospital's.

## Project layout

| Folder | What goes there |
|---|---|
| `app.py` | Starts the app |
| `ui/` | Screens (display only, no calculations) |
| `storage/` | **The only code that talks to the database.** A later move to PostgreSQL only changes this folder. |
| `ingestion/` | Loading files into the database (Stage 1 adds the CMS HCRIS importer) |
| `models/` | Financial calculations (empty until Stage 2) |
| `config/` | Data mappings and rules |
| `sample_data/` | Fictional CSV files used for development |
| `data/` | Your local database. Never committed. |
| `outputs/` | Scenario results and reports. Never committed. |
| `tests/` | Automated tests |
| `docs/` | Data model and methodology notes |

The roadmap names the screens folder `app/`; it is `ui/` here so it
does not clash with `app.py`.

## About the sample data

Both hospitals, every number, and the CCNs (`FAKE01`, `FAKE02`) are made
up. The worksheet, line, and column codes are shaped like CMS-2552-10
identifiers but are **illustrative, not verified**. Stage 1 replaces
them with a verified cost report dictionary built from public CMS data.

## Next: Stage 1

Import public HCRIS cost report files (RPT, NMRC, ALPHNMRC) for a real
hospital, store them in `cost_report_cells`, and show a traceable cost
report viewer. See [docs/data_model.md](docs/data_model.md).
