from pathlib import Path
import hashlib, glob


def digest(p):
    with open(p, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def manifest():
    patterns = [
        "kag0",
        "fx2",
        "hist1",
        "facts",
        "v08",
        "names1",
        "prices/*",
        "F/*.csv",
        "../ix/px/*",
        "../ix/h.csv",
        "../ix/gics",
        "CIK*.json",
        "vsub",
        "../ix/1100663",
        "previous/*.py",
        "aliases.json",
        "rows.log",
        "snap.csv",
        "sources.csv",
        "cal.csv",
        "sample.csv",
        "large.csv",
        "price.pkl",
        "income.pkl",
        "adj.pkl",
        "fx.pkl",
    ]
    files = sorted(set(q for p in patterns for q in glob.glob(p)))
    return "".join(f"{digest(p)}  {p}\n" for p in files)


if __name__ == "__main__":
    Path("INPUTS-SHA256").write_text(manifest())
