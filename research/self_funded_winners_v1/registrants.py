"""Stage 1d (second half): registrant, industry code and common-stock screen for every CUSIP that is ever large."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pandas as pd

from issuers import name_key

ROOT = Path(os.environ["SFW_CACHE"])
FUND = re.compile(r"\b(?:ISHARES?|I ?SHARES|SPDRS?|SPYDERS?|VANGUARD|POWERSHARES|PROSHARES|INVESCO (?:QQQ|EXCH|ACT|DB|S&P)|WISDOMTREE|ETFS?|ETN|"
                  r"INDEX(?: TR| FD| SHS)|UNIT SER|DIAMONDS TR|HOLDRS|HLDRS|NASDAQ 100 TR|NASDAQ-100|QQQ|SELECT SECTOR|SCHWAB STRATEGIC|FIRST TR EXCH|"
                  r"DIREXION|GLOBAL X|JPMORGAN EXCH|J P MORGAN EXCH|DIMENSIONAL ETF|PIMCO ETF|ARK ETF|VANECK|MARKET VECTORS|CLAYMORE|RYDEX|GUGGENHEIM|"
                  r"BARCLAYS (?:BK|BANK|GBL)|STREETTRACKS|STREET ?TRACKS|SPROTT PHYS|MIDCAP SPDR|SP(?:DR)? S&P|S&P ?(?:500|400|DEP)|EXCHANGE.TRADED|"
                  r"GRAYSCALE|FIDELITY (?:COVINGTON|MERRIMACK|WISE)|FIDELITY SELECT|PACER FDS|EA SERIES|WORLD GOLD TR|GOLD TR|BITCOIN|ETHEREUM|"
                  r"VAN ?ECK|FLEXSHARES|FRANKLIN TEMPLETON ETF|GOLDMAN SACHS ETF|AMERICAN CENTY ETF|CAPITAL GROUP|BLACKROCK ETF|XTRACKERS|"
                  r"DETROIT STR TR|POWERSHS|FIRST TR VALUE|CLOSED END|INCOME FD|MUN(?:I|ICIPAL)? .*FD|FDS?|FUNDS?)\b", re.I)
FIN_NAME = re.compile(r"\b(?:FIRST TENN|AMERICAN CAP LTD|ALLIED CAP|KNIGHT.TRIMARK|BANK|BANC\w*|BANCORP|BK|FINL|FINANCIAL|FINANCE|INS|INSURANCE|ASSURANCE|REIT|RLTY|REALTY|PPTYS?|PROPERTIES|PROPERTY|"
                      r"TRUST|MTG|MORTGAGE|CAPITAL|SVGS|SAVINGS|REINS\w*|RE GROUP)\b", re.I)


def flat_profiles(source: Path) -> pd.DataFrame:
    out = ROOT / "registrants.parquet"
    if out.exists():
        return pd.read_parquet(out)
    rows = []
    d = pd.read_parquet(source, columns=["cik", "identity", "classification"])
    for cik, ident, cls in zip(d["cik"], d["identity"], d["classification"]):
        sic = (cls or {}).get("sic_code")
        former = ident.get("former_names")
        rows.append((str(cik).zfill(10), ident.get("name") or "", "", "", sic))
        for f in former if former is not None else []:
            rows.append((str(cik).zfill(10), f.get("name") or "", str(f.get("from") or f.get("from_date") or ""), str(f.get("to") or f.get("to_date") or ""), sic))
    flat = pd.DataFrame(rows, columns=["cik", "name", "from", "to", "sic"])
    flat["key"] = flat["name"].map(name_key)
    flat.to_parquet(out)
    return flat


CLASS_WORDS = re.compile(r"\s{2,}.*$|\b(COM(?:MON)?(?: STOCK| STK| SHS?| NEW)?|SHS?|CL(?:ASS)? [A-Z]|ORD|CAP(?:ITAL)? STK|CMN|EQUITY|STOCK)\b.*$")


def strip_class(issuer: str) -> str:
    s = re.sub(r"^\W*D(?=\s+[A-Z&])", "", (issuer or "").upper()).strip(" *\"'")
    cut = CLASS_WORDS.sub("", s).strip()
    return cut or s


def resolve(large: pd.DataFrame, votes: pd.DataFrame, flat: pd.DataFrame) -> pd.DataFrame:
    """large: cusip, issuer (most common label), names (set). Returns one row per CUSIP with ranked registrants."""
    operating = flat[flat["sic"].notna() & (flat["sic"] != "") & (flat["sic"] != "0000")]
    by_key = operating[operating["key"].str.len() >= 3].groupby("key")["cik"].agg(lambda x: list(dict.fromkeys(x)))
    names_of = flat.groupby("cik")["key"].agg(set)
    sic_of = flat.drop_duplicates("cik").set_index("cik")["sic"]
    v = votes.assign(six=votes["cusip"].str[:6])
    exact = v.groupby(["cusip", "cik"]).size()
    six = v.groupby(["six", "cik"]).size()
    out = []
    for r in large.itertuples():
        keys = {name_key(strip_class(n)) for n in r.names}
        score: dict[str, float] = {}
        for table, key, weight in ((exact, r.cusip, 2.0), (six, r.cusip[:6], 1.0)):
            if key in table.index.get_level_values(0):
                for cik, n in table.loc[key].items():
                    score[cik] = score.get(cik, 0) + weight * n
        total = sum(score.values())
        for cik in list(score):  # the holder's own CIK sometimes stands in the subject field
            same = names_of.get(cik, set())
            hit = bool(keys & same) or any(a.split()[0] == b.split()[0] for a in keys if a for b in same if b)
            score[cik] = score[cik] / total + (1.0 if hit else 0.0) + (0.0 if sic_of.get(cik) in (None, "", "0000") else 0.3)
        how = "13DG"
        if not score or max(score.values()) < 0.8:
            for k in keys:
                for cik in by_key.get(k, []):
                    score[cik] = score.get(cik, 0) + 1.0
                    how = "NAME"
        ranked = sorted(score, key=lambda c: (-score[c], c))
        ranked = [c for c in ranked if score[c] >= 0.5 * score[ranked[0]]][:4]
        out.append((r.cusip, r.issuer, ";".join(ranked), sic_of.get(ranked[0]) if ranked else None, how if ranked else "NONE"))
    return pd.DataFrame(out, columns=["cusip", "issuer", "ciks", "sic", "how"])


RECEIPT = re.compile(
    r"\bA\.?D\.?[RS]S?\b|\bAMER(?:ICAN|N)? DEP|\bDEP(?:OSITARY|OSTRY)? (?:SH|RCPT|RECEIPT)|\b(?:SPON|SPONSORED|SPN) (?:ADR|GDR|GLB)|\bG\.?D\.?R\b",
    re.I)


def main(top: int = 900) -> None:
    flat = flat_profiles(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT)
    votes = pd.read_parquet(ROOT / "cusip_votes.parquet")
    parts = []
    for path in sorted((ROOT / "quarters").glob("price-*.parquet")):
        p = pd.read_parquet(path)
        p = p[p["valid"]].nlargest(top, "value")
        parts.append(p[["cusip", "issuer", "adr", "value"]])
    seen = pd.concat(parts)
    large = seen.groupby("cusip").agg(issuer=("issuer", lambda x: x.value_counts().index[0]), names=("issuer", set), adr=("adr", "median"),
                                      peak=("value", "max")).reset_index()
    got = resolve(large, votes, flat).merge(large[["cusip", "adr", "peak"]], on="cusip")
    sic = pd.to_numeric(got["sic"], errors="coerce").fillna(0)
    label = got["issuer"].map(lambda s: re.sub(r"^\W*D\s+", "", s or ""))
    got["fund"] = label.str.contains(FUND) & ~sic.between(100, 5999) & ~sic.between(7000, 8999) & ~sic.between(6000, 6411) | sic.isin([6221, 6722, 6726])
    # most tables omit the ADR mark, so the printed title counts too: a receipt when most quarters' usual title says so
    titled = seen.assign(x=seen["issuer"].fillna("").str.contains(RECEIPT)).groupby("cusip")["x"].mean()
    got["depositary"] = (got["adr"] > 0.5) | (got["cusip"].map(titled) > 0.5)
    got["financial"] = sic.between(6000, 6799) | ((sic == 0) & label.str.contains(FIN_NAME))
    got.to_parquet(ROOT / "securities.parquet")
    print(got["how"].value_counts().to_dict(), "fund", int(got["fund"].sum()), "adr", int(got["depositary"].sum()), "fin", int(got["financial"].sum()), len(got))


if __name__ == "__main__":
    main()
