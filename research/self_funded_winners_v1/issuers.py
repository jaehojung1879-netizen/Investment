"""Stage 1d: which SEC registrant issued a CUSIP.

Evidence, in order: (1) the CUSIP printed on Schedule 13D/13G cover pages together with the subject company's CIK,
(2) an exact normalised match between the issuer name in 13F tables and a registrant name or dated former name.
A CUSIP without either is left without a registrant (and therefore without a financing figure).
"""
from __future__ import annotations

import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from parse_13f import check_digit

ROOT = Path(os.environ["SFW_CACHE"])
RAW = re.compile(r"(?<![0-9A-Z])([0-9A-Z]{3}[ \-]{0,2}[0-9]{2}[0-9A-Z][ \-]{0,3}[0-9A-Z]{2}[ \-]{0,3}[0-9])(?![0-9A-Z])")
WORDS = {"CORPORATION": "CORP", "INCORPORATED": "INC", "COMPANY": "CO", "COMPANIES": "COS", "LIMITED": "LTD", "INTERNATIONAL": "INTL",
         "TECHNOLOGIES": "TECH", "TECHNOLOGY": "TECH", "COMMUNICATIONS": "COMM", "COMMUNICATION": "COMM", "COMMUNICATN": "COMM",
         "SYSTEMS": "SYS", "SYSTEM": "SYS", "PHARMACEUTICALS": "PHARMA", "PHARMACEUTICAL": "PHARMA", "INDUSTRIES": "IND", "INDS": "IND",
         "FINANCIAL": "FINL", "GROUP": "GRP", "GP": "GRP", "LABORATORIES": "LABS", "LAB": "LABS", "AMERICAN": "AMER", "AMERN": "AMER",
         "AMERICA": "AMER", "GENERAL": "GEN", "MANUFACTURING": "MFG", "PRODUCTS": "PRODS", "NATIONAL": "NATL", "RESOURCES": "RES",
         "ELECTRONICS": "ELECTRS", "SERVICES": "SVCS", "SERVICE": "SVC", "ENTERPRISES": "ENTS", "HOLDINGS": "HLDGS", "HOLDING": "HLDG",
         "STORES": "STORES", "SOLUTIONS": "SOLUTNS", "PETROLEUM": "PETE", "MOTORS": "MTRS", "MACHINES": "MACHS", "BUSINESS": "BUS"}
SUFFIX = {"CORP", "INC", "CO", "COS", "LTD", "PLC", "NV", "SA", "THE", "DEL", "NEW", "HLDGS", "HLDG", "GRP", "COM", "CL", "CLASS", "A", "B", "C",
          "COMMON", "STOCK", "STK", "SHS", "ORD", "CMN", "LLC", "LP", "DE", "NY", "PA", "CA", "MD", "NC", "OHIO", "TEX", "TX", "N", "V", "AND",
          "OF", "SHARES", "ORDINARY", "CAP", "CV", "USD", "NPV", "PAR", "MI", "MN", "NJ", "VA", "WASH", "WI", "GA", "FLA", "IND", "CDA",
          "HOLDCO", "SPN", "MASS", "CALIF", "MINN", "MICH", "PV", "$"}


def name_key(name: str) -> str:
    s = re.sub(r"/[A-Z]{2,3}/?|\(.*?\)", " ", (name or "").upper()).replace("&AMP;", "&").replace("'", "").replace(".COM", " COM ")
    parts = [WORDS.get(w, w) for w in re.sub(r"[^A-Z0-9 ]", " ", s.replace(".", "")).split()]
    core = [w for w in parts if w not in SUFFIX]
    return " ".join(core or parts)


def cover_cusips(text: str) -> set[str]:
    out, up = set(), text.upper()
    for m in re.finditer(r"CUSIP", up):
        window = up[max(0, m.start() - 160): m.end() + 110]
        for r in RAW.findall(window):
            c = re.sub(r"[^0-9A-Z]", "", r)
            if len(c) == 9 and check_digit(c[:8]) == c[8] and c[6:8].isdigit():
                out.add(c)
    return out


def one(path: Path) -> list[tuple]:
    d = pd.read_parquet(path)
    rows = []
    for r in d.itertuples():
        got = cover_cusips(r.text or "")
        if len(got) == 1:
            rows.append((got.pop(), r.cik, r.name, r.filed))
    return rows


if __name__ == "__main__":
    files = sorted((ROOT / "feed" / "sc13").glob("*.parquet"))
    done = {p.stem for p in (ROOT / "feed" / "done").glob("*.json")}
    with ProcessPoolExecutor(int(sys.argv[1])) as pool:
        rows = [r for part in pool.map(one, [f for f in files if f.stem in done], chunksize=8) for r in part]
    votes = pd.DataFrame(rows, columns=["cusip", "cik", "name", "filed"])
    votes.to_parquet(ROOT / "cusip_votes.parquet")
    print(len(files), "days", len(votes), "votes", votes["cusip"].nunique(), "cusips", votes["cik"].nunique(), "registrants")
