"""공용 통계: 월 묶음(cluster)·블록 부트스트랩. 난수 시드는 LOCK에 고정."""
from __future__ import annotations

import numpy as np

SEED = 20261221
DRAWS = 10_000
ALPHA = 0.05 / 4          # 주 주장 4개 Bonferroni → 양측 98.75%


def interval(draws, alpha):
    d = np.asarray(draws, float)
    d = d[np.isfinite(d)]
    return [float(np.quantile(d, alpha / 2)), float(np.quantile(d, 1 - alpha / 2))]


def cluster_bootstrap(values, clusters, stat, strata=None, draws=DRAWS, seed=SEED):
    """clusters(상장월)를 층(strata, 연도) 안에서 복원추출하고 stat(index)를 계산한다."""
    clusters = np.asarray(clusters)
    strata = np.zeros(len(clusters), int) if strata is None else np.asarray(strata)
    rng = np.random.default_rng(seed)
    groups = []
    for s in np.unique(strata):
        ids = [np.flatnonzero((clusters == c) & (strata == s)) for c in np.unique(clusters[strata == s])]
        groups.append(ids)
    out = np.empty(draws)
    for b in range(draws):
        idx = np.concatenate([np.concatenate([ids[k] for k in rng.integers(0, len(ids), len(ids))]) for ids in groups])
        out[b] = stat(idx)
    return out


def block_bootstrap_mean(x, block=12, draws=DRAWS, seed=SEED):
    """원형 블록 부트스트랩 평균(월 수열)."""
    x = np.asarray(x, float)
    n = len(x)
    rng = np.random.default_rng(seed)
    k = int(np.ceil(n / block))
    starts = rng.integers(0, n, (draws, k))
    idx = (starts[:, :, None] + np.arange(block)) % n
    return x[idx.reshape(draws, -1)[:, :n]].mean(axis=1)
