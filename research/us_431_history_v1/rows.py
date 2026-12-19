import re, gzip, html, hashlib
from pathlib import Path


def block(f):
    b = gzip.open(f, "rb").read()
    t = b.decode("cp1252", errors="ignore")
    if t.lower().count("<td") > 50:
        t = re.sub(r"(?i)</td\s*>", "|", t)
        t = re.sub(r"(?i)</tr\s*>|<tr\b[^>]*>", "\n", t.replace("\r", " ").replace("\n", " "))
        t = html.unescape(re.sub("<[^>]*>", " ", t))
        mode = "H"
    else:
        t = re.sub("(?i)</?[a-z][^>\n]{0,100}>", " ", t)
        mode = "T"
    lines = [re.sub(r" *\|[ |]*", "|", " ".join(l.split())).strip(" |") for l in t.splitlines()]
    return mode, hashlib.sha256(b).hexdigest(), "\n".join(l[:900] for l in lines if l)


if __name__ == "__main__":
    Path("rows").mkdir(exist_ok=True)
    for item in Path("SEC-ORDER").read_text().splitlines():
        p = Path(item)
        f = Path("sec", p.name + ".gz")
        mode, sha, s = block(f)
        p.write_text(s)
        print(p, mode, sha, len(s), flush=True)
