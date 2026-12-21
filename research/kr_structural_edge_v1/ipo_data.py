"""DART 공시 원문에서 공모주 사실표(inputs/ipo_facts.csv)를 만든다. 가격·수익률은 읽지 않는다.

입력: document.xml ZIP 폴더 3개
  perf/  증권발행실적보고서 (청약 건수·수량, 일반 배정, 균등/비례 배정, 일정)
  fix/   [발행조건확정]증권신고서 (희망밴드, 확정공모가) - 청약 개시 전에 공시된 마지막 문서
  band/  fix 문서에 밴드가 없을 때 그 직전 증권신고서
사용: python ipo_data.py WORK/dart inputs/ipo_facts.csv
"""
from __future__ import annotations

import csv
import html
import json
import re
import sys
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

DATE = re.compile(r"(20\d\d)\s*[.년\-/]\s*(\d{1,2})\s*[.월\-/]\s*(\d{1,2})")
AMOUNT = r"([\d,]{3,10})\s*원?"


def text(path):
    out = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            b = z.read(n)
            try:
                t = b.decode("utf-8")
            except UnicodeDecodeError:
                t = b.decode("cp949", "replace")
            t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
            t = html.unescape(re.sub(r"<[^>]+>", "|", t)).replace("&cr;", " ").replace("\xa0", " ").replace("\u3000", " ")
            out.append(re.sub(r"[ |]*\|[ |]*", "|", re.sub(r"\s+", " ", t)))
    return " ".join(out)


def num(x):
    if x is None or not re.search(r"\d", x):
        return None
    try:
        return float(re.sub(r"[^\d.]", "", x))
    except ValueError:
        return None


def dates(s):
    return ["%s-%02d-%02d" % (a, int(b), int(c)) for a, b, c in DATE.findall(s)]


def perf(path):
    s = text(path)
    r = {"rcept_perf": Path(path).stem}
    i = s.find("발행 개요")
    head = s[i:i + 400] if i >= 0 else s[:1500]
    r["ipo"] = "기업공개" in head and "신주인수권증서)" not in s[s.find("청약 및 배정현황"):][:600]
    if not r["ipo"]:
        return r
    r["spac_doc"] = "기업인수목적" in s[:700] or "스팩" in s[:700]        # 합병 뒤 사명이 바뀐 스팩
    a = s.find("청약 및 납입일정")
    sched = dates(s[a:a + 500])[:3]
    r["sub_start"], r["sub_end"], r["pay_date"] = (sched + [None] * 3)[:3]
    r["market"] = "KOSPI" if "유가증권" in s[a:a + 160] else "KOSDAQ"
    b = s.find("청약 및 배정현황")
    m = re.search(r"\|(일반투자자|일반청약자|일반 투자자|일반 청약자|일반공모|일반)[^|]{0,20}\|((?:[^|]*\|){10})", s[b:b + 3000])
    if m:
        c = [num(x) for x in m.group(2).split("|")[:10]]
        r.update(init_q=c[0], sub_n=c[2], sub_q=c[3], sub_amt=c[4], al_n=c[6], al_q=c[7], al_amt=c[8])
        if r["sub_n"] and r["sub_q"] and r["sub_n"] > r["sub_q"]:   # 건수·수량 칸이 뒤바뀐 문서
            r["swapped"] = 1
            r["sub_q"], r["sub_n"] = r["sub_n"], r["al_n"]
    t = s[b:b + 6000]
    m = re.search(r"\|균등 ?(?:방식)?(?:배정)?[^|]{0,12}\|([\d,]+|-)\|([\d.,]+ ?%?|-)", t)
    r["eq_raw"] = None if not m else (0.0 if m.group(1) == "-" else num(m.group(1)))
    r["eq_pct"] = num(m.group(2)) if m else None
    m = re.search(r"\|비례 ?(?:방식)?(?:배정)?[^|]{0,12}\|([\d,]+|-)\|", t)
    r["pr_raw"] = None if not m else (0.0 if m.group(1) == "-" else num(m.group(1)))
    j = s.find("증권교부일")
    u = s[j:j + 900]
    g = re.search(r"상장 ?(?:예정)?일|매매개시", u)
    r["list_date"] = (dates(u[g.start():g.start() + 250]) or [None])[0] if g else None
    return r


def band(path):
    s = text(path)
    pairs = Counter((int(a.replace(",", "")), int(c.replace(",", ""))) for a, c in re.findall(
        r"희망 ?공모[^|]{0,60}?[|(: ]+" + AMOUNT + r"\s*[~∼～\-–]\s*" + AMOUNT, s) if a.strip(",") and c.strip(","))
    loose = Counter((int(a.replace(",", "")), int(c.replace(",", ""))) for a, c in re.findall(
        AMOUNT + r"\s*[~∼～]\s*" + AMOUNT, s) if a.strip(",") and c.strip(","))
    good = lambda ctr: [k for k, _ in ctr.most_common() if k[0] >= 500 and k[0] < 1_000_000 and 1.02 < k[1] / k[0] < 2.2]
    k = good(pairs) or good(loose)
    fin = Counter(int(x.replace(",", "")) for x in re.findall(r"확정 ?공모가(?:액|격)?[^|\d]{0,25}\|? ?([\d,]{3,10})\s*원", s) if x.strip(","))
    return {"rcept": Path(path).stem, "band": k[0] if k else None, "final": fin.most_common(1)[0][0] if fin else None}


FIELDS = ("corp_code corp stock_code market spac regime sub_start sub_end pay_date list_date offer_price price_basis al_q sub_n sub_q "
          "eq_q eq_basis pr_q band_lo band_hi band_state rcept_perf rcept_fix rcept_band").split()


def build(work, out):
    work = Path(work)
    c001 = {x["rcept_no"]: x for x in json.loads((work / "c001.json").read_text())}
    fix_map, band_map = (json.loads((work / f).read_text()) for f in ("fix_map.json", "band_map.json"))
    files = sorted((work / "perf").glob("*.zip"))
    with ProcessPoolExecutor(4) as ex:
        docs = list(ex.map(perf, files, chunksize=20))
        bands = {r["rcept"]: r for r in ex.map(band, sorted((work / "fix").glob("*.zip")) + sorted((work / "band").glob("*.zip")), chunksize=10)}
    groups = {}
    for r in docs:
        if r["ipo"]:
            c = c001[r["rcept_perf"]]
            r.update(corp_code=c["corp_code"], corp=c["corp_name"], stock_code=c["stock_code"].strip(), amended="정정" in c["report_nm"])
            groups.setdefault(c["corp_code"], []).append(r)
    rows, log = [], Counter(documents=len(docs), ipo_documents=sum(r["ipo"] for r in docs), issuers=len(groups))
    complete = lambda r: bool(r.get("al_q") and r.get("sub_n") and r.get("al_amt") and r.get("sub_start"))
    for cc, v in groups.items():
        v.sort(key=lambda r: r["rcept_perf"])
        r = ([x for x in v if complete(x) and not x["amended"]] or [x for x in v if complete(x)] or [None])[0]
        if r is None:
            log["dropped_unparsed"] += 1
            continue
        fx = bands.get(fix_map.get(cc) or "", {})
        bd = bands.get(band_map.get(cc) or "", {})
        implied = r["al_amt"] / r["al_q"]
        fin = fx.get("final")
        price, basis = implied, "ALLOTTED_AMOUNT_OVER_QUANTITY"
        if fin and abs(fin / implied - 1) > 0.005 and r["sub_q"] and min(abs(r["sub_amt"] / r["sub_q"] / fin - q) for q in (1.0, 0.5)) < 0.005:
            price, basis = float(fin), "CONFIRMED_PRICE_DOCUMENT"       # 배정금액 칸 오기 (예: 넥스트칩·이노테크)
        eq, eb = r["eq_raw"], "STATED"
        if eq and eq > r["al_q"] * 1.001:
            eq, eb = (r["al_q"], "STATED_ALL_EQUAL") if (r["eq_pct"] or 0) >= 99.9 else (None, eb)
        if eq is None:
            eq, eb = (r["al_q"] / 2, "ASSUMED_HALF") if r["sub_start"] >= "2021-01-20" else (0.0, "PROPORTIONAL_ONLY")
        sub_q = r["sub_q"] or 0
        if sub_q < 10 * r["sub_n"] or (abs(sub_q / r["al_q"] - 1) < 0.001 and r["al_q"] >= 0.999 * (r["init_q"] or r["al_q"])):
            sub_q = 0                       # 청약수량 칸에 배정수량이 들어간 문서 (실제 미달이면 일반 배정분 자체가 줄어 있다)
            log["sub_q_unusable"] += 1
        b = fx.get("band") or bd.get("band")
        state = "" if not b else "ABOVE" if price > b[1] * 1.0001 else "TOP" if price > b[1] * 0.9999 else "BELOW"
        spac = r["spac_doc"] or "기업인수목적" in r["corp"] or "스팩" in r["corp"]
        listing = r["list_date"] if r["list_date"] and r["list_date"] > (r["sub_end"] or r["sub_start"]) else ""   # 원문 오기는 공란
        rows.append(dict(corp_code=cc, corp=r["corp"], stock_code=r["stock_code"], market=r["market"], spac=int(spac),
                         regime="EQUAL" if eq > 0 else "PROPORTIONAL", sub_start=r["sub_start"], sub_end=r["sub_end"], pay_date=r["pay_date"],
                         list_date=listing, offer_price=round(price, 2), price_basis=basis, al_q=int(r["al_q"]), sub_n=int(r["sub_n"]),
                         sub_q=int(sub_q), eq_q=round(eq, 1), eq_basis=eb if eq > 0 else "PROPORTIONAL_ONLY", pr_q=round(r["al_q"] - eq, 1),
                         band_lo=b[0] if b else "", band_hi=b[1] if b else "", band_state=state, rcept_perf=r["rcept_perf"],
                         rcept_fix=fix_map.get(cc) or "", rcept_band=band_map.get(cc) or ""))
    rows.sort(key=lambda r: (r["sub_start"], r["corp_code"]))
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    log["rows"] = len(rows)
    print(dict(log))


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
