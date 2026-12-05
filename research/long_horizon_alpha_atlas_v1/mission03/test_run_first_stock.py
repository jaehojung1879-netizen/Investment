import gzip
import json
import math
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import run_first_stock as run


class AccountingTests(unittest.TestCase):
    def test_buy_fee_is_paid_from_cash_and_weights_drift(self):
        mix, base, single = run.paired([100, 200], [100, 100], "2026-01-02", 1)
        investable = 1 / (1 + .2 * .00055 + .8 * .00025)
        expected_sale = investable * (.4 * .00255 + .8 * .00025)
        self.assertAlmostEqual(mix["invested"], investable)
        self.assertAlmostEqual(mix["invested"] + mix["buy_fee"], 1)
        self.assertAlmostEqual(mix["net_wealth"], 1.2 * investable - expected_sale)
        self.assertAlmostEqual(base["net_wealth"], (1 - .00025) / (1 + .00025))
        self.assertAlmostEqual(single["gross_wealth"], 2)
        self.assertAlmostEqual(run.annual_spread(mix, base), 100 * (
            math.sqrt(mix["net_wealth"]) - math.sqrt(base["net_wealth"])))

    def test_drawdown_includes_initial_and_terminal_costs(self):
        result = run.metrics([[100, 200, 100]], (1,), (10,), (20,))
        self.assertAlmostEqual(result["max_drawdown"], .998 / 2 - 1)
        down = run.metrics([[100, 99]], (1,), (10,), (20,))
        self.assertAlmostEqual(down["max_drawdown"], down["net_wealth"] - 1)

    def test_adjusted_level_applied_once(self):
        # Raw 100 -> 50 due to a 2:1 split, then distribution 5 on raw 50
        # under a synthetic ex-price basis. Input has already encoded both.
        result = run.metrics([[100, 100, 110]], (1,), (0,), (0,))
        self.assertAlmostEqual(result["net_wealth"], 1.1)

    def test_zero_nan_missing_and_mismatched_legs_fail(self):
        for prices in ([[100, 0]], [[100, math.nan]], [[]], [[100, 100], [100]]):
            with self.subTest(prices=prices), self.assertRaises(ValueError):
                run.metrics(prices, (1,), (0,), (0,))

    def test_cost_and_sell_tax_boundaries(self):
        self.assertEqual(run.stock_sell_bps("2020-12-31"), 30.5)
        self.assertEqual(run.stock_sell_bps("2021-01-01"), 28.5)
        self.assertEqual(run.stock_sell_bps("2024-01-01"), 23.5)
        self.assertEqual(run.stock_sell_bps("2025-01-01"), 20.5)
        self.assertEqual(run.stock_sell_bps("2026-01-01"), 25.5)
        args = ([100, 111], [100, 105], "2026-01-01")
        self.assertGreater(run.paired(*args, 1)[0]["net_wealth"], run.paired(*args, 3)[0]["net_wealth"])

    def test_fixed_504_and_diagnostics_on_generated_data(self):
        sessions = [(date(2000, 1, 1) + timedelta(i)).isoformat() for i in range(507)]
        stock, etf = "000001.KS", run.ETF
        levels = {stock: {d: 100 + i / 10 for i, d in enumerate(sessions)},
                  etf: dict.fromkeys(sessions, 100)}
        row = dict(decision=sessions[0], entry=sessions[1], exit_H504=sessions[505], selected_stock=stock)
        result = run.evaluate([row], sessions, levels, {(sessions[0], stock): "UNKNOWN"})
        info = result["diagnostics"]
        self.assertEqual(result["horizon_sessions"], 504)
        self.assertEqual(info["market_states"]["FLAT"]["n"], 1)
        self.assertEqual(info["leave_one_stock_out"], {stock: None})
        self.assertAlmostEqual(info["contribution_total_pp"], info["date_equal"]["mean_pp"])
        with self.assertRaises(ValueError):
            run.evaluate([row | {"exit_H504": sessions[504]}], sessions, levels, {(sessions[0], stock): "UNKNOWN"})

    def test_concentration_subsets_and_consecutive_episodes(self):
        symbols = [run.TOP_THREE[0], run.TOP_THREE[0], run.TOP_THREE[1], run.TOP_THREE[0], "111111.KS"]
        values = [1.0, 2.0, 5.0, 4.0, -2.0]
        rows = [dict(decision=str(i), ticker=ticker, sector="FINANCIALS",
                     strategy_excess_pp=v, stock_excess_pp=2*v, benchmark={"gross_wealth": 1.2})
                for i, (ticker, v) in enumerate(zip(symbols, values))]
        a = run.diagnostics(rows)
        self.assertEqual(len(a["episodes"]), 4)
        self.assertEqual(a["exclude_mkif"]["n"], 2)
        self.assertEqual(a["exclude_top_three"]["n"], 1)
        self.assertEqual(a["market_states"]["UP"]["n"], 5)
        self.assertAlmostEqual(a["contribution_total_pp"], sum(values) / 5)


class SafetyTests(unittest.TestCase):
    def test_failed_run_keeps_lock_and_publishes_no_partial_result(self):
        with tempfile.TemporaryDirectory() as folder:
            lock = Path(folder) / "lock"
            with self.assertRaisesRegex(ValueError, "fixture"):
                run.run_once(lock, {"case": "synthetic"}, lambda: (_ for _ in ()).throw(ValueError("fixture")))
            self.assertTrue((lock / "STARTED.json").exists())
            self.assertTrue((lock / "FAILED.json").exists())
            self.assertFalse((lock / "result.json").exists())
            with self.assertRaises(FileExistsError):
                run.run_once(lock, {}, lambda: self.fail("would execute twice"))

    def test_success_keeps_lock_and_result(self):
        with tempfile.TemporaryDirectory() as folder:
            lock = Path(folder) / "lock"
            run.run_once(lock, {}, lambda: {"synthetic": True})
            self.assertEqual(json.loads((lock / "result.json").read_text()), {"synthetic": True})
            with self.assertRaises(FileExistsError):
                run.run_once(lock, {}, lambda: self.fail("would execute twice"))

    def test_blocked_packet_denies_before_reading_any_approval_or_prices(self):
        with patch.object(run, "read_json") as read:
            with self.assertRaisesRegex(ValueError, "blocked"):
                run.authorizations({"state": "SOURCE_BLOCKED"}, "declared", Path("missing"), Path("missing"))
            read.assert_not_called()

    def test_verified_archive_benchmark_and_exclusive_override(self):
        dates = ["2000-01-01", "2000-01-02"]
        ticker = "000001.KS"
        source = [dict(ticker=ticker, date=d, Close=100) for d in dates]
        source += [dict(ticker=run.ETF, date=d, Close=999) for d in dates]
        raw = json.dumps(source).encode()
        digest = run.sha(raw)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = root / "fixture.zip"
            with ZipFile(archive, "w") as zip_file:
                zip_file.writestr(f"ledger/replay-inputs/objects/{digest}.json.gz", gzip.compress(raw))
            correction = root / "corrected.json"
            correction.write_text(json.dumps(dict(
                finalSessionQuotes=[dict(ticker=ticker, date=dates[1], Close=101)],
                benchmarkQuotes=[dict(date=d, Close=105) for d in dates])))
            replacement = root / "replacement.csv"
            replacement.write_text("date,total_return_level\n2000-01-01,75\n2000-01-02,76\n")
            packet = dict(sources=dict(
                archive=dict(sha256=run.file_sha(archive)),
                corrected_inputs=dict(filename=correction.name, sha256=run.file_sha(correction))),
                replay_price_objects={"price/2000-01":digest}, total_return_replacements={})
            rows = [dict(selected_stock=ticker, entry=dates[0], exit_H504=dates[1])]
            levels = run.load_levels(packet, archive, root, rows, dates)
            self.assertEqual(levels, {ticker: {dates[0]: 100, dates[1]: 101}, run.ETF: dict.fromkeys(dates, 105)})
            packet["total_return_replacements"] = {ticker: dict(
                filename=replacement.name, sha256=run.file_sha(replacement),
                basis="INDEPENDENTLY_VERIFIED_COMPLETE_TOTAL_RETURN")}
            levels = run.load_levels(packet, archive, root, rows, dates)
            self.assertEqual(levels[ticker], {dates[0]: 75, dates[1]: 76})
            replacement.write_text("date,total_return_level\n2000-01-01,75\n")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                run.load_levels(packet, archive, root, rows, dates)
            packet["total_return_replacements"][ticker]["sha256"] = run.file_sha(replacement)
            with self.assertRaisesRegex(ValueError, "Missing or invalid"):
                run.load_levels(packet, archive, root, rows, dates)

    def test_exact_review_hash_and_different_reviewer(self):
        packet = {"state":"READY_FOR_OWNER_AUTHORIZATION","preparer":"Codex","owner":"operator",
                  "unresolved_material_events":[]}
        with tempfile.TemporaryDirectory() as folder:
            review, owner = Path(folder) / "review", Path(folder) / "owner"
            review.write_text(json.dumps(dict(verdict="ACCEPT", reviewer="external",
                                              packet_sha256="declared", record_url="record")))
            owner.write_text(json.dumps(dict(decision="AUTHORIZE_ONE_HISTORICAL_EXECUTION", owner="operator",
                  packet_sha256="declared", review_sha256=run.file_sha(review), record_url="record")))
            run.authorizations(packet, "declared", review, owner)
            with self.assertRaises(ValueError):
                run.authorizations(packet, "other-digest", review, owner)
            review.write_text(review.read_text().replace("external", "Codex"))
            with self.assertRaises(ValueError):
                run.authorizations(packet, "declared", review, owner)


if __name__ == "__main__":
    unittest.main()
