"""Invariants of the committed Active Alpha policy v1 model portfolios (research only; reads no forward return)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research" / "active_alpha_policy_v1" / "model-portfolios-20261208.json"


@pytest.fixture(scope="module")
def res() -> dict:
    return json.loads(OUT.read_text())


def test_kr_book_is_fully_invested_and_capped(res):
    for plan in res["kr"]["plans"].values():
        w = plan["weights"]
        assert abs(sum(w.values()) - 1) < 1e-9
        assert max(w.values()) <= 0.10 + 1e-9
        assert w.get("000660.KS", 0) + w.get("402340.KS", 0) <= 0.10 + 1e-9  # R1: holding company shares the cap


def test_overlays_only_subtract(res):
    for t, c in res["kr"]["cards"].items():
        assert set(c["thesesKept"]) <= set(c["legsK4"]), t
        assert set(c["thesesKept"]).isdisjoint(c["thesesRemoved"]), t
        held = t in res["kr"]["targetFull"]
        assert held == bool(c["thesesKept"]), t
        if c["financial"] or c["holdingCompany"]:
            assert "VALUE" not in c["thesesKept"], t


def test_each_kr_thesis_keeps_about_its_third(res):
    # every leg is renormalised inside itself; only the joint holding/subsidiary cap can move a budget
    for share in res["kr"]["thesisMix"].values():
        assert abs(share - 1 / 3) < 0.02


def test_us_book_keeps_the_index_cap_and_drops_thesis_breaks(res):
    us = res["us"]
    assert abs(sum(us["orderable"].values()) - 1) < 1e-9
    assert max(us["orderable"].values()) <= 0.09 + 1e-9
    assert not set(us["orderable"]) & set(res["thesisBreaks"])
    assert set(us["orderable"]) <= set(us["target"])


def test_integer_plans_never_overspend(res):
    for plan in [p["plan"] for p in res["kr"]["plans"].values()] + [res["us"]["plan"]]:
        assert plan["invested"] <= plan["capital"] + 1e-6
        assert all(line["shares"] >= 0 for line in plan["lines"])
