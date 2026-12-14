import gzip
import json
from hashlib import sha256
from tempfile import TemporaryDirectory
from unittest import TestCase
from pathlib import Path

from research.integrated_decision_tool_v1.codex_replay_math import performance, period_step
from research.integrated_decision_tool_v1.codex_source_provider import (
    gross_etf_index,
    krx_price_returns,
    read_corrected_kodex_market_tr,
    read_etf_parts,
    read_krx_prices,
)


class TestCodexSources(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.dates = ["2020-01-02", "2020-01-03"]

    def put(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path, sha256(data).hexdigest()

    def test_etf_cash_reinvested_once_and_bases_stay_separate(self):
        levels, levels_hash = self.put(
            "levels.csv",
            b"session,nav_ex_cash,market_close\n2020-01-02,100,120\n2020-01-03,95,115\n",
        )
        cash, cash_hash = self.put("cash.csv", b"ex_date,gross_cash_per_share\n2020-01-03,5\n")
        parts = read_etf_parts(levels, cash, levels_sha256=levels_hash, cash_sha256=cash_hash, basis="nav_ex_cash")
        self.assertEqual(list(gross_etf_index(*parts).values()), [1, 1])
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            read_etf_parts(levels, cash, levels_sha256=levels_hash, cash_sha256="0" * 64, basis="market_close")

    def test_corrected_tr_is_used_as_provided(self):
        basis = "OFFICIAL_KODEX_200_RAW_MARKET_QUOTES_WITH_COMPLETE_GROSS_CASH_REINVESTMENT_ONCE; FIXTURE"
        payload = {"basis": basis, "benchmarkQuotes": [{"date": date, "Close": 100 + i}
                                                     for i, date in enumerate(self.dates)]}
        source, digest = self.put("corrected.json", json.dumps(payload).encode())
        self.assertEqual(read_corrected_kodex_market_tr(source, sha256=digest, basis=basis)[self.dates[1]], 101)
        with self.assertRaisesRegex(ValueError, "corrected KODEX"):
            read_corrected_kodex_market_tr(source, sha256=digest, basis="PRICE_ONLY")

    def test_krx_refuses_unknown_actions_and_missing_quotes(self):
        payload = [
            {"date": date, "ticker": "A.KS", "region": "KR", "close": 100 / ratio, "listedShares": 1000 * ratio}
            for date, ratio in zip(self.dates, (1, 2), strict=True)
        ]
        path, digest = self.put("bars.gz", gzip.compress("\n".join(map(json.dumps, payload)).encode()))
        rows = read_krx_prices(path, sha256=digest, sessions=set(self.dates), tickers={"A.KS"})
        with self.assertRaisesRegex(ValueError, "Unreconciled listed-share change"):
            krx_price_returns(rows, self.dates, {"A.KS"}, share_factors={})
        factor = {(self.dates[1], "A.KS"): 2}
        self.assertEqual(krx_price_returns(rows, self.dates, {"A.KS"}, share_factors=factor), {"A.KS": 0})
        with self.assertRaisesRegex(ValueError, "Missing held quote"):
            krx_price_returns(rows, self.dates, {"B.KS"}, share_factors=factor)


class TestCodexReplayMath(TestCase):
    def test_initial_buy_does_not_borrow_for_fee(self):
        out = period_step({}, {"A": 1}, {"A": 0.1}, buy_rate=0.01, sell_rate=0.02, cash_return=0)
        self.assertAlmostEqual(out["buy_notional"] + out["trading_cost"], 1)
        self.assertAlmostEqual(out["return"], 1.1 / 1.01 - 1)
        self.assertEqual(out["ending_cash_weight"], 0)

    def test_cash_and_sell_tax_enter_separately(self):
        out = period_step({"A": 0.5}, {}, {}, buy_rate=0.01, sell_rate=0.02, cash_return=0.01)
        self.assertAlmostEqual(out["trading_cost"], 0.01)
        self.assertAlmostEqual(out["return"], 0.99 * 1.01 - 1)
        self.assertEqual(out["ending_cash_weight"], 1)

    def test_missing_and_zero_returns_are_distinct(self):
        with self.assertRaisesRegex(ValueError, "Missing held returns"):
            period_step({}, {"A": 1}, {}, buy_rate=0, sell_rate=0, cash_return=0)
        out = period_step({}, {"A": 1}, {"A": 0}, buy_rate=0, sell_rate=0, cash_return=0)
        self.assertAlmostEqual(out["return"], 0)

    def test_metrics_include_initial_loss_and_all_downside_observations(self):
        out = performance([-0.20, 0.10], periods_per_year=12, risk_free_annual=0)
        self.assertAlmostEqual(out["mdd"], -0.20)
        self.assertAlmostEqual(out["sortino"], (-0.05 / (0.04 / 2) ** 0.5) * 12 ** 0.5)
        one = performance([0.05], periods_per_year=12, risk_free_annual=0)
        self.assertIsNone(one["sharpe"])
        self.assertIsNone(one["sortino"])
