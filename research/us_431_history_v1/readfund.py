import re
import pandas as pd
from pathlib import Path


def num(x):
    return int(x.replace(",", ""))


def parse(p, debug=False):
    L = p.read_text().splitlines()
    iv = p.name[0] == "I"
    candidates = []
    last = 0
    for j, x in enumerate(L):
        if "totalcommonstock" not in x.lower().replace(" ", "") or "calculate" in x.lower():
            continue
        i = max(last, j - 840)
        last = j + 1
        starts = [a for a in range(i, j) if re.match(r"(?i)^common stocks?\b", L[a]) and "continu" not in L[a].lower()]
        if starts:
            i = starts[-1] if iv else starts[0]
        a = []
        for k in range(i, j):
            raw = L[k]
            if not raw[-1:].isdigit() or "schedule of" in raw.lower():
                continue
            if "Miscellaneous Securities" in raw and raw.split("|")[-1] in ["47,676", "58,352"]:
                a.append([k, "unidentified pooled securities", 0, num(raw.split("|")[-1])])
                continue
            raw = raw.replace("Decker Inc.1,567,864", "Decker Inc.|1,567,864")
            cols = raw.split("|")
            if len(cols) >= 3:
                for b in [-1, -2]:
                    if re.fullmatch("[0-9 ,$]+", cols[b]):
                        cols[b] = cols[b].replace(" ", "")
            if len(cols) >= 2 and not re.search("[A-Za-z]", raw) and re.search("[A-Za-z]", L[k - 1]):
                cols.insert(0, L[k - 1])
            r = "|".join(cols).replace("|", " ").replace("$", " ").strip()
            if not r or not r[-1].isdigit():
                continue
            m = re.match(r"^(.+?)\s+([0-9][0-9,]*)\s+([0-9][0-9,]*)$", r)
            if (
                m
                and re.search("[A-Za-z]", m[1])
                and num(m[2]) >= 1
                and not (1900 <= num(m[3]) <= 2026 and num(m[2]) <= 31)
            ):
                a.append([k, m[1].strip(), num(m[2]), num(m[3])])
        if len(a) < 475 or len(a) > 535:
            continue
        i = a[0][0]
        t = " ".join(L[max(0, i - 36) : i])
        mark = bool(re.search("(?i)(?<![0-9])500 (?:Index fund|etf|portfolio)\\b", t))
        z = re.sub(r"(?<=[0-9,]) +(?=[0-9,])", "", "|".join(L[j : j + 2]))
        nums = [num(q) for q in re.findall(r"\d[0-9,]{5,}", z)]
        if not nums:
            continue
        v = sum(x[3] for x in a)
        goal = min(nums, key=lambda n: abs(n - v))
        if debug:
            print(i, j, len(a), v - goal, mark, t[-166:], z[:135])
        candidates.append((i, j, a, v, goal, mark))
        if iv and mark:
            return candidates[-1]
        if not iv and p.name[1:8] not in ["1998-06", "1999-06"]:
            return candidates[-1]
    if not candidates:
        return None
    if iv:
        return next((c for c in candidates if c[-1]), None)
    return max(candidates, key=lambda c: c[3])


if __name__ == "__main__":
    o = []
    a = []
    for p in sorted(Path("rows").iterdir()):
        z = parse(p)
        if not z:
            o.append([p.name, 0, 0, 0, 0, 0, 0])
            continue
        i, j, h, v, goal, mark = z
        o.append([p.name, i, j, len(h), v, goal, v - goal])
        for x in h:
            a.append([p.name] + x)
    pd.DataFrame(o, columns="key start end n value target gap".split()).to_csv("quality.csv", index=False)
    pd.DataFrame(a, columns="key line name shares value".split()).to_csv("positions.csv", index=False)
