"""Synthetic checks of the decoders and the fixed rules. No test reads a real filing or a real return."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

os.environ.setdefault("SFW_CACHE", "/nonexistent")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import actions  # noqa: E402
import statements  # noqa: E402
import study  # noqa: E402
from panel import QE, Panel  # noqa: E402
from parse_13f import check_digit, parse_filing  # noqa: E402
from prices import resolve  # noqa: E402
from signals import acceleration, interim, rates  # noqa: E402

Q = list(pd.date_range("2000-03-31", periods=14, freq="QE"))


def world(prices: dict[str, list], links=(), splits=(), status=None, sectors=None, value=None) -> Panel:
    frames = {}
    for i, q in enumerate(Q):
        rows = {c: p[i] for c, p in prices.items() if i < len(p) and p[i] is not None}
        frames[q] = pd.DataFrame({"price": rows, "issuer": {c: c for c in rows}, "value": {c: (value or {}).get(c, 100.0) for c in rows},
                                  "holders": {c: 50 for c in rows}})
    rows = [{"kind": "SPLIT", "cusip": c, "k": k, "q1": Q[i], "old": None} for c, i, k in splits]
    rows += [{"kind": "LINK", "cusip": n, "k": k, "q1": Q[i], "old": o} for o, n, i, k in links]
    acts = pd.DataFrame(rows, columns=["kind", "cusip", "k", "q1", "old"])
    sec = pd.DataFrame({"cusip": list(prices), "fund": False, "depositary": False, "financial": [(sectors or {}).get(c, False) for c in prices],
                        "ciks": "", "issuer": list(prices)})
    return Panel(prices=frames, actions=acts, securities=sec, status={(c, Q[i]): s for (c, i), s in (status or {}).items()})


def test_cusip_check_digit():
    assert check_digit("17275R10") == "2" and check_digit("59491810") == "4"


def test_text_and_xml_tables_decode_and_skip_options():
    text = "CISCO SYSTEMS          COM    17275R102   10713   100000 SH\nCISCO SYSTEMS   CALL  17275R102  500  5000 SH CALL\n"
    rows = {r[1]: r for r in parse_filing([text])}
    assert rows[""][2:4] == (10713.0, 100000.0) and "O" in rows["O"][1]
    xml = ("<ns1:infoTable><ns1:nameOfIssuer>APPLE INC</ns1:nameOfIssuer><ns1:titleOfClass>COM</ns1:titleOfClass><ns1:cusip>037833100</ns1:cusip>"
           "<ns1:value>561</ns1:value><ns1:shrsOrPrnAmt><ns1:sshPrnamt>1000</ns1:sshPrnamt><ns1:sshPrnamtType>SH</ns1:sshPrnamtType></ns1:shrsOrPrnAmt></ns1:infoTable>")
    assert parse_filing([xml])[0][:4] == ("037833100", "", 561.0, 1000.0)


def test_unit_and_column_order_are_resolved_per_filing():
    truth = {f"C{i}": 10.0 + i for i in range(8)}
    rows = []
    for m in range(9):
        for c, p in truth.items():
            shares = 50_000.0 * (m + 1)
            thousands, dollars = round(p * shares / 1000), p * shares
            a, b = (thousands, shares) if m < 6 else (dollars, shares) if m < 8 else (shares, thousands)
            rows.append((f"acc{m}", str(m), c, "", a, b, c))
    d = pd.DataFrame(rows, columns=["accession", "cik", "cusip", "flag", "a", "b", "issuer"])
    table, positions, _ = resolve(d, dollars_expected=False)
    for c, p in truth.items():
        assert table.loc[c, "price"] == pytest.approx(p, rel=1e-3) and table.loc[c, "valid"]
    assert positions["cik"].nunique() == 9


def pair_of_quarters(k: float, move: float, exact: int = 20, stay: int = 1):
    x0 = pd.DataFrame({"cusip": "X", "cik": [str(i) for i in range(60)], "shares": [1000.0 * (i + 3) for i in range(60)]})
    factor = [k] * exact + [1.0] * stay + list(np.linspace(0.31, 3.97, 60 - exact - stay))
    x1 = x0.assign(shares=x0["shares"] * factor)
    p = lambda v: pd.DataFrame({"price": [v], "issuer": ["X"], "valid": [True]}, index=["X"])  # noqa: E731
    return p(100.0), x0, p(100.0 * move), x1


def test_split_needs_shares_and_price_to_move_oppositely():
    assert actions.split_table(*pair_of_quarters(2.0, 0.5))["k"].tolist() == [2.0]
    assert actions.split_table(*pair_of_quarters(1.0, 0.5, exact=20)).empty
    assert actions.split_table(*pair_of_quarters(4.0, 4.0)).empty  # shares and price moved the same way


def test_successor_link_requires_the_same_holders():
    old = pd.DataFrame({"cusip": "OLD", "cik": [str(i) for i in range(30)], "shares": [500.0 * (i + 1) for i in range(30)]})
    new = old.assign(cusip="NEW", shares=lambda d: d["shares"] * 1.5)
    p0 = pd.DataFrame({"price": [30.0], "issuer": ["O"], "valid": [True]}, index=["OLD"])
    p1 = pd.DataFrame({"price": [21.0], "issuer": ["N"], "valid": [True]}, index=["NEW"])
    before = old.groupby("cusip").size()
    got = actions.link_table(p0, old, p1, new, before)
    assert got[["old", "cusip", "k"]].values.tolist() == [["OLD", "NEW", 1.5]]
    strangers = new.assign(cik=[f"n{i}" for i in range(30)])
    assert actions.link_table(p0, old, p1, strangers, before).empty


def test_trailing_and_step_follow_splits_and_links():
    p = world({"A": [10, 10, 10, 6, 6], "O": [20, 20], "N": [None, None, 12, 15, 18]}, splits=[("A", 3, 2.0)], links=[("O", "N", 2, 2.0)])
    assert p.trailing("A", Q[4]) == pytest.approx(0.2)
    assert p.trailing("N", Q[4]) == pytest.approx(18 * 2 / 20 - 1)
    assert p.step("O", Q[1])[:2] == ("N", "OK") and not p.alive("O", Q[2])


def test_termination_values_and_gap():
    p = world({"M": [10, 12], "B": [10, 12], "U": [10, 12], "G": [10, None, 15], "Z": [1] * 14}, status={("M", 1): "MERGER", ("B", 1): "BANKRUPT"})
    assert p.path("M", Q[0], 4)[-1] == ("M", "END:MERGER", pytest.approx(1.2))
    assert p.path("B", Q[0], 4)[-1][2] == 0.0
    assert p.path("U", Q[0], 4)[-1][2] == pytest.approx(1.2 * 0.7)
    assert p.path("U", Q[0], 4, unknown=-1.0)[-1][2] == 0.0
    assert [x[2] for x in p.path("G", Q[0], 2)] == [1.0, 1.5]


def test_buy_and_hold_reinvests_proceeds_and_charges_both_ends():
    p = world({"M": [10, 10], "K": [10, 10, 20, 20, 20], "Z": [1] * 14}, status={("M", 1): "MERGER"})
    r, gain = study.buy_and_hold(p, ["M", "K"], Q[0])
    # half the money doubles in quarter 2, the merged half is spread over the survivor only after that quarter
    assert (1 + r).prod() == pytest.approx(1.5 * (1 - 0.0025) ** 2)
    assert gain["K"] > 0 and gain["M"] == pytest.approx(0)


def test_overlay_is_the_mean_of_live_cohorts():
    c = {Q[0]: pd.Series([0.1, 0.2], index=Q[1:3]), Q[1]: pd.Series([0.4], index=Q[2:3])}
    assert study.overlay(c, Q[:4]).tolist() == pytest.approx([0.1, 0.3])


def test_split_at_the_median_keeps_unknown_apart():
    m = pd.DataFrame({"cusip": list("abcde"), "xfin": [-0.2, 0.0, 0.3, 0.9, None], "accel": [1, 2, 3, None, 4], "value": 1.0})
    m["group"] = study.label(m)
    g = study.groups(m)
    assert g["B"] == ["a", "b"] and g["EXTERNAL"] == ["c", "d"] and g["UNCLASSIFIED"] == ["e"]
    assert g["C"] == ["c", "e"] and g["D"] == []


def test_winners_use_the_earlier_quarter_for_size_and_exclude_losers_and_financials():
    prices = {f"S{i}": [10, 10, 10, 10, 10 + i - 5] for i in range(10)} | {"BANK": [10, 10, 10, 10, 90]}
    w = world(prices, sectors={"BANK": True}).winners(Q[4], share=0.5)
    assert w["cusip"].tolist() == ["S9", "S8", "S7", "S6"]  # S5 did not rise, the bank is out


def test_newey_west_matches_hand_value_without_autocorrelation_terms():
    x = np.array([0.01, -0.02, 0.03, 0.00, 0.02, -0.01, 0.04, 0.01, 0.00, 0.02])
    got = study.newey_west(x, lags=0)
    assert got["annual"] == pytest.approx(4 * x.mean()) and got["t"] == pytest.approx(x.mean() / (x.std(ddof=0) / np.sqrt(10)))


def test_decision_needs_every_condition_and_reject_reads_the_upper_bound():
    good = {"selfMinusExternal": {"annual": 0.04, "t": 2.5, "high": 0.07}, "selfMinusSpy": {"annual": 0.03, "t": 1.7}, "selfMinusAll": {"annual": 0.01},
            "periods": {p: {"selfMinusExternal": 0.01, "selfMinusSpy": 0.01} for p in ("first", "second")}, "withoutTop10MinusSpy": 0.01,
            "delayedMinusSpy": 0.01, "unknownSensitivity": {"0": 0.01, "-1": 0.01}, "broadSplit": 0.01}
    assert study.decide(good)[0] == "ADOPT_CANDIDATE"
    assert study.decide(good | {"delayedMinusSpy": -0.01})[0] == "INCONCLUSIVE"
    assert study.decide(good | {"selfMinusExternal": {"annual": 0.0, "t": 0.0, "high": 0.02}})[0] == "REJECT"


def test_decomposition_adds_up():
    a, b = pd.Series([0.1, -0.05, 0.2, 0.0]), pd.Series([0.05, 0.0, 0.1, 0.02])
    d = study.decompose(a, b)
    assert d["arithmetic"] + d["compounding"] == pytest.approx(d["geometricLog"])


STATEMENT = """CONSOLIDATED STATEMENTS OF CASH FLOWS (in thousands)
                                             2000        1999       1998
Depreciation and amortization               1,000         900        800
Net cash used in investing activities      (5,000)     (4,000)    (3,000)
Cash flows from financing activities:
Proceeds from issuance of common stock      9,000         100         50
Repayments of debt                         (1,000)       (300)      (250)
Net cash provided by (used in) financing activities   8,000  (200)  (200)
CONSOLIDATED BALANCE SHEETS (in thousands)
                                             2000        1999
Total current assets                       40,000      20,000
Property and equipment, net                20,000      10,000
Total assets                             $ 60,000    $ 30,000
Total liabilities and stockholders' equity $ 60,000  $ 30,000
"""


def test_statement_reader_reads_signed_total_and_average_assets():
    got = statements.annual([STATEMENT])
    assert got["fin"]["value"] == 8000.0 and got["assets"]["value"] == 60000.0
    assert got["xfin"] == pytest.approx(8000 / 45000)


def test_unlabelled_section_total_counts_only_when_items_add_up():
    text = STATEMENT.replace("Net cash provided by (used in) financing activities   8,000  (200)  (200)", "   8,000  (200)  (200)")
    assert statements.annual([text])["fin"]["value"] == 8000.0
    wrong = text.replace("   8,000  (200)  (200)", "   7,000  (200)  (200)")
    assert "fin" not in statements.annual([wrong])


def test_rates_are_absent_not_zero_when_a_figure_is_missing():
    assert rates(None, 10, 10, 1) == (None, pytest.approx(-0.1)) and rates(5, 10, None, 1) == (None, None)


def test_acceleration_reads_only_filings_on_file():
    ends = pd.date_range("2000-03-31", periods=6, freq="QE")
    rows = pd.DataFrame({"cik": "1", "accession": [f"a{i}" for i in range(6)], "filed": ends + pd.Timedelta(days=40), "end": ends, "span": "Q",
                         "cur": [110, 110, 110, 110, 130, 200], "prior": [100] * 6})
    value, accession = acceleration(rows, pd.Timestamp("2001-06-30"))
    assert value == pytest.approx(0.30 - 0.10) and accession == "a4"
    assert acceleration(rows, pd.Timestamp("2000-12-31"))[0] is None
    assert QE.n == 1


def synthetic_study():
    rng = np.random.default_rng(3)
    names = [f"N{i:02d}" for i in range(40)]
    walk = np.exp(np.cumsum(rng.normal(0.01, 0.1, (40, len(Q))), axis=1)) * 20
    w = world({n: list(walk[i]) for i, n in enumerate(names)} | {study.SPY: list(20 * 1.01 ** np.arange(len(Q)))})
    rows = []
    for t in Q[4:-1]:
        m = w.winners(t, share=0.5)
        m["xfin"] = [None if c == "N00" else float(int(c[1:]) * 37 % 97 if c[1:].isdigit() else 5) / 100 for c in m["cusip"]]
        m["broad"], m["accel"], m["profit"], m["sic"], m["formation"] = m["xfin"], rng.normal(size=len(m)), 0.1, "3570", t
        m["group"] = study.label(m)
        rows.append(m)
    return w, pd.concat(rows, ignore_index=True).astype({"xfin": float, "broad": float})


def test_evaluation_runs_end_to_end_and_is_repeatable(monkeypatch):
    monkeypatch.setattr(study, "SPLIT_YEAR", Q[9])
    monkeypatch.setattr(study, "newey_west", lambda x, lags=1, real=study.newey_west: real(list(x) * 3, lags))  # short synthetic sample
    w, members = synthetic_study()
    spy = study.fund_returns(w, (study.SPY,), pd.Series(dtype=float, index=pd.DatetimeIndex([])))
    assert spy.iloc[0] == pytest.approx(0.01)
    first, table = study.evaluate(w, members, spy[spy.index > Q[4]], spy[spy.index > Q[4]])
    second, _ = study.evaluate(w, members, spy[spy.index > Q[4]], spy[spy.index > Q[4]])
    assert first["verdict"] in {"ADOPT_CANDIDATE", "REJECT", "INCONCLUSIVE"} and first["primary"] == second["primary"]
    assert table.index[0] == Q[5] and set(first["conditions"]) == set("12345678")
    assert len(study.later_returns(w, members)) == len(members)


def test_group_a_equals_a_direct_calculation():
    w, members = synthetic_study()
    got, _ = study.run(w, members, ("A",), cost=0.0)
    direct = []
    for t, m in members.groupby("formation"):
        if t < Q[5] <= t + 4 * QE:
            direct.append(np.mean([w.price[Q[5]][c] / w.price[t][c] - 1 for c in m["cusip"]]))
    assert got["A"][Q[5]] == pytest.approx(np.mean(direct))


def test_year_to_date_columns_are_differenced():
    ends = pd.to_datetime(["2000-03-31", "2000-06-30", "2000-09-30", "2001-03-31", "2001-06-30"])
    rows = pd.DataFrame({"accession": list("abcde"), "filed": ends + pd.Timedelta(days=40), "end": ends, "span": "Q",
                         "cur": [110.0, 230, 360, 130, 270], "prior": [100.0, 200, 300, 110, 230]})
    got = interim(rows)
    assert got[ends[1]][:2] == (120, 100) and got[ends[2]][:2] == (130, 100) and got[ends[4]][:2] == (140, 120)


def test_repeated_period_label_moves_to_the_next_quarter():
    rows = pd.DataFrame({"accession": ["a", "b"], "filed": pd.to_datetime(["2002-04-12", "2002-07-12"]),
                         "end": pd.to_datetime(["2002-02-28", "2002-02-28"]), "span": "Q", "cur": [1.0, 2.0], "prior": [1.0, 1.0]})
    assert sorted(interim(rows)) == [pd.Timestamp("2002-02-28"), pd.Timestamp("2002-05-31")]


def test_percent_and_footnote_columns_are_not_the_prior_year():
    assert statements.clean_pair([5219277.0, 100.0, 4434954.0, 100.0]) == [5219277.0, 4434954.0]
    assert statements.clean_pair([4098.0, 13.0, 3633.0, 2992.0]) == [4098.0, 3633.0, 2992.0]
    assert statements.clean_pair([1008.0, 20509.0]) is None


def test_selling_expense_is_not_revenue():
    assert statements.REV_WIDE.match("Net patient service revenue") and not statements.REV_WIDE.match("Sales and marketing")
