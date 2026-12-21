"""원천 수집. DART_API_KEY는 환경변수로만 읽고 출력하지 않는다. 이미 받은 파일은 건너뛴다.

python fetch.py dart-list  WORK/dart          # list.json 지분증권(C001) 2015-01~ → c001.json
python fetch.py dart-docs  WORK/dart          # 실적보고서·발행조건확정·밴드 문서 ZIP (fix_map.json, band_map.json 포함)
python fetch.py yahoo      WORK/yi SYMBOLS.txt # chart v8 일별 원 응답
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DART = "https://opendart.fss.or.kr/api/"


def get(url, headers=None, tries=5):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
        except OSError:
            pass
        time.sleep(2 * (k + 1))
    raise RuntimeError("수집 실패(재시도 소진)")          # 주소를 찍지 않는다: 키가 들어 있다


def dart_list(out):
    key, rows, day = os.environ["DART_API_KEY"], {}, dt.date(2015, 1, 1)
    while day <= dt.date.today():
        end, page = min(day + dt.timedelta(days=85), dt.date.today()), 1
        while True:
            q = urllib.parse.urlencode(dict(crtfc_key=key, bgn_de=f"{day:%Y%m%d}", end_de=f"{end:%Y%m%d}", pblntf_detail_ty="C001",
                                            last_reprt_at="N", page_no=page, page_count=100))
            j = json.loads(get(DART + "list.json?" + q))
            if j["status"] not in ("000", "013"):
                raise RuntimeError("DART 상태 " + j["status"])
            rows.update({r["rcept_no"]: r for r in j.get("list", [])})
            if page >= int(j.get("total_page", 1)):
                break
            page += 1
        day = end + dt.timedelta(days=1)
    (out / "c001.json").write_text(json.dumps(sorted(rows.values(), key=lambda r: r["rcept_no"]), ensure_ascii=False))
    print(len(rows))


def docs(ids, folder):
    key = os.environ["DART_API_KEY"]
    folder.mkdir(parents=True, exist_ok=True)

    def one(i):
        p = folder / f"{i}.zip"
        if p.exists():
            return "have"
        b = get(f"{DART}document.xml?crtfc_key={key}&rcept_no={i}")
        if not b or b[:2] != b"PK":
            return "absent"                                # 014: 원문 파일 없음
        p.write_bytes(b)
        return "ok"

    with ThreadPoolExecutor(5) as ex:
        print(folder.name, dict(collections.Counter(ex.map(one, ids))))


def dart_docs(out):
    from research.kr_structural_edge_v1 import ipo_data as I
    c001 = json.loads((out / "c001.json").read_text())
    docs([x["rcept_no"] for x in c001 if "증권발행실적보고서" in x["report_nm"]], out / "perf")
    by = collections.defaultdict(list)
    for x in c001:
        by[x["corp_code"]].append(x)
    corp = {x["rcept_no"]: x["corp_code"] for x in c001}
    fix = {}
    for p in sorted((out / "perf").glob("2*.zip")):
        cc = corp[p.stem]
        if p.stem < "2021" or cc in fix:
            continue
        r = I.perf(p)
        if r["ipo"] and not r["spac_doc"] and r["sub_start"]:
            c = [x["rcept_no"] for x in by[cc] if "발행조건확정" in x["report_nm"] and x["rcept_dt"] <= r["sub_start"].replace("-", "")]
            fix[cc] = max(c) if c else None
    (out / "fix_map.json").write_text(json.dumps(fix))
    docs([v for v in fix.values() if v], out / "fix")
    band = {}
    for cc, v in fix.items():
        if v and (out / "fix" / f"{v}.zip").exists() and not I.band(out / "fix" / f"{v}.zip")["band"]:
            c = [x["rcept_no"] for x in by[cc] if x["rcept_no"] < v and "증권신고서" in x["report_nm"]
                 and not any(w in x["report_nm"] for w in ("첨부", "발행조건확정"))]
            if c:
                band[cc] = max(c)
    (out / "band_map.json").write_text(json.dumps(band))
    docs(list(band.values()), out / "band")


def yahoo(out, symbols):
    out.mkdir(parents=True, exist_ok=True)
    end = int(time.time()) + 86400

    def one(s):
        p = out / f"{s}.json"
        if p.exists():
            return "have"
        b = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(s)}?period1=0&period2={end}&interval=1d&events=div%2Csplits",
                {"User-Agent": "Mozilla/5.0"})
        if b is None:
            return "none"
        p.write_bytes(b)
        return "ok"

    with ThreadPoolExecutor(8) as ex:
        print(dict(collections.Counter(ex.map(one, symbols))))


if __name__ == "__main__":
    mode, folder = sys.argv[1], Path(sys.argv[2])
    folder.mkdir(parents=True, exist_ok=True)
    if mode == "dart-list":
        dart_list(folder)
    elif mode == "dart-docs":
        dart_docs(folder)
    else:
        yahoo(folder, Path(sys.argv[3]).read_text().split())
