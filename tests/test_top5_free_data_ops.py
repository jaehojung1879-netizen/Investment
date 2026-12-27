"""네트워크·키 없이 도는 검사."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

OPS = Path(__file__).resolve().parents[1] / "research/top5_free_data_ops_v1/ops"
sys.path.insert(0, str(OPS))
import collect
import paper
import repair
import rules
import run_month
import schedule
import signals as SG
import site_payload

SIGN = json.loads((Path(rules.__file__).parent / "data/anchor.json").read_text())["sign"]
UTC = timezone.utc


def ts(x):
    return pd.Timestamp(x)


def fact(tag, start, end, val, filed, form="10-Q", accn="a"):
    return dict(tag=tag, start=ts(start) if start else pd.NaT, end=ts(end), val=float(val), filed=ts(filed), form=form, accn=accn, cik=1)


def firm(rows, asof):
    # 저장소 공용 환경에는 pyarrow가 없다. 파일 읽기만 대체하고 계산은 운용 코드를 그대로 쓴다.
    with mock.patch.object(SG.pd, "read_parquet", return_value=pd.DataFrame(rows)) as read:
        F = SG.Firm("facts", 1); read.assert_called_once_with("facts/1.pq"); return F.at(ts(asof))


class FakePx:
    def __init__(self, splits=()): self.sp = {"T": [(ts(d), k) for d, k in splits]}
    def adj(self, t, d): return float(np.prod([k for e, k in self.sp.get(t, []) if e > d]))


class Rules(unittest.TestCase):
    def frame(self, n=40):
        r = np.random.default_rng(1); raw = pd.DataFrame(r.normal(size=(n, 13)), index=[f"S{i}" for i in range(n)], columns=rules.FS)
        return raw, pd.Series("BusEq", raw.index), pd.Series(1e10, raw.index), pd.Series(np.arange(n, dtype=float), raw.index)

    def test_linked_issuer_uses_the_same_scale(self):
        raw, sec, cap, iss = self.frame(); raw.loc["S1"] = raw.loc["S0"]; iss["S1"] = iss["S0"]
        info, z = rules.rank(raw, SIGN, sec, cap, 1e9, iss)
        self.assertTrue(z["ShareIss1Y"].between(-.5, .5).all()); kept = [t for t in ("S0", "S1") if info["rank"][t] == info["rank"][t]]; self.assertEqual(len(kept), 1)
        p, _ = rules.percentiles(raw, SIGN); self.assertLess(abs(z.loc["S0", "ShareIss1Y"] - p.loc["S0", "ShareIss1Y"]), .06)

    def test_minimum_signals_sector_and_cap(self):
        raw, sec, cap, iss = self.frame(); raw.iloc[0, 7:] = np.nan; sec["S1"] = "Money"; cap["S2"] = 1e8; info, _ = rules.rank(raw, SIGN, sec, cap, 1e9, iss)
        self.assertTrue(info.loc[["S0", "S1", "S2"], "rank"].isna().all()); self.assertIn("FEWER_THAN_8", info.excluded["S0"]); self.assertEqual(info.excluded["S1"], "NOT_BUSEQ"); self.assertIn("MCAP", info.excluded["S2"])


class Universe(unittest.TestCase):
    def build(self, n):
        t = [f"S{i}" for i in range(n)]; px = pd.concat([pd.DataFrame(dict(t=t, ym=ym, ts=ts(d), c=10., v=np.arange(n, 0, -1.) * 1e6, adj=10.)) for ym, d in ((202610, "2026-10-30"), (202612, "2026-12-24"))])
        m = pd.DataFrame(dict(ticker=t, cik=range(n), common_verified=1, name="X Common Stock", first_trade="2000-01-01")); m.loc[0, ["common_verified", "name"]] = [0, "Q ETF"]; m.loc[1, ["common_verified", "name"]] = [0, "R Realty Common Stock"]; m.loc[3, ["common_verified", "first_trade"]] = [0, "2026-03-02"]; m.loc[4, ["common_verified", "name", "first_trade"]] = [0, "Z American Depositary Shares", "2026-03-02"]
        return run_month.universe(px, m[m.ticker != "S5"], 202612)

    def test_rank_counts_common_stocks_only(self):
        u = self.build(1100); self.assertEqual(len(u), 1000); self.assertFalse({"S0", "S1", "S4", "S5"} & set(u.index)); self.assertIn("S3", u.index); self.assertIn("S1003", u.index); self.assertNotIn("S1004", u.index); self.assertEqual(u.attrs["unmapped"], ["S5"])

    def test_short_price_data_stops_the_run(self):
        with self.assertRaises(SystemExit): self.build(900)


class Signals(unittest.TestCase):
    def test_filing_after_asof_is_invisible(self):
        F = firm([fact("Assets", None, "2025-12-31", 1, "2026-02-01", "10-K"), fact("Assets", None, "2025-12-31", 9, "2026-12-27", "10-K/A")], "2026-12-24"); self.assertEqual(F.B[("Assets", ts("2025-12-31"))][0], 1.)

    def test_split_moves_shares_only_from_its_date(self):
        rows = [fact("EntityCommonStockSharesOutstanding", None, "2025-05-01", 100, "2025-05-02"), fact("EntityCommonStockSharesOutstanding", None, "2026-05-01", 990, "2026-05-02")]; F = firm(rows, "2026-12-24"); px = FakePx([("2025-09-01", 10)])
        self.assertEqual(SG.shares(F, px, "T", 202506, None), 1000.); self.assertAlmostEqual(SG.shares(F, px, "T", 202606, None) / SG.shares(F, px, "T", 202506, None) - 1, -.01)

    def test_quarters_come_from_cumulative_reports(self):
        rows = [fact("Revenues", "2025-01-01", "2025-03-31", 10, "2025-05-01"), fact("Revenues", "2025-01-01", "2025-06-30", 22, "2025-08-01"), fact("Revenues", "2025-01-01", "2025-09-30", 36, "2025-11-01"), fact("Revenues", "2025-01-01", "2025-12-31", 52, "2026-02-01", "10-K")]
        self.assertEqual(SG.quarters(firm(rows, "2026-12-24"), ["Revenues"], "ytd").tolist(), [10, 12, 14, 16])

    def test_share_count_filed_in_thousands_is_repaired(self):
        self.assertEqual(SG.unitfix(155.9e3, 155e6), 155.9e6); self.assertEqual(SG.unitfix(155.9e6, 155e6), 155.9e6)

    def test_unit_guard_uses_traded_value(self):
        self.assertEqual(run_month.unit_guard(272590.654, 50., 3e9), 272590654.); self.assertEqual(run_month.unit_guard(1.5e11, 60., 3e9), 1.5e11); self.assertEqual(run_month.unit_guard(1.5e14, 60., 3e9), 1.5e11); self.assertEqual(run_month.unit_guard(1.4e10, 345., 2e11), 1.4e10)

    def test_surprise_needs_history_and_matches_formula(self):
        q = pd.date_range("2020-03-31", periods=26, freq="QE"); x = pd.Series(np.random.default_rng(2).normal(size=26).cumsum(), q); g = x - x.shift(4); s = g - pd.concat([g.shift(i) for i in range(1, 9)], axis=1).mean(axis=1)
        self.assertAlmostEqual(SG.surprise(x, q[-1]), s.iloc[-1] / s.iloc[-9:-1].std(ddof=1)); self.assertTrue(np.isnan(SG.surprise(x.iloc[:5], q[4])))


class Paper(unittest.TestCase):
    L = dict(signalMonth=202612, asOf="2026-12-31", status="APPROXIMATE", ruleVersion="x", codeSha256="y", coverage={}, lists={k: [dict(ticker=t, score=1.) for t in "ABCDE"] for k in ("top5", "top10", "top20")}); NOW = datetime(2026, 12, 31, 22, 0, tzinfo=UTC)

    def test_calendar(self):
        self.assertEqual(paper.last_session(202612), date(2026, 12, 31)); self.assertEqual(paper.next_session(date(2026, 12, 31)), date(2027, 1, 4)); self.assertIn(date(2027, 3, 26), paper.holidays(2027)); self.assertIn(date(2027, 12, 24), paper.holidays(2027)); self.assertEqual(paper.last_session(202705), date(2027, 5, 28))

    def test_no_backdating_no_duplicate_no_tampering(self):
        with tempfile.TemporaryDirectory() as d:
            p = f"{d}/l.jsonl"
            for bad in (datetime(2026, 12, 31, 20, 0, tzinfo=UTC), datetime(2027, 1, 4, 14, 0, tzinfo=UTC)):
                with self.assertRaises(SystemExit): paper.receipt(self.L, p, bad)
            with self.assertRaises(SystemExit): paper.receipt({**self.L, "asOf": "2026-12-24"}, p, self.NOW)
            r = paper.receipt(self.L, p, self.NOW); self.assertEqual((r["startPhase"], r["executionSession"]), (0, "2027-01-04"))
            with self.assertRaises(SystemExit): paper.receipt(self.L, p, self.NOW)
            self.assertEqual(len(paper.read(p)), 1); t = Path(p).read_text(); Path(p).write_text(t.replace('"A"', '"Z"'))
            with self.assertRaises(SystemExit): paper.read(p)

    def test_blocked_list_has_no_holdings_anywhere(self):
        with tempfile.TemporaryDirectory() as d:
            b = {**self.L, "status": "BLOCKED_LOW_COVERAGE", "lists": {}}; r = paper.receipt(b, f"{d}/l", self.NOW); self.assertIsNone(r["holdings"]); s = site_payload.build(b, f"{d}/l"); self.assertIsNone(s["lists"]); self.assertIn("실전 채택 금지", s["label"])

    def test_performance_costs_and_missing_price(self):
        i = pd.bdate_range("2027-01-04", periods=5); D = pd.DataFrame({**{t: 1.1 ** np.arange(5) for t in "ABCDE"}, "SPY": 1.}, i)
        with tempfile.TemporaryDirectory() as d:
            r = [paper.receipt(self.L, f"{d}/l", self.NOW)]; self.assertAlmostEqual(paper.performance(r, D)["0"]["returnPct"], round((1.1 ** 4 * .9975 - 1) * 100, 2)); self.assertEqual(paper.performance(r, D.drop(columns="C")), {})

    def test_schedule(self):
        self.assertEqual(schedule.resolve("", self.NOW), ("yes", 202612)); self.assertEqual(schedule.resolve("", datetime(2027, 1, 2, 3, tzinfo=UTC)), ("yes", 202612)); self.assertEqual(schedule.resolve("", datetime(2027, 1, 15, tzinfo=UTC))[0], "no")


class Collection(unittest.TestCase):
    def test_absent_key_is_reported_and_never_called(self):
        with mock.patch.dict(os.environ, {"FINNHUB_API_KEY": ""}), mock.patch("subprocess.run") as run:
            self.assertEqual(collect.finnhub_gap(".", "x", ["A"], "2026-12-24"), "KEY_NOT_INJECTED"); run.assert_not_called()

    def test_key_value_is_never_printed_or_passed_as_argument(self):
        with mock.patch.dict(os.environ, {"FINNHUB_API_KEY": "SECRETVALUE"}), mock.patch.object(collect, "sec_reachable", return_value=(False, "HTTP_403")), mock.patch("subprocess.run") as run:
            run.return_value.returncode = 0; b = io.StringIO()
            with contextlib.redirect_stdout(b): collect.main(["check"])
            collect.finnhub_gap(".", "x", ["A"], "2026-12-24"); self.assertNotIn("SECRETVALUE", b.getvalue()); self.assertNotIn("SECRETVALUE", " ".join(run.call_args[0][0]))

    def test_repair_comparison_separates_outcomes(self):
        S = {a: dict(ticker=a, form="10-K", periodEnd="x", statements=dict(bs=[dict(concept="us-gaap_Assets", value=10), dict(concept="us-gaap_LiabilitiesAndStockholdersEquity", value=10)])) for a in ("1", "2", "3")}
        got = [dict(accession="1", statements=dict(bs=[dict(concept="us-gaap_Assets", value=10), dict(concept="us-gaap_LiabilitiesAndStockholdersEquity", value=10)])), dict(accession="2", statements=dict(bs=[]))]; c = repair.compare(got, S)
        self.assertEqual(c.status.tolist(), ["RESTORED", "RETURNED_WITHOUT_BALANCE_SHEET", "NOT_RETURNED"]); self.assertTrue(c.assetsEqualLiabilitiesAndEquity[0])

    def test_supplement_balances(self):
        n = 0
        for r in repair.supplement().values():
            b = {e["concept"]: e["value"] for e in r["statements"]["bs"]}
            if "us-gaap_LiabilitiesAndStockholdersEquity" in b: self.assertLessEqual(abs(b["us-gaap_Assets"] - b["us-gaap_LiabilitiesAndStockholdersEquity"]), max(1, 1e-6 * abs(b["us-gaap_Assets"]))); n += 1
        self.assertGreater(n, 1200)


if __name__ == "__main__":
    unittest.main()
