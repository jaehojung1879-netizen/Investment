"""Stage 1b: decode 13F information tables (text filings and XML) into one row per filing x CUSIP.

A row is accepted only when its CUSIP passes the check digit. The value unit (thousands or dollars) and the
column order are decided later, per filing, against the quarter's cross-filer consensus (`prices.py`); this
module only reads what the filing states.
"""
from __future__ import annotations

import re
from collections import defaultdict

VALUES = {**{str(i): i for i in range(10)}, **{chr(65 + i): 10 + i for i in range(26)}, "*": 36, "@": 37, "#": 38}


def check_digit(first8: str) -> str | None:
    total = 0
    for i, ch in enumerate(first8):
        if ch not in VALUES:
            return None
        v = VALUES[ch] * (2 if i % 2 else 1)
        total += v // 10 + v % 10
    return str((10 - total % 10) % 10)


CUSIP = re.compile(r"(?<![0-9A-Z.,$])([0-9A-Z]{3}[0-9]{2}[0-9A-Z])[ \-]{0,3}([0-9A-Z]{2})(?:[ \-]{0,3}([0-9]))?(?![0-9A-Z])")
NUMBER = re.compile(r"(?<![0-9A-Z.\-])\$?\(?((?:\d{1,3}(?:,\s?\d{3})+|\d+)(?:\.\d*)?)(?![0-9A-Z])")
NOT_COMMON = re.compile(r"\b(PFD|PREF|PREFERRED|PRFD|PFC|WT|WTS|WARRANTS?|\*W|NOTES?|NT|DBCV|SDCV|FRNT|DEB|DEBS|DEBENTURES?|CONV|CV|CVT|"
                        r"BOND|BONDS|BND|UNITS?|RTS?|RIGHTS?|PRN|MTN|MTNF)\b")
OPTION = re.compile(r"\b(PUTS?|CALLS?)\b(?!\s+HOLD)")


def find_cusip(line: str):
    """First token on the line whose CUSIP check digit is right (8-character CUSIPs need an exact 8 token)."""
    for m in CUSIP.finditer(line):
        first8 = m.group(1) + m.group(2)
        digit = check_digit(first8)
        if digit is None:
            continue
        if m.group(3) == digit:
            return first8 + digit, m
    m = re.search(r"(?<![0-9A-Z])([0-9A-Z]{3}[0-9]{2}[0-9A-Z][0-9]{2})(?![0-9A-Z])", line)
    if m and re.search(r"[A-Z]{2}", line[: m.start()]) and not m.group(1).isdigit():
        return m.group(1) + check_digit(m.group(1)), m
    return None


def parse_text(text: str) -> list[tuple]:
    """(cusip, a, b, issuer, flags) where a and b are the first two numbers after the CUSIP."""
    rows = []
    if re.search(r"<tr[\s>]", text[:200000], re.I):  # HTML rows; a bare <TABLE> is only the SGML wrapper
        text = re.sub(r"(?i)</tr>", "\n", re.sub(r"\n", " ", text))
        text = re.sub(r"<[^>]+>", " ", text).replace("&nbsp;", " ").replace("&amp;", "&")
    lines = text.upper().split("\n")
    for i, line in enumerate(lines):
        if len(line) < 12:
            continue
        hit = find_cusip(line)
        if not hit:
            continue
        cusip, m = hit
        tail = line[m.end():]
        numbers = [float(x.replace(",", "").replace(" ", "")) for x in NUMBER.findall(tail)]
        if len(numbers) < 2 and i + 1 < len(lines) and not find_cusip(lines[i + 1]):
            tail += " " + lines[i + 1]
            numbers = [float(x.replace(",", "").replace(" ", "")) for x in NUMBER.findall(tail)]
        if len(numbers) < 2:
            continue
        before = line[: m.start()].strip(' "\t|')
        flags = ""
        if OPTION.search(line):
            flags += "O"
        if NOT_COMMON.search(before) or re.search(r"\bPRN\b", tail):
            flags += "N"
        if cusip[6:8].isalpha() or not cusip[6:8].isdigit():
            flags += "D"  # letters in the issue number mean a debt issue
        if re.search(r"\bADR|\bADS\b|SPONSORED|SPON |DEPOSITARY|DEPOSITORY", before):
            flags += "A"
        rows.append((cusip, numbers[0], numbers[1], before[:60], flags))
    return rows


TAG = {k: re.compile(rf"<(?:\w+:)?{k}\b[^>]*>\s*([^<]*?)\s*</", re.I) for k in
       ("nameOfIssuer", "titleOfClass", "cusip", "value", "sshPrnamt", "sshPrnamtType", "putCall")}
ENTRY = re.compile(r"<(?:\w+:)?infoTable\b[^>]*>(.*?)</(?:\w+:)?infoTable>", re.I | re.S)


def parse_xml(text: str) -> list[tuple]:
    rows = []
    for block in ENTRY.findall(text):
        got = {}
        for key, pattern in TAG.items():
            m = pattern.search(block)
            got[key] = m.group(1).strip().upper() if m else ""
        cusip = re.sub(r"[^0-9A-Z*@#]", "", got["cusip"]).zfill(9)
        if len(cusip) != 9 or check_digit(cusip[:8]) != cusip[8]:
            continue
        try:
            value, shares = float(got["value"].replace(",", "")), float(got["sshPrnamt"].replace(",", ""))
        except ValueError:
            continue
        label = f'{got["nameOfIssuer"]} {got["titleOfClass"]}'
        flags = ("O" if got["putCall"] else "") + ("N" if got["sshPrnamtType"] == "PRN" or NOT_COMMON.search(label) else "")
        flags += "" if cusip[6:8].isdigit() else "D"
        flags += "A" if re.search(r"\bADR|\bADS\b|SPONSORED|SPON |DEPOSITARY|DEPOSITORY", label) else ""
        rows.append((cusip, value, shares, label.replace("&AMP;", "&")[:60], flags))
    return rows


def parse_filing(texts: list[str]) -> list[tuple]:
    rows = []
    for text in texts:
        rows += parse_xml(text) if ENTRY.search(text) else parse_text(text)
    return aggregate(rows)


def aggregate(rows: list[tuple]) -> list[tuple]:
    """Sum a manager's several lines of one CUSIP; options, debt and non-common classes are kept flagged."""
    total: dict = defaultdict(lambda: [0.0, 0.0, "", 0])
    for cusip, a, b, issuer, flags in rows:
        cell = total[(cusip, flags)]
        cell[0] += a
        cell[1] += b
        cell[2] = cell[2] or issuer
        cell[3] += 1
    return [(c, f, v[0], v[1], v[2], v[3]) for (c, f), v in total.items()]
