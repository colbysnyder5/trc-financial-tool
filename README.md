# Rural Hospital Financial Simulator (prototype)

A prototype tool for modeling the finances of critical access hospitals
(CAHs): starting from Medicare cost reports, then testing what-if
scenarios such as "what does a $1M expense cut really save?"

This is **Stage 1** of the development roadmap: the app imports Mason
Health's public Medicare cost reports from CMS and displays them, with
every number traceable to its worksheet, line and column. It does not do
any reimbursement calculations yet (that is Stage 2).

> **Data rule:** this repository holds **fictional sample data only**.
> Do not add Mason Health data, PHI, payer contract rates, or any other
> nonpublic information here until an approved, secure environment exists.
> Public CMS cost report (HCRIS) data is fine.

## Load Mason Health's cost reports (Stage 1)

Start the app (see below), then:

1. Click **Data Management** in the sidebar.
2. Leave the CCN as **501336** (Mason General Hospital & Family of Clinics).
3. Leave **Download from CMS** selected and click **Download and preview**.
   Each year's file is about 100 MB and covers every US hospital, so this
   takes a few minutes the first time. Files are kept in `data/hcris/` so
   they are only downloaded once.
4. Check the preview (fiscal years, status, number of cells) and click
   **Save to database**.
5. Choose **Mason Health** in the sidebar's Hospital list. The
   **Dashboard** shows the headline figures; the **Cost Report Viewer**
   shows every figure with its worksheet, line and column, the
   reconciliation checks, and a browser for every worksheet as filed.

You can do the same from a terminal:

```bash
python -m ingestion.import_hcris
```

If the download is blocked (some networks block cms.gov downloads),
download `HOSP10FY2024.ZIP` (and other years) by hand from the
[CMS Hospital 2552-2010 page](https://www.cms.gov/data-research/statistics-trends-and-reports/cost-reports/hospital-2552-2010-form),
put the files in `data/hcris/`, and choose **A ZIP already saved on this
computer** instead.

### What Stage 1 adds

- **Importer** (`ingestion/hcris.py`, `ingestion/import_hcris.py`): reads
  the CMS HCRIS RPT, NMRC and ALPHA files, keeps only the chosen
  hospital's rows, previews them, and saves them. A report that is
  already stored is never overwritten; a re-released report (for example
  once it is settled) is stored as a new version next to the old one.
- **Cost report dictionary** (`config/cost_report_dictionary.csv`): about
  40 key figures (revenue, expenses, net income, beds, days, FTEs,
  charges, uncompensated care, balance sheet) with their exact worksheet,
  line and column, where that coordinate came from, and how far it has
  been verified.
- **Cost Report Viewer**: key figures with their sources, reconciliation
  checks (totals recomputed from their parts), every worksheet laid out
  like the form, and a year-by-year comparison.
- The sample hospitals now use real HCRIS codes, so they display through
  the same screens. An existing Stage 0 database is upgraded
  automatically.

**Still to do in Stage 1:** confirm each dictionary coordinate against
Mason's printed cost report (and update the `verification` column), and
add the Medicare settlement worksheets (E series) for CAHs to the
dictionary once verified.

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
- Automated tests (55 as of Stage 1), run on every change by GitHub.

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
| `ingestion/` | Loading files into the database, including the CMS HCRIS importer |
| `reporting/` | Labels stored cells using the dictionary, and runs the reconciliation checks |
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
