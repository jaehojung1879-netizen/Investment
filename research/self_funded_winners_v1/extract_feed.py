"""Stage 1a: pull the EDGAR filings this study needs out of a public copy of the EDGAR daily feed.

SEC refused this environment's address (HTTP 403 for a declared user agent), so the raw filings come from
the Hugging Face dataset `lfqian/sec-edgar-feed` (one parquet per feed day: accession, form, filer, filing
date, every document's original text). Each day file is downloaded once, hashed, filtered and deleted.
Resumable: a day whose marker exists is skipped. HTTP 429 is honoured by waiting, never by retry storms.
"""
from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import re
import sys
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import requests

DATASET = "lfqian/sec-edgar-feed"
REVISION = "dd2800af16681ab34cc5c49b0ac0e754a57bcb15"
ROOT = Path(os.environ["SFW_CACHE"])
OUT = ROOT / "feed"
FIN_FORMS = {"10-K", "10-K405", "10-KT", "10-Q", "10-QT", "10-KT405"}
FIN_LAST_YEAR = 2011  # later statements come from XBRL facts
SC13 = {"SC 13G", "SC 13G/A", "SC 13D", "SC 13D/A"}
EVENT_PREFIX = ("15-", "25", "SC TO", "SC 14D", "SC 13E3", "DEFM14", "PREM14", "S-4", "424B3", "8-K", "10-K", "10-Q",
                "NT 10-K", "15")
BANKRUPT = re.compile(r"chapter\s+(?:11|7)\b|bankruptcy", re.I)
MERGED = re.compile(r"right\s+to\s+receive|consummat\w+\s+(?:of\s+)?(?:the\s+)?(?:merger|acquisition)|completion\s+of\s+(?:the\s+)?"
                    r"(?:merger|acquisition)|effective\s+time\s+of\s+the\s+merger|became\s+a\s+wholly[- ]owned", re.I)


def download(name: str, target: Path) -> str:
    url = f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}/{name}"
    for attempt in range(60):
        try:
            with requests.get(url, stream=True, timeout=(20, 120)) as reply:
                if reply.status_code == 429:
                    time.sleep(min(300, int(reply.headers.get("Retry-After") or 0) or 45))
                    continue
                if reply.status_code != 200:
                    time.sleep(10 + 5 * attempt)
                    continue
                digest, size = hashlib.sha256(), 0
                with target.open("wb") as handle:
                    for chunk in reply.iter_content(1 << 20):
                        handle.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
            if size == int(reply.headers.get("Content-Length", size)):
                return digest.hexdigest()
        except requests.RequestException:
            time.sleep(5 + 5 * attempt)
    raise RuntimeError(f"DOWNLOAD_FAILED {name}")


def snippets(text: str) -> tuple[str, str]:
    head = re.sub(r"<[^>]+>", " ", text[:400_000])
    found = []
    for pattern in (BANKRUPT, MERGED):
        hit = pattern.search(head)
        found.append(re.sub(r"\s+", " ", head[max(0, hit.start() - 200): hit.end() + 300]) if hit else "")
    return found[0], found[1]


class Sink:
    """Append rows to one parquet per kind, flushing often so a deadline-day file never sits in memory."""

    def __init__(self, stem: str):
        self.stem, self.rows, self.size, self.writer, self.count = stem, {}, {}, {}, {}

    def add(self, kind: str, row: dict, size: int = 0) -> None:
        self.rows.setdefault(kind, []).append(row)
        self.size[kind] = self.size.get(kind, 0) + size
        self.count[kind] = self.count.get(kind, 0) + 1
        if self.size[kind] > 60_000_000 or len(self.rows[kind]) >= 20_000:
            self.flush(kind)

    def flush(self, kind: str) -> None:
        rows = self.rows.get(kind)
        if not rows:
            return
        if kind not in self.writer:
            path = OUT / kind / f"{self.stem}.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            self.writer[kind] = pq.ParquetWriter(path, SCHEMA[kind], compression="zstd", compression_level=6)
        self.writer[kind].write_table(pa.Table.from_pylist(rows, schema=SCHEMA[kind]), row_group_size=2000)
        self.rows[kind], self.size[kind] = [], 0

    def close(self) -> dict:
        for kind in list(self.rows):
            self.flush(kind)
        for writer in self.writer.values():
            writer.close()
        return {k: self.count.get(k, 0) for k in ("f13", "fin", "sc13", "events", "holdings")}


HEAD = [(k, pa.string()) for k in ("accession", "form", "cik")] + [("ciks", pa.list_(pa.string()))] + [
    (k, pa.string()) for k in ("name", "filed", "period")]
SCHEMA = {"f13": pa.schema(HEAD + [("doc", pa.string()), ("text", pa.large_string())]),
          "fin": pa.schema(HEAD + [("doc", pa.string()), ("text", pa.large_string())]),
          "sc13": pa.schema(HEAD + [("text", pa.string())]),
          "events": pa.schema(HEAD + [("bankrupt", pa.string()), ("merged", pa.string())]),
          "holdings": pa.schema([("accession", pa.string()), ("cusip", pa.string()), ("flag", pa.string()), ("a", pa.float64()),
                                 ("b", pa.float64()), ("issuer", pa.string()), ("lines", pa.int64()), ("form", pa.string()),
                                 ("cik", pa.string()), ("filed", pa.string()), ("period", pa.string())])}
DECODE_FROM = "20130101"  # from here on tables are decoded while reading and the raw text is not kept


def process(name: str) -> str:
    from parse_13f import parse_filing

    stem = Path(name).stem
    marker = OUT / "done" / f"{stem}.json"
    if marker.exists():
        return f"skip {stem}"
    started = time.time()
    tmp = OUT / "tmp" / f"{stem}.parquet"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    digest = download(name, tmp)
    sink = Sink(stem)
    file = pq.ParquetFile(tmp, pre_buffer=False)
    for batch in file.iter_batches(batch_size=32):
        forms = batch.column("form_type")
        mask = pc.or_(pc.starts_with(forms, "13F-HR"), pc.or_(
            pc.is_in(forms, pa.array(sorted(FIN_FORMS | SC13))),
            pc.match_substring_regex(forms, "^(" + "|".join(re.escape(p) for p in EVENT_PREFIX) + ")")))
        keep = [i for i, m in enumerate(mask.to_pylist()) if m]
        if not keep:
            continue
        documents = batch.column("documents")
        offsets = documents.offsets.to_pylist()
        flat = documents.values
        types, binary, text = flat.field("type"), flat.field("is_binary"), flat.field("text")
        column = {k: batch.column(k) for k in ("accession", "form_type", "cik", "ciks", "company_name", "filed_date",
                                               "filed_date_secgov", "period")}
        for i in keep:
            form = column["form_type"][i].as_py()
            filed = column["filed_date"][i].as_py() or column["filed_date_secgov"][i].as_py()
            base = {"accession": column["accession"][i].as_py(), "form": form, "cik": column["cik"][i].as_py(),
                    "ciks": column["ciks"][i].as_py(), "name": column["company_name"][i].as_py(),
                    "filed": str(filed) if filed else None, "period": column["period"][i].as_py()}
            docs = [(types[j].as_py() or "", j) for j in range(offsets[i], offsets[i + 1]) if not binary[j].as_py()]
            if form.startswith("13F-HR"):
                texts = [(t, text[j].as_py() or "") for t, j in docs]
                if stem < DECODE_FROM:
                    for t, x in texts:
                        if x:
                            sink.add("f13", {**base, "doc": t, "text": x}, len(x))
                elif form == "13F-HR":
                    for r in parse_filing([x for _, x in texts]):
                        sink.add("holdings", dict(zip(("cusip", "flag", "a", "b", "issuer", "lines"), r)) | {
                            k: base[k] for k in ("accession", "form", "cik", "filed", "period")})
                continue
            first = (text[docs[0][1]].as_py() or "") if docs and (form in SC13 or form.startswith(("8-K", "15", "25"))) else ""
            if form in SC13:
                sink.add("sc13", {**base, "text": first[:9000]})
                continue
            if form in FIN_FORMS and filed and filed.year <= FIN_LAST_YEAR:
                for t, j in docs:
                    if t == form or t.startswith(("EX-13", "EX-27", "10-K", "10-Q")):
                        x = text[j].as_py()
                        if x:
                            sink.add("fin", {**base, "doc": t, "text": x}, len(x))
            bankrupt, merged = snippets(first) if first else ("", "")
            sink.add("events", {**base, "bankrupt": bankrupt, "merged": merged})
        del documents, flat, types, binary, text, column
    counts = sink.close()
    del file
    pa.default_memory_pool().release_unused()
    tmp.unlink()
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"source": name, "sha256": digest, **counts, "seconds": round(time.time() - started, 1)}))
    return f"done {stem} {time.time() - started:.0f}s f13={counts['f13'] or counts['holdings']} fin={counts['fin']}"


def main() -> None:
    first, last, workers = sys.argv[1], sys.argv[2], int(sys.argv[3])
    names = [n for n, _ in json.loads((ROOT / "feed_files.json").read_text()) if n.endswith(".parquet")]
    names = sorted(n for n in names if first <= Path(n).stem[:8] <= last)
    if len(sys.argv) > 4 and sys.argv[4] == "season":  # days 8-52 after each quarter end hold the 13F deadline
        import datetime as dt

        def day_of_quarter(stem: str) -> int:
            d = dt.date(int(stem[:4]), int(stem[4:6]), int(stem[6:8]))
            return (d - dt.date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)).days
        names = [n for n in names if 8 <= day_of_quarter(Path(n).stem) <= 52]
    with mp.get_context("spawn").Pool(workers, maxtasksperchild=8) as pool:
        for i, line in enumerate(pool.imap_unordered(process, names)):
            print(f"{i + 1}/{len(names)} {line}", flush=True)
    print("ALL_DONE", flush=True)


if __name__ == "__main__":
    main()
