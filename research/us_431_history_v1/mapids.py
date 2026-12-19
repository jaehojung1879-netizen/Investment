import re, json
import pandas as pd, numpy as np
from collections import defaultdict
from pathlib import Path


def key(s):
    n = re.sub(r"[^a-z0-9]", "", s.lower())
    n = re.sub(r"^\d{1,3}(?=[a-z])", "", n)
    n = re.sub(r"^(?:the)", "", n)
    n = re.sub(
        r"(?:incorporated|corporation|company|holdings|holding|limited|commonstock|shares|new|grp|group|cos|corp|inc|ltd|co|plc|the|llc|nv|cl|class[a-z]|[abc]{1,3}$|[12])+$",
        "",
        n,
    )
    return n or s.lower()


def prep():
    s = pd.read_csv("sources.csv")
    s["key"] = s.file.str.split("/").str[-1]
    s = s.merge(pd.read_csv("quality.csv"), on="key")
    s.loc[s["key"].str.startswith("I2000-09"), "url"] = (
        s.url.str.rsplit("/", n=1).str[0] + "/" + s.accessionNumber + ".txt"
    )
    s["ok"] = (s.n >= 475) & (s.gap == 0) & ~s.form.str.contains("/A")
    s["sha256"] = s.key.map({a.split()[0].split("/")[1]: a.split()[2] for a in open("rows.log")})
    s.to_csv("snap.csv", index=False)
    b = pd.read_csv("positions.csv", keep_default_na=False)
    b = b[b.key.isin(s.key[s.ok])].copy()
    b["date"] = b.key.str[1:11]
    b["price"] = b.value / b.shares * np.where(b.key.str.startswith("V"), 1000, 1)
    b["norm"] = b.name.map(key)
    return b


def match():
    b = prep()
    raw = pd.read_pickle("raw.pkl")
    wh = pd.read_pickle("w.pkl").add_prefix("W:")
    dti = raw.index.to_series().groupby(raw.index.to_period("M")).last()
    z = pd.concat([raw.loc[dti], wh], axis=1)
    # Join obvious wrapped issuer fragments in Vanguard tables.
    for k, g in b[b.key.str.startswith("V")].groupby("key"):
        L = Path("rows", k).read_text().splitlines()
        for r in g.itertuples():
            if "|" in L[r.line]:
                prior = L[r.line - 1]
                if (
                    not re.search(r"[|%\d]$", prior)
                    and "|" not in prior
                    and re.search("[A-Za-z]", prior)
                    and len(prior) < 47
                    and "(" not in prior
                    and prior.lower() not in ("shares", "value", "market")
                ):
                    b.loc[r.Index, "name"] = prior + " " + r.name

    def norm(s):
        t = key(s)
        for sub in ["google", "alphabet", "berkshirehathaway", "fox", "discovery"]:
            if sub in t:
                c = re.search("class *([abc])", s.lower())
                if c:
                    return sub + "_" + c[1]
        return t

    b["norm"] = b.name.map(norm)
    names = defaultdict(set)
    for x in pd.read_csv("../ix/h.csv", keep_default_na=False).drop_duplicates(["name", "ticker"]).itertuples():
        if x.ticker in raw:
            names[norm(x.name)].add(x.ticker)
    for x in pd.read_csv("../ix/gics").itertuples():
        if x.Symbol.replace(".", "-") in raw:
            names[norm(x.Security)].add(x.Symbol.replace(".", "-"))
    for x in pd.read_csv("names1", encoding="latin1").itertuples():
        names[norm(str(x.Name))].add(str(x.Ticker))
    aliases = json.load(open("aliases.json"))
    for k, v in aliases.items():
        names[k] = {v}
    # An alias resolves identity only. Public positions continue to determine every seat.
    labels = np.array([t.removeprefix("W:").replace("_", "-") for t in z])
    cand = defaultdict(set)
    hits = {}
    prices = {}
    repeat = defaultdict(set)
    for d, g in b.groupby("date"):
        y = z.loc[:d].iloc[-1].values
        prices[d] = y
        X = g.price.values
        M = np.abs(y[None, :] / X[:, None] - 1)
        for j, r in enumerate(g.itertuples()):
            threshold = 0.00015 if r.key[0] == "I" else min(0.0025, 0.00021 + 0.52 / max(r.value, 1))
            ix = np.flatnonzero(M[j] < threshold)
            hits[r.Index] = ix
            for u in set(labels[ix]):
                cand[(r.norm, u)].add(d)
            repeat[r.norm].add(d)
    lookup = defaultdict(list)
    for j, k in enumerate(labels):
        lookup[k].append(j)
    codes = []
    modes = []
    errs = []
    for x in b.itertuples():
        n = x.norm
        name = names[n]
        price = prices[x.date]
        hits0 = hits[x.Index]
        choices = []
        if n in aliases and not aliases[n]:
            codes.append("")
            modes.append("no")
            errs.append(np.nan)
            continue
        for j in set(hits0).union(*[lookup[y] for y in name]):
            y = labels[j]
            count = len(cand[n, y])
            e = abs(price[j] / x.price - 1)
            if y in name and e < (0.04 if n in aliases else 0.009):
                mode = "label"
            elif n not in aliases and count >= 3 and count >= len(repeat[n]) * 0.4 and len(n) >= 3 and j in hits0:
                mode = "repeat"
            else:
                continue
            choices.append((mode != "label", -count, j >= len(raw.columns), e, j, mode))
        choices.sort()
        if not choices or any(r[:2] == choices[0][:2] and labels[r[4]] != labels[choices[0][4]] for r in choices[1:]):
            codes.append("")
            modes.append("no")
            errs.append(np.nan)
        else:
            _, _, _, e, j, mode = choices[0]
            codes.append(z.columns[j])
            modes.append(mode)
            errs.append(e)
    b["code"] = codes
    b["mode"] = modes
    b["err"] = errs
    b["choices"] = [" ".join(z.columns[hits[i]]) for i in b.index]
    b["w"] = b.value / b.groupby("key").value.transform("sum")
    b["ticker"] = b.code.str.replace("W:", "", regex=False).str.replace("_", "-", regex=False)
    b.loc[b.code == "W:DD", "ticker"] = "OLD_DD"
    dupe = b[b.ticker != ""].sort_values(["mode", "err"]).duplicated(["key", "ticker"])
    b.loc[dupe[dupe].index, "code"] = ""
    b.to_csv("mapped.csv", index=False)
    print("duplicates", dupe.sum())
    g = (
        b[b.code == ""]
        .groupby("norm")
        .agg({"w": "sum", "choices": "first", "name": "first"})
        .sort_values("w", ascending=False)
    )
    g.to_csv("missing.csv")
    b[b["mode"] == "repeat"].groupby(["norm", "code"]).w.sum().sort_values(ascending=False).to_csv("repeat.csv")
    print(
        b[b.code == ""].groupby(b.date.str[:4]).w.sum().div(b.groupby(b.date.str[:4]).key.nunique()).round(3).to_dict()
    )


if __name__ == "__main__":
    match()
