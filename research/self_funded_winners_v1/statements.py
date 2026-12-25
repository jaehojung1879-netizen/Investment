"""Read annual and quarterly statement figures from the text of 10-K / 10-K405 / 10-Q filings (pre-XBRL years).

Only figures printed on one labelled statement line are read. Nothing is imputed: a figure that cannot be read is
absent, and the caller reports the filing as unclassified. Every value keeps the source line for the hand audit.
"""
from __future__ import annotations

import html
import re

NUM = re.compile(r"(\(|-|−|–)?\s*\$?\s*(\()?\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\.\d+|\d+)(?![\d%])\s*(\))?")
DASH = re.compile(r"(?<=\s)(?:--+|—|–|-)(?=\s|$)")
YEAR = re.compile(r"\b(19[89]\d|20[0-2]\d)\b")
UNIT = re.compile(r"\b(thousands|millions|billions|000's|000s|000 omitted|\$000)\b", re.I)


TOKEN = re.compile(r"<(/?)([a-zA-Z][\w:]*)[^>]{0,3000}>|<!--.*?-->", re.S)


def html_rows(raw: str) -> str:
    """One output line per table row; block tags break lines only outside a table cell."""
    raw = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", raw)
    out, last, in_cell = [], 0, False
    for m in TOKEN.finditer(raw):
        out.append(raw[last: m.start()].replace("\n", " ").replace("\r", " "))
        last = m.end()
        tag = (m.group(2) or "").lower()
        if tag in ("td", "th"):
            in_cell = not m.group(1)
            out.append(" ")
        elif tag in ("tr", "table", "caption"):
            in_cell = False
            out.append("\n")
        elif tag in ("p", "div", "br", "h1", "h2", "h3", "h4", "li", "hr", "center"):
            out.append(" " if in_cell else "\n")
        # inline tags (font, b, sup ...) join their text without a break
    out.append(raw[last:].replace("\n", " "))
    return "".join(out)


def to_lines(raw: str) -> list[str]:
    if re.search(r"<t[dr][\s>]", raw, re.I) and not re.search(r"(?i)<pre[\s>]", raw[:200000]):
        raw = html_rows(raw)
    raw = re.sub(r"<[^>\n]{0,2000}>", " ", raw)
    raw = html.unescape(raw).replace("\xa0", " ").replace("\x97", "—").replace("\x96", "–").replace("\x92", "'")
    out = []
    for line in raw.split("\n"):
        line = re.sub(r"[.·_]{3,}|(?:\s\.){2,}", "  ", line)
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line and not re.fullmatch(r"[-=_ ]+", line):
            out.append(line)
    return out


def split_label(line: str) -> tuple[str, list[float]]:
    """Label text and the numeric columns of one printed row."""
    cut = re.sub(r"\((?:see )?notes?[^)]*\)|\bnotes? \d+[a-z]?\b", " ", line, flags=re.I)
    m = re.search(r"(?:\s|^)(?:\$\s*)?[(\-−–]?\s*\$?\s*\(?\s*(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)\s*\)?(?=\s|$|\))", cut)
    if not m:
        return cut, []
    label, tail = cut[: m.start()], " " + cut[m.start():]
    values = []
    marks = [(m.start(), None) for m in DASH.finditer(tail)]
    for m in NUM.finditer(tail):
        v = float(m.group(3).replace(",", ""))
        negative = bool(m.group(2) or m.group(1) == "(" or m.group(1) in ("-", "−", "–"))
        values.append((m.start(), -v if negative else v))
        marks = [k for k in marks if not (m.start() <= k[0] < m.end())]
    values += [(p, 0.0) for p, _ in marks]
    return label.strip(" .:$-—"), [v for _, v in sorted(values)]


def newest_first(lines: list[str], i: int) -> bool:
    """False when the nearest header above prints years oldest to newest."""
    for j in range(i, max(-1, i - 140), -1):
        years = [int(y) for y in YEAR.findall(lines[j])]
        if len(years) >= 2 and len(set(years)) >= 2 and len(re.sub(r"[\W\d_]+", "", lines[j])) < 90:
            return years[0] > years[-1]
    return True


def unit_above(lines: list[str], i: int, reach: int = 130) -> float | None:
    for j in range(i, max(-1, i - reach), -1):
        m = UNIT.search(lines[j])
        if m:
            w = m.group(1).lower()
            return 1e6 if w == "millions" else 1e9 if w == "billions" else 1e3
    return None


FIN = re.compile(r"financing\s+(?:activities|transactions|operations)|\bfinancing$", re.I)
HEADER = re.compile(r"^\W*(?:cash flows? )?(?:from |provided by |used (?:in|for) |\(used (?:in|for)\) |and |or )*financing "
                    r"(?:activities|transactions|operations)\W*$", re.I)
PROSE = re.compile(r"\b(?:totall?ed|compared|during|million|billion|was|were|primarily|resulted|amounted|we|our|which|increased|"
                   r"decreased|consisted?|reflects?|due to)\b", re.I)


def joined(lines: list[str], i: int) -> tuple[str, list[float]]:
    """A row whose label wraps onto the next one or two printed lines."""
    label, values = split_label(lines[i])
    k = 0
    while not values and k < 2 and i + k + 1 < len(lines) and len(lines[i + k + 1]) < 160:
        k += 1
        more, values = split_label(lines[i + k])
        if len(more.split()) > 8:
            return label, []
        label = f"{label} {more}"
    return label, values


def financing(lines: list[str]) -> dict | None:
    found = []
    for i, line in enumerate(lines):
        if not FIN.search(line):
            continue
        if PROSE.search(line):
            continue
        label, values = split_label(line)
        if not values and not HEADER.match(line) and not line.endswith(":") and re.search(r"net|total|provided|used|increase|decrease", line, re.I):
            label, values = joined(lines, i)
        if i and not re.search(r"cash|total|net|provided|used", label, re.I):
            prior = split_label(lines[i - 1])
            if not prior[1] and len(prior[0].split()) < 10:
                label = f"{prior[0]} {label}"
        words = len(label.split())
        if not values or len(values) > 8 or words > 22 or not re.search(r"cash|total|net|provided|used", label, re.I):
            continue
        if re.search(r"non-?\s?cash|supplement|before financing|reconcil|investing and financing", label, re.I):
            continue
        if YEAR.fullmatch(str(int(abs(values[0])))) and len(values) > 1 and "," not in line:
            continue
        above = " ".join(lines[max(0, i - 70): i]).lower()
        score = (2 if "depreciation" in above else 0) + (1 if "investing" in above else 0) + (1 if len(values) >= 2 else 0)
        score += 1 if re.search(r"dividends|repurchase|treasury|borrowings|debt|notes payable|stock", above[-1500:]) else 0
        score -= 2 if re.search(r"parent company|registrant only|condensed financial information", above[-6000:]) else 0
        found.append((score, -i, label, values, i))
    if not found:
        return None
    score, _, label, values, i = max(found, key=lambda x: (x[0], x[1]))
    ordered = values if newest_first(lines, i) else values[::-1]
    low = label.lower()
    if re.search(r"\bused\b|\(used|absorbed|required", low) and not re.search(r"provided|from|generated|\(use", low):
        signs = {v > 0 for v in ordered if v}
        ordered = [-abs(v) for v in ordered] if len(signs) == 1 else [-v for v in ordered]
    return {"value": ordered[0], "prior": ordered[1] if len(ordered) > 1 else None, "score": score, "line": i,
            "unit": unit_above(lines, i), "source": f"{label} | {values}"}


def total_assets(lines: list[str]) -> dict | None:
    found = []
    for i, line in enumerate(lines):
        kind = 0 if re.match(r"(?:\W*consolidated )?\W*total\s+assets\b", line, re.I) else \
            1 if re.match(r"\W*total\s+liabilities(?:,| and| &).{0,90}(?:equity|deficit|deficiency|investment|capital)", line, re.I) else None
        if kind is None:
            continue
        if PROSE.search(line):
            continue
        label, values = joined(lines, i)
        values = [v for v in values if v > 0]
        if len(values) < 2 or len(label.split()) > 22:
            continue
        above = " ".join(lines[max(0, i - 60): i]).lower()
        sheet = ("current assets" in above or "receivable" in above or "inventor" in above) + ("equipment" in above) + (len(values) == 2)
        size = max(values[0], values[-1]) * (unit_above(lines, i) or 1.0)
        found.append((sheet > 0, size, -kind, -i, label, values, i, sheet))
    if not found:
        return None
    _, _, _, _, label, values, i, sheet = max(found, key=lambda x: x[:4])  # consolidated total exceeds any part of it
    ordered = values if newest_first(lines, i) else values[::-1]
    return {"value": ordered[0], "prior": ordered[1], "line": i, "score": int(sheet), "unit": unit_above(lines, i), "source": f"{label} | {values}"}


NET = re.compile(r"^\W*(?:consolidated )?net\s+(?:income|earnings|loss|\(loss\)|profit)(?:\s*(?:\(loss\)|\(losses\)|income|earnings|or|and|/|loss|"
                 r"\(deficit\)))*(?:\s+for the (?:year|period))?\W*$", re.I)


def net_income(lines: list[str], near: int) -> dict | None:
    for i in list(range(near, max(-1, near - 90), -1)):
        label, values = split_label(lines[i])
        if values and NET.match(label):
            ordered = values if newest_first(lines, i) else values[::-1]
            v = ordered[0]
            if re.fullmatch(r"\W*net loss\W*", label, re.I):
                v = -abs(v)
            return {"value": v, "source": f"{label} | {values}"}
    return None


def annual(raw_documents: list[str]) -> dict:
    """Financing cash flow and total assets (current, prior) from one annual filing, in one common unit."""
    best: dict = {}
    for raw in raw_documents:
        lines = to_lines(raw)
        fin, assets = financing(lines), total_assets(lines)
        got = {}
        if fin:
            got["fin"] = fin
            ni = net_income(lines, fin["line"])
            if ni:
                got["ni"] = ni
        if assets:
            got["assets"] = assets
        for key, value in got.items():
            if key not in best or value.get("score", 0) > best[key].get("score", 0):
                best[key] = value
    if "fin" in best and "assets" in best:
        a, b = best["fin"]["unit"] or 1.0, best["assets"]["unit"] or 1.0  # no stated unit means dollars
        base = (best["assets"]["value"] + best["assets"]["prior"]) / 2
        best["xfin"] = best["fin"]["value"] * a / b / base
        if best["fin"]["unit"] is None or best["assets"]["unit"] is None:
            flat = best["fin"]["value"] / base  # a caption missed on one of two statements of the same report
            if abs(best["xfin"]) > 1.5 or abs(best["xfin"]) < 1e-3 <= abs(flat) <= 1.5:
                best["xfin"] = flat
    return best


REV = re.compile(r"^\W*(?:consolidated |total |net |operating |sales and other |gross )*(?:sales|revenues?|operating revenues?)"
                 r"(?:\s*(?:,\s*net|and other(?: income| revenues?)?|net|and revenues?|to customers|and services|operating))*"
                 r"(?:\s*\([^)]{0,40}\))?\W*$", re.I)


def quarter_revenue(raw: str) -> dict | None:
    """Current-quarter and year-ago-quarter revenue from the first income statement of a 10-Q."""
    lines = to_lines(raw)
    best = None
    for i, line in enumerate(lines):
        if not re.search(r"sales|revenue", line, re.I):
            continue
        label, values = split_label(line)
        if len(values) < 2 or len(values) > 6 or not REV.match(label) or min(values[:2]) <= 0:
            continue
        above = " ".join(lines[max(0, i - 40): i + 1]).lower()
        if not re.search(r"three|quarter|13 weeks|12 weeks|thirteen|twelve|months|weeks", above):
            continue
        total = bool(re.match(r"\W*(?:total|net sales|consolidated)", label, re.I))
        below = " ".join(lines[i: i + 45]).lower()
        good = bool(re.search(r"cost|expenses", below)) and bool(re.search(r"income taxes|net (?:income|loss|earnings)", below))
        if not good:
            continue
        if best is None:
            best = (total, i, label, values)
        elif total and not best[0] and i - best[1] < 12:
            best = (total, i, label, values)
        if best and i - best[1] > 12:
            break
    if best is None:
        return None
    _, i, label, values = best
    header = " ".join(lines[max(0, i - 25): i]).lower()
    cur, prior = values[0], values[1]
    if len(values) >= 4 and values[0] > values[2] and re.search(r"(?:six|nine|twenty-six|thirty-nine|26|39) (?:months|weeks).{0,80}(?:three|thirteen|13) (?:months|weeks)", header):
        cur, prior = values[2], values[3]
    if not newest_first(lines, i):
        cur, prior = prior, cur
    return {"cur": cur, "prior": prior, "unit": unit_above(lines, i), "source": f"{label} | {values}"}
