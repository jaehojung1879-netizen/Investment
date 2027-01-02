import unittest

from scripts.forward_panel import ETFS, START, measure, targets


def record(a, b, c, x, y):
    return dict(asOf=a, executionSession=b, nextReview=c, positions=[
        dict(label=x, targetBps=7000, capBps=7000, eBps=0),
        dict(label=y, targetBps=3000, capBps=0, eBps=3000),
    ])


class Forward(unittest.TestCase):
    def setUp(self):
        self.days = [START, "2027-03-31", "2027-04-01"]
        self.first = record("2026-12-31", START, self.days[1], "X", "Y")
        self.second = record(self.days[1], self.days[2], "2027-06-30", "X", "Z")
        self.px = {k: dict.fromkeys(self.days, 100) for k in (*ETFS, "X", "Y", "Z")}
        self.px["X"].update(dict.fromkeys(self.days[1:], 200))
        self.px["Z"][self.days[2]] = 500

    def test_drift_cost_and_no_early_entry(self):
        a, b, c = measure([self.first, self.second], self.days, self.px)
        self.assertEqual(a["official"], 99.75)
        self.assertAlmostEqual(b["official"], 99.75 * 1.7)
        self.assertAlmostEqual(c["official"], b["official"] * (1 - .6 * .0025))
        self.assertEqual(c["financial"], 99.75 * .995)
        self.assertEqual(c["SPY"], 99.9)
        self.assertEqual(c["cap"], 199.5)

    def test_no_partial_scores(self):
        with self.assertRaises(ValueError):
            measure([self.first], self.days, self.px)
        del self.px["QQQ"][self.days[1]]
        with self.assertRaises(KeyError):
            measure([self.first, self.second], self.days, self.px)
        self.first["positions"][0]["targetBps"] = 3000
        with self.assertRaises(ValueError):
            targets(self.first)
