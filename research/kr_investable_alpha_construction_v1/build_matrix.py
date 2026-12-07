"""Build the Phase B PIT matrix and the pinned inputs into a scratch directory (development cache).

  python build_matrix.py <scratch dir>
"""
import pickle, sys, time
from pathlib import Path
sys.path.insert(0, "/home/user/Investment")
from pipeline import kr_alpha_atlas_inputs as AI, kr_alpha_atlas_matrix as M, regional_alpha_features as RAF
S = Path(sys.argv[1])  # scratch directory outside the repository
t = time.time()
inputs = AI.load_inputs("4ea107ed0cde289f0a049a65ff13d2441a786710", str(S / "empty"))
print("inputs", time.time() - t, inputs.trading_value_basis, flush=True)
(S / "inputs.pkl").write_bytes(pickle.dumps(inputs))
dates = RAF.weekly_grid("2013-01-01", "2026-09-14", "KR")
c = {}
m = M.build_matrix(inputs, dates, c)
print("matrix", time.time() - t, m.values.shape, flush=True)
(S / "matrix.pkl").write_bytes(pickle.dumps(m))
print("digest", m.digest())
