import pytest

from ingestion.load_sample_data import load_sample_data
from storage import Database


@pytest.fixture
def empty_db(tmp_path):
    db = Database(tmp_path / "test.duckdb")
    db.initialize()
    return db


@pytest.fixture
def sample_db(empty_db):
    load_sample_data(empty_db)
    return empty_db


# ----------------------------------------------------------------------
# A tiny, made-up file in the real CMS HCRIS layout (no header rows,
# RPT / NMRC / ALPHA CSVs inside one ZIP). CCN 990001 is fictional; a
# second fictional hospital (990002) is included to prove filtering.
# ----------------------------------------------------------------------
import zipfile  # noqa: E402

FAKE_CCN = "990001"
OTHER_CCN = "990002"

FAKE_RPT = [
    # RPT_REC_NUM, CTRL, PRVDR_NUM, NPI, STUS, FY_BGN, FY_END, PROC_DT, ...
    "700001,2,990001,,1,01/01/2023,12/31/2023,05/20/2024,N,N,,,,05/01/2024,F,,,04/30/2024",
    "700002,2,990002,,1,01/01/2023,12/31/2023,05/20/2024,N,N,,,,05/01/2024,F,,,04/30/2024",
    "700003,2,990001,,3,01/01/2022,12/31/2022,08/01/2024,N,N,,,,07/15/2024,F,07/10/2024,,05/31/2023",
]


def _nmrc(rec, gross, allow, opex, other_inc, other_exp, beds):
    net = gross - allow
    n5 = net - opex
    return [
        f"{rec},G300000,00100,00100,{gross}",
        f"{rec},G300000,00200,00100,{allow}",
        f"{rec},G300000,00300,00100,{net}",
        f"{rec},G300000,00400,00100,{opex}",
        f"{rec},G300000,00500,00100,{n5}",
        f"{rec},G300000,02500,00100,{other_inc}",
        f"{rec},G300000,02600,00100,{n5 + other_inc}",
        f"{rec},G300000,02800,00100,{other_exp}",
        f"{rec},G300000,02900,00100,{n5 + other_inc - other_exp}",
        f"{rec},S300001,01400,00200,{beds}",
        f"{rec},S300001,01400,00800,3650",
        f"{rec},S300001,01400,00600,2000",
        f"{rec},S300001,01400,01000,210.55",
        f"{rec},A000000,00500,00700,6000000",
        f"{rec},A000000,03000,00700,7500000",
        f"{rec},A000000,20000,00100,20000000",
        f"{rec},A000000,20000,00200,15000000",
        f"{rec},A000000,20000,00300,35000000",
    ]


FAKE_NMRC = (
    _nmrc(700001, 80000000, 45000000, 34000000, 900000, 100000, 25)
    + _nmrc(700002, 1, 0, 1, 0, 0, 9)
    + _nmrc(700003, 75000000, 42000000, 32500000, 800000, 50000, 25)
)
FAKE_ALPHA = [
    "700001,S200001,00300,00100,FICTIONAL TEST HOSPITAL",
    "700001,A000000,00500,00000,ADMINISTRATIVE & GENERAL",
    "700001,A000000,03000,00000,ADULTS & PEDIATRICS",
    "700002,S200001,00300,00100,OTHER FICTIONAL HOSPITAL",
    "700003,S200001,00300,00100,FICTIONAL TEST HOSPITAL",
]


@pytest.fixture
def fake_hcris_zip(tmp_path):
    path = tmp_path / "HOSP10FY2023.ZIP"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("HOSP10_2023_RPT.CSV", "\n".join(FAKE_RPT) + "\n")
        zf.writestr("HOSP10_2023_NMRC.CSV", "\n".join(FAKE_NMRC) + "\n")
        zf.writestr("HOSP10_2023_ALPHA.CSV", "\n".join(FAKE_ALPHA) + "\n")
    return path
