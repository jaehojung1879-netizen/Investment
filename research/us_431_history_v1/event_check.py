from history import Book, PathRun, save
import pandas as pd
from run import group


def main():
    m = Book()
    a = pd.read_csv("result/flagged_events.csv")
    out = []
    for book in ["I", "V"]:
        t = min(m.plans[book]["full"])
        p = PathRun(m, book, t)
        bad = set(group(x) for x in a[(a.book == book) & (a.rule.isin(["score1", "limit1"]))].code)
        ids = [i for i, x in enumerate(m.codes) if group(x) in bad]
        for rule in ["score1", "limit1"]:
            v = p.run(book, rule, drop=ids)[0]
            out.append(
                dict(book=book, rule=rule, omitted="|".join(sorted(bad)), net=v["net"], cagr=v["cagr"], mdd=v["mdd"])
            )
    save("event_exclusion", out)


if __name__ == "__main__":
    main()
