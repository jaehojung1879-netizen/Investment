# Global Alpha & Buffett Research Program v1

Independent of the Long-Horizon Alpha Atlas (read-only reference, commit `cbf60952`). Start with [REPORT-ko.md](REPORT-ko.md).

| Path | Content | Outcome read? |
|---|---|---|
| `sources/` | manifest of 399 captured files (SHA-256, vintage, rights), table coverage, country x period eligibility | metadata only |
| `theory/` | 15-family hypothesis and counter-evidence map; OSAP publication timeline | published facts only |
| `buffett/` | Berkshire published annual performance; Frazzini-Kabiller-Pedersen published tables | published, not recomputed |
| `mapping/` | Investment <-> external factor map by definition (28 rows) | none |
| `prereg/` | horizon-structure (E1), era-decay, Buffett replication specs; MDE table | none |
| `approval/` | E1 approval packet: exact digests, command; `historical_execution_authorized: false` | none |
| `code/` | capture, inspection and spec builders; gated E1 runner | runner refuses without owner authorization |

Raw vendor files are never committed (rights). Re-capture with `code/fetch_sources.py` and match every digest.
Tests: `tests/test_global_alpha_buffett_v1.py` (synthetic only).
