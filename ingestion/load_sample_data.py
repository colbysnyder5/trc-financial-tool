"""Load the made-up sample hospitals into the database.

Run from the project folder:

    python -m ingestion.load_sample_data            # load into data/simulator.duckdb
    python -m ingestion.load_sample_data --reset    # delete and rebuild first

All sample data is fictional. It is not Mason Health data and the
worksheet/line/column codes are illustrative, not verified CMS coordinates.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from storage import Database, default_db_path

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"
SAMPLE_SOURCE = "sample_data (fictional)"
TEXT_COLUMNS = {
    "hospital_id": str,
    "report_id": str,
    "worksheet_code": str,
    "line_code": str,
    "column_code": str,
    "ccn": str,
}


def _read(name: str) -> pd.DataFrame:
    # Read identifiers as text so leading zeros like "00100" survive.
    return pd.read_csv(SAMPLE_DIR / name, dtype=TEXT_COLUMNS, keep_default_na=False,
                       na_values={"value_numeric": [""]})


def load_sample_data(db: Database) -> dict[str, int]:
    """Load every sample hospital. Returns cell rows loaded per hospital."""
    db.initialize()
    hospitals = _read("hospitals.csv")
    headers = _read("cost_report_headers.csv")
    cells = _read("cost_report_cells.csv")
    cells["value_text"] = cells["value_text"].replace("", None)

    loaded: dict[str, int] = {}
    for h in hospitals.itertuples(index=False):
        db.add_hospital(h.hospital_id, h.name, h.ccn, h.state, h.hospital_type,
                        is_sample=True)
        for r in headers[headers.hospital_id == h.hospital_id].itertuples(index=False):
            db.add_cost_report(h.hospital_id, r.report_id, r.fiscal_year_begin,
                               r.fiscal_year_end, r.status, SAMPLE_SOURCE,
                               int(r.version))
        own_cells = cells[cells.hospital_id == h.hospital_id]
        count = db.add_cells(h.hospital_id, own_cells, SAMPLE_SOURCE)
        db.log_import(h.hospital_id, "sample_data/cost_report_cells.csv", count,
                      message="Fictional sample data for development")
        loaded[h.hospital_id] = count
    return loaded


def ensure_sample_data(db: Database) -> None:
    """Create and fill the database on first run if it is empty."""
    db.initialize()
    if db.list_hospitals().empty:
        load_sample_data(db)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default=None, help="Database file path (default: data/simulator.duckdb)")
    parser.add_argument("--reset", action="store_true",
                        help="Delete the database file before loading")
    args = parser.parse_args()

    db = Database(args.db)
    if args.reset and db.exists():
        db.path.unlink()
    db.initialize()
    if not db.list_hospitals().empty:
        print(f"{db.path} already has data. Use --reset to rebuild it.")
        return
    loaded = load_sample_data(db)
    for hospital_id, count in loaded.items():
        print(f"Loaded {count} sample cells for {hospital_id}")
    print(f"Database ready at {db.path}")


if __name__ == "__main__":
    main()
