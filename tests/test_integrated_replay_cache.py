import numpy as np
import pandas as pd
import pytest

from research.integrated_decision_tool_v1 import backtest_runner as legacy
from research.integrated_decision_tool_v1.codex_replay_cache import (
    PrefixPrices, SyntheticR5Inputs, synthetic_check,
)


def test_split_cache_preserves_prefix_expiry_and_delayed_registry_witness():
    index = pd.bdate_range("2024-01-01", periods=60)
    close = np.r_[np.repeat(200., 10), np.repeat(100., 38), np.repeat(50., 12)]
    shares = np.r_[np.repeat(100., 29), np.repeat(200., 21), np.repeat(400., 10)]
    frame = pd.DataFrame({"Close": close, "ListedShares": shares}, index=index)
    cache = PrefixPrices(frame)
    for end in range(1, len(frame)):
        assert cache.period(index[0], index[end]) == pytest.approx(
            legacy.BUILD.split_adjusted_return(frame, index[0], index[end]))
        assert cache.period(index[0], index[end]) == pytest.approx(
            PrefixPrices(frame.iloc[:end+1]).period(index[0], index[end]))
    assert cache.period(index[0], index[25]) == pytest.approx(-.5)
    assert cache.period(index[0], index[29]) == pytest.approx(0)
    assert cache.period(index[10], index[29]) == pytest.approx(0)


def test_all_rules_and_variants_preserve_legacy_path_on_invented_data():
    r = synthetic_check(18, 6)
    assert r["cells"] == 12
    assert 0 < r["blockedCells"] < 12
    assert r["maxAbsoluteError"] < 1e-10
    assert r["cachedOperations"]["uniquePriceRequests"] < r["legacyOperations"]["priceRequestsIncludingUnheld"]


def test_replay_parity_entry_rejects_a_real_or_unmarked_provider():
    with pytest.raises(ValueError, match="invented bars only"):
        SyntheticR5Inputs(object())
