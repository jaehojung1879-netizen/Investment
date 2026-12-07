"""Phase G: map Investment's signals and models to external academic constructs, by DEFINITION.

Outcome-free. Reads only (a) the definitions written in Investment's own code, cited by path, and
(b) the Atlas model registry at the read-only Atlas commit, to confirm each cited registry entry exists.
No return, IC or NAV is read or computed. Evidence columns QUOTE already-published numbers with their source.

Relation classes (fixed before mapping):
  EXACT_SAME          same formula, same timing, same universe type
  SIMILAR             same economic construct; formula or timing differs in a way unlikely to change the sign
  PARTIAL_OVERLAP     shares a component with the external construct; other components or a transform differ materially
  NEW_INFORMATION     no external construct in the captured sources measures it
  DEFINITION_MISMATCH same NAME as an external factor, materially different construct
  NOT_COMPARABLE      a portfolio rule, gate or model, not a characteristic; no external factor maps to it

Writes mapping/investment-external-map.csv and mapping/investment-external-map-summary.json.
Usage: python -I code/build_investment_mapping.py [--repo REPO_ROOT]
"""
from __future__ import annotations

import collections
import csv
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parents[1]
ATLAS_COMMIT = "cbf60952e9b496119b9ec45e7de1ea52495d7583"
ATLAS_REGISTRY = "research/long_horizon_alpha_atlas_v1/model-registry.jsonl"
RELATIONS = ("EXACT_SAME", "SIMILAR", "PARTIAL_OVERLAP", "NEW_INFORMATION", "DEFINITION_MISMATCH", "NOT_COMPARABLE")
# Candidate reasons an external positive and an Investment negative can both be true (Phase G brief). Each row names the
# candidates that its DEFINITION makes live; none is a measured attribution.
REASONS = ("MARKET", "HORIZON", "DEFINITION", "UNIVERSE", "CONCENTRATION", "COSTS", "INFORMATION_LAG", "CONSTRUCTION",
           "RISK_EXPOSURE", "DATA_DEFECT", "SAMPLE_PERIOD", "BENCHMARK")

ROWS = [
    # ---- production four-factor alpha (pipeline/longterm.py, FACTOR_WEIGHTS 30/25/25/20) --------------------------------
    dict(id="PROD_MOMENTUM_SLEEVE", model="four-factor production (weight 0.30)",
         definition="mean of sector-neutral z of mom121 = Close[T-21]/Close[T-252]-1 and mom6 = Close[T]/Close[T-125]-1; winsor 2.5",
         code="pipeline/longterm.py:288 (momentum_12_1 l.73, momentum_6m l.80)",
         external="UMD / Prior 12-2 (Carhart 1997; French Mom); JKP ret_12_1, ret_6_1",
         externalKeys="french:F-F_Momentum_Factor, 10_Portfolios_Prior_12_2; jkp:ret_12_1, ret_6_1",
         relation="PARTIAL_OVERLAP",
         differences="mom121 equals the 12-2 window; mom6 INCLUDES the most recent month, which the literature removes because of the one-month reversal (Jegadeesh 1990); sector-neutral z removes the industry component that Moskowitz-Grinblatt (1999) find carries much of momentum; blended with mom6 rather than used alone",
         mechanism="B",
         invEvidence="four-factor-signal-attribution-audit-v1: pooled within-region 126D rank IC -0.0015 (raw p 0.92), CI contains zero, KR/US sign disagree (AGENTS.md v2.21)",
         extEvidence="UMD positive in US 1927- and across markets (Asness-Moskowitz-Pedersen 2013) with crash risk (Daniel-Moskowitz 2016); Japan the known exception",
         reasons="DEFINITION;HORIZON;UNIVERSE;CONCENTRATION;SAMPLE_PERIOD;CONSTRUCTION",
         atlas="four-factor-production|momentum;four-factor-signal-attribution-audit-v1|momentum"),
    dict(id="PROD_VALUE_SLEEVE", model="four-factor production (weight 0.25)",
         definition="mean of sector-neutral z of earningsYield, fwdEarningsYield, bookYield, fcfYield at the CURRENT price; live build reads a Yahoo current snapshot (not PIT), replay reads DART/Finnhub PIT filings",
         code="pipeline/longterm.py:289; live-vs-replay basis AGENTS.md v2.23",
         external="HML (Fama-French 1993, B/M with fiscal-year book lagged to June and December ME); HML Devil (Asness-Frazzini 2013, current price); E/P, CF/P sorts; JKP be_me, ni_me, ocf_me",
         externalKeys="french:F-F_Research_Data_Factors HML, Portfolios_Formed_on_BE-ME, _E-P, _CF-P; aqr:HML Devil; jkp:be_me, ni_me, fcf_me",
         relation="PARTIAL_OVERLAP",
         differences="current-price denominators match HML Devil timing, not HML; forward E/P uses analyst forecasts no captured academic factor uses; within-sector z matches intra-industry value (Asness-Porter-Stevens 2000), not the HML industry-inclusive sort; composite of four ratios vs single B/M",
         mechanism="MIXED_A_B",
         invEvidence="pooled 126D rank IC -0.0056 (p 0.74), CI contains zero; KR value missing 55.45% of name-dates (v2.21)",
         extEvidence="HML positive long-run in US and globally; weak/negative US 2007-2020 (value's longest drawdown); Fama-French 2021 'The Value Premium' finds the post-1991 premium smaller and not reliably positive",
         reasons="SAMPLE_PERIOD;DATA_DEFECT;INFORMATION_LAG;UNIVERSE;CONCENTRATION;DEFINITION",
         atlas="four-factor-production|value;four-factor-signal-attribution-audit-v1|value"),
    dict(id="PROD_QUALITY_SLEEVE", model="four-factor production (weight 0.25)",
         definition="mean of sector-neutral z of roe, opMargin, profitMargin, earningsGrowth and -debtToEquity (leverage exempt for financials/utilities/REIT)",
         code="pipeline/longterm.py:291-295",
         external="RMW (Fama-French 2015, operating profitability to book equity); QMJ (Asness-Frazzini-Pedersen 2019: profitability, growth, safety, payout); gross profitability GP/A (Novy-Marx 2013)",
         externalKeys="french:F-F_Research_Data_5_Factors RMW, Portfolios_Formed_on_OP; aqr:QMJ Factors; jkp:qmj, gp_at, ope_be",
         relation="PARTIAL_OVERLAP",
         differences="no gross profitability, no cash-flow profitability, no accruals, no payout, no beta/volatility safety leg; growth is one-period earnings growth, QMJ uses five-year changes; margins are sales-scaled (not asset- or book-scaled as RMW/GP-A); ROE uses net income not operating profit",
         mechanism="MIXED_A_B",
         invEvidence="pooled 126D rank IC -0.0223 (p 0.08), CI contains zero; KR quality missing 53.99% (v2.21)",
         extEvidence="RMW and QMJ positive in US and 24 developed markets in the original papers; Novy-Marx: GP/A as strong as B/M and negatively correlated with it",
         reasons="DEFINITION;DATA_DEFECT;UNIVERSE;HORIZON;SAMPLE_PERIOD",
         atlas="four-factor-production|quality;four-factor-signal-attribution-audit-v1|quality"),
    dict(id="PROD_LOWVOL_SLEEVE", model="four-factor production (weight 0.20)",
         definition="sector-neutral z of -vol252 (annualised total volatility of 252 daily returns), long-only, unlevered",
         code="pipeline/longterm.py:296 (realized_vol_252 l.87)",
         external="BAB (Frazzini-Pedersen 2014, beta-sorted, legs levered to beta 1); total-volatility and IVOL sorts (Ang-Hodrick-Xing-Zhang 2006); French VAR portfolios",
         externalKeys="aqr:Betting Against Beta Equity Factors; french:Portfolios_Formed_on_VAR, _RESVAR, _BETA; jkp:rvol_21d, betabab_1260d",
         relation="DEFINITION_MISMATCH",
         differences="BAB sorts on beta and earns its premium by LEVERING the low-beta leg to beta 1 (the leverage-constraint mechanism); an unlevered long-only low-volatility tilt keeps a market beta below 1 and therefore cannot earn the leverage component, and against a cap-weighted benchmark it loses in rising markets by construction; closer to the French VAR long leg than to BAB",
         mechanism="C",
         invEvidence="pooled 126D rank IC +0.0286 (p 0.15); KR-only +0.0511 [+0.0047,+0.0974] secondary; lowvol-alpha-separation-v1 Case D: removing the sleeve worsened net excess (v2.19); held-name tilt documented (v2.13)",
         extEvidence="BAB positive in US 1926- and 19 of 20 international markets (Frazzini-Pedersen); Novy-Marx-Velikov (2022) argue BAB's published construction overstates investable returns",
         reasons="DEFINITION;CONSTRUCTION;RISK_EXPOSURE;BENCHMARK",
         atlas="four-factor-production|lowvol;four-factor-signal-attribution-audit-v1|lowvol;lowvol-alpha-separation-v1|NO_LOWVOL_IN_ALPHA"),
    dict(id="PROD_FOUR_FACTOR_BLEND", model="four-factor production composite",
         definition="evidence-coverage-shrunk weighted mean of the four sleeves (0.30/0.25/0.25/0.20), percentile-ranked, then a 3-5 name selection with region/sector caps",
         code="pipeline/longterm.py:308-316; pipeline/kelly_portfolio.select_portfolio_by_scores",
         external="Frazzini-Kabiller-Pedersen (2018) systematic Buffett mimic (MKT+HML+BAB+QMJ tilts, top-50 long-only); AQR style composites",
         externalKeys="buffett/buffett-alpha-evidence.json table2_performance_1976_2017.systematicLongOnlyUnlevered_top50EW",
         relation="PARTIAL_OVERLAP",
         differences="FKP's Berkshire loadings are QMJ 0.47, HML 0.40, BAB 0.27, UMD -0.05: Buffett's exposures carry no momentum while Investment gives momentum the largest weight (0.30); FKP lever ~1.7x at a below-T-bill financing cost, Investment holds 3-5 names unlevered with cash; FKP's mimic holds 50 names",
         mechanism="MIXED",
         invEvidence="regional-alpha-model-v1 NO_MODEL_EVIDENCE; benchmark-relative studies v2.11-v2.20 all CONTAIN ZERO or worse; no Investment study promotes",
         extEvidence="FKP mimic: beta 0.85, Sharpe 0.61, IR 0.45, in-sample tilts, no costs (Table 5)",
         reasons="CONCENTRATION;DEFINITION;CONSTRUCTION;UNIVERSE;HORIZON;SAMPLE_PERIOD;COSTS",
         atlas="four-factor-production|blend"),
    # ---- KR S2 / H2 and its variants -------------------------------------------------------------------------------------
    dict(id="KR_S2_H2_B08", model="KR S2 / kr-alpha-signal-v2 H2 / Atlas B08",
         definition="eligible KR Top120 name, within-industry mean percentile of book-to-market and earnings yield in the top tercile, AND TTM net income/assets > 0, OCF/assets > 0, year-on-year OCF change/assets > 0",
         code="pipeline/kr_alpha_signal_v2.py:36-47,141-197",
         external="Piotroski (2000) F-score within high B/M; Novy-Marx (2013) value + profitability; Asness-Frazzini-Pedersen QARP",
         externalKeys="osap:Piotroski (F-score predictor) ; jkp:f_score; french: none",
         relation="SIMILAR",
         differences="3 binary signals (ROA>0, CFO>0, dCFO>0) of Piotroski's 9, no accrual, leverage, liquidity, issuance, margin or turnover tests; within-industry value instead of whole-market B/M quintile; large-cap Top120 universe whereas Piotroski's effect is concentrated in small, low-analyst-coverage, high-B/M firms",
         mechanism="B",
         invEvidence="alpha_mechanism_decomposition_v1: within-industry selection +10.8~+15.7pp vs industry basket, but vs KODEX 200 +1.2/-0.8/+5.7/+2.1pp all CI containing zero; exploratory, exposed history (EVIDENCE-MAP rows #343/#346/ladder)",
         extEvidence="Piotroski: high-score minus low-score within value 23%/yr 1976-1996, mostly small firms; subsequent replications report weaker large-cap effects",
         reasons="UNIVERSE;BENCHMARK;CONCENTRATION;MARKET;SAMPLE_PERIOD",
         atlas="kr-alpha-atlas-registry-v1|B08_valueBusinessConfirmation"),
    dict(id="KR_K2_GATE", model="K2 CAP_OVER_EQUAL_GATE",
         definition="if the cap-weighted Top120 beat the equal-weighted Top120 over the trailing 126 sessions hold KODEX 200 100%, else hold S2",
         code="research/alpha_search_round6_v1/kr.py",
         external="factor momentum (Ehsani-Linnainmaa 2022; Gupta-Kelly 2019) applied to a size-like spread; factor timing (Asness et al. 2017, 'deceptively difficult')",
         externalKeys="none captured as a direct series; size spread proxy french:SMB / jkp:market_equity",
         relation="NOT_COMPARABLE",
         differences="a portfolio switch between a passive index and a strategy, not a characteristic; the signal is a trailing size-spread return, the closest academic object is time-series momentum in a factor",
         mechanism="B",
         invEvidence="alpha_search_round6_v1: DIRECTIONAL_ONLY, Holm p 0.85; MDD returned to ETF level",
         extEvidence="factor momentum reported positive in US factor zoo; size-factor timing evidence weak",
         reasons="SAMPLE_PERIOD;CONCENTRATION;BENCHMARK",
         atlas="alpha-search-round6-v1|K2"),
    dict(id="KR_K1_US_U1_TOP5", model="K1 / U1 TOP5_CAP_NEUTRAL",
         definition="hold the five largest names at index-proxy weight first, fill the remainder with S2 (KR) or the fixed 25% cocktail (US)",
         code="research/alpha_search_round6_v1/kr.py, us.py",
         external="benchmark-relative (tracking-error-budgeted) construction; no academic factor",
         externalKeys="none",
         relation="NOT_COMPARABLE",
         differences="a concentration hedge against a cap-weighted benchmark; changes tracking error, not the signal",
         mechanism="NONE",
         invEvidence="U1 L26 net CAGR 14.19% -> 13.67% after the #353 cap correction, below SPY 13.85% (EVIDENCE-MAP #353)",
         extEvidence="not applicable",
         reasons="BENCHMARK;CONCENTRATION",
         atlas="alpha-search-round6-v1|K1;alpha-search-round6-v1|U1"),
    dict(id="US_COCKTAIL_INDUSTRY_MOMENTUM", model="US fixed 25% cocktail, industry-momentum sleeve",
         definition="industry momentum basket inside the four-sleeve 25% cocktail",
         code="research/us_selection_value_v1/cocktail.py",
         external="industry momentum (Moskowitz-Grinblatt 1999); French 49 industry portfolios",
         externalKeys="french:49_Industry_Portfolios, 48_Industry_Portfolios",
         relation="SIMILAR",
         differences="basket size, lookback and rebalancing set by the cocktail, not by the paper",
         mechanism="B",
         invEvidence="cocktail vs SPY -1.45pp/6m [-3.4,+1.0] full sample, -4.14pp in entries >= 2023 (s2_decomposition_us_cocktail_v1)",
         extEvidence="industry momentum explains much of individual-stock momentum in Moskowitz-Grinblatt",
         reasons="SAMPLE_PERIOD;BENCHMARK;CONCENTRATION",
         atlas="s2-decomposition-us-cocktail-v1|US fixed four-sleeve cocktail"),
    dict(id="US_COCKTAIL_CASH_PROFITABILITY", model="US cocktail cash-profitability sleeve; us-cash-profitability-signal-v1",
         definition="top 5 by cash-based profitability",
         code="research/us_selection_value_v1/cocktail.py",
         external="cash-based operating profitability (Ball-Gerakos-Linnainmaa-Nikolaev 2016)",
         externalKeys="osap:CBOperProf; jkp:cop_at",
         relation="SIMILAR",
         differences="top-5 concentration vs decile sorts; exact accrual adjustment to be checked against Ball et al. before any claim",
         mechanism="MIXED_A_B",
         invEvidence="inside the cocktail only; standalone P4 frozen, not executed (us-factor-inventory B05)",
         extEvidence="Ball et al.: cash operating profitability subsumes accruals and outperforms operating profitability",
         reasons="CONCENTRATION;UNIVERSE",
         atlas="us-factor-inventory-v1|B05"),
    # ---- KR Alpha Atlas Phase B features (pipeline/kr_alpha_atlas_catalogue.py) -------------------------------------------
    dict(id="ATLAS_A07_MOMENTUM12_1", model="KR Atlas feature", definition="Close[T-21]/Close[T-252]-1",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="Prior 12-2 / UMD; JKP ret_12_1", externalKeys="french:10_Portfolios_Prior_12_2; jkp:kor ret_12_1",
         relation="EXACT_SAME", differences="same window; KR Top120 versus all listed stocks; JKP Korea uses its own breakpoints",
         mechanism="B", invEvidence="sealed kr-factor-anatomy-v1 reading (exploratory); Atlas B0-B4 baseline only", extEvidence="momentum weak or absent in several Asian markets in Asness-Moskowitz-Pedersen and Griffin-Ji-Martin (2003)",
         reasons="MARKET;UNIVERSE", atlas="kr-alpha-atlas-registry-v1|A07_momentum12_1"),
    dict(id="ATLAS_A01_A03_REVERSAL", model="KR Atlas feature", definition="1-day and 21-day returns",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="short-term reversal (Jegadeesh 1990; Lehmann 1990); French ST_Rev", externalKeys="french:F-F_ST_Reversal_Factor; jkp:ret_1_0",
         relation="SIMILAR", differences="21-session window equals the French prior-1-month; reversal profits are known to be largely consumed by trading costs", mechanism="C",
         invEvidence="not individually measured in a sealed study before Phase C", extEvidence="strong gross, weak net of costs",
         reasons="COSTS;HORIZON", atlas="kr-alpha-atlas-registry-v1|A01_return1d;kr-alpha-atlas-registry-v1|A03_return21d"),
    dict(id="ATLAS_A09_H01_INDUSTRY_MOMENTUM", model="KR Atlas feature", definition="stock minus industry-peer return (A09); industry minus KODEX 200 (H01), 126 sessions",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="industry momentum and industry-adjusted momentum (Moskowitz-Grinblatt 1999)", externalKeys="french:49_Industry_Portfolios",
         relation="SIMILAR", differences="6-month window rather than 6-12 month formation; KR industry taxonomy, not SIC", mechanism="B",
         invEvidence="kr-integrated-alpha-portfolio-v1 post-outcome: industry book D gained only after 2024, concentrated in ELECTRONICS_ELECTRICAL (v2.47)", extEvidence="industry momentum robust in US; strongest in the first months",
         reasons="SAMPLE_PERIOD;CONCENTRATION;MARKET", atlas="kr-alpha-atlas-registry-v1|A09_industryRelativeMomentum126;kr-alpha-atlas-registry-v1|H01_industryRelMom126"),
    dict(id="ATLAS_A10_RESIDUAL_MOMENTUM", model="KR Atlas feature", definition="126-session return minus beta252 x KODEX 200 return",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="residual momentum (Blitz-Huij-Martens 2011; Grundy-Martin 2001)", externalKeys="osap:ResidualMomentum (if present); jkp:resff3_12_1",
         relation="PARTIAL_OVERLAP", differences="market-model residual over 6 months; Blitz et al. use FF3 residuals over 12-1 months, scaled by residual volatility", mechanism="B",
         invEvidence="not individually measured before Phase C", extEvidence="lower crash exposure than total-return momentum",
         reasons="DEFINITION", atlas="kr-alpha-atlas-registry-v1|A10_residualMomentum126"),
    dict(id="ATLAS_A11_52W_HIGH", model="KR Atlas feature", definition="Close/max(Close,252)-1",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="52-week high (George-Hwang 2004)", externalKeys="osap:52 week high / High52; jkp:prc_highprc_252d",
         relation="EXACT_SAME", differences="none in formula; universe KR Top120", mechanism="B",
         invEvidence="not individually measured before Phase C", extEvidence="George-Hwang: dominates 12-month momentum in US",
         reasons="MARKET;UNIVERSE", atlas="kr-alpha-atlas-registry-v1|A11_distance52wHigh"),
    dict(id="ATLAS_A12_PERSISTENCE", model="KR Atlas feature", definition="share of last 12 non-overlapping 21-session windows beating KODEX 200",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="frog-in-the-pan information discreteness (Da-Gurun-Warachka 2014)", externalKeys="none captured",
         relation="PARTIAL_OVERLAP", differences="monthly win share versus daily sign share relative to total return", mechanism="B",
         invEvidence="not individually measured before Phase C", extEvidence="continuous information predicts stronger momentum",
         reasons="DEFINITION", atlas="kr-alpha-atlas-registry-v1|A12_momentumPersistence"),
    dict(id="ATLAS_B01_B02_B03_VALUE", model="KR Atlas feature", definition="(assets-liabilities)/cap; TTM NI/cap; TTM OCF/cap; visible the day after DART receipt",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="B/M, E/P, CF/P sorts (Fama-French); JKP be_me, ni_me, ocf_me", externalKeys="french:Portfolios_Formed_on_BE-ME, _E-P, _CF-P; jkp:kor be_me",
         relation="SIMILAR", differences="current market cap and receipt-date PIT (HML Devil timing) vs FF June/December lag; French CF = earnings + depreciation, not OCF", mechanism="MIXED_A_B",
         invEvidence="kr-model-overlay-portfolio-v1 DEVELOPMENT_REJECT on these fields jointly; Atlas baseline B1/B2", extEvidence="value positive in Japan/Asia in Fama-French 2012 international tests",
         reasons="SAMPLE_PERIOD;UNIVERSE;DATA_DEFECT", atlas="kr-alpha-atlas-registry-v1|B01_bookToMarket;kr-alpha-atlas-registry-v1|B02_earningsYield;kr-alpha-atlas-registry-v1|B03_ocfYield"),
    dict(id="ATLAS_B06_OWN_HISTORY_VALUE", model="KR Atlas feature", definition="ln(B/M now / median own B/M over 156 weeks)",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="none in the captured cross-sectional libraries; nearest is long-term reversal (DeBondt-Thaler)", externalKeys="french:F-F_LT_Reversal_Factor (nearest)",
         relation="NEW_INFORMATION", differences="time-series valuation of the stock against itself; cross-sectional factor libraries do not publish it", mechanism="B",
         invEvidence="Phase B readiness only", extEvidence="no direct academic portfolio captured",
         reasons="DEFINITION", atlas="kr-alpha-atlas-registry-v1|B06_ownHistoryValuation"),
    dict(id="ATLAS_C01_C05_PROFITABILITY", model="KR Atlas feature", definition="TTM NI/assets (ROA); TTM OCF/assets",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="ROA (Haugen-Baker 1996; JKP ni_at); cash-based profitability (Ball et al. 2016; JKP cop_at)", externalKeys="jkp:kor ni_at, ocf_at, cop_at, gp_at; french:RMW",
         relation="SIMILAR", differences="net-income ROA rather than operating or gross profitability; no expense adjustment of Ball et al.", mechanism="MIXED_A_B",
         invEvidence="baseline only; overlay v1 rejected", extEvidence="profitability premia positive in most developed markets (FF 2017 international five-factor)",
         reasons="DEFINITION;UNIVERSE", atlas="kr-alpha-atlas-registry-v1|C01_returnOnAssets;kr-alpha-atlas-registry-v1|C05_ocfToAssets"),
    dict(id="ATLAS_C07_ACCRUALS", model="KR Atlas feature", definition="(TTM OCF - TTM NI)/assets",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="accruals (Sloan 1996), cash-flow-statement accruals (Hribar-Collins 2002)", externalKeys="french:Portfolios_Formed_on_AC; osap:Accruals; jkp:oaccruals_at",
         relation="SIMILAR", differences="sign flipped (high = low accruals); cash-flow-statement definition, which Hribar-Collins prefer to Sloan's balance-sheet version", mechanism="B",
         invEvidence="not individually measured before Phase C", extEvidence="US accrual anomaly reported to have decayed after ~2000 (Green-Hand-Soliman 2011)",
         reasons="SAMPLE_PERIOD;MARKET", atlas="kr-alpha-atlas-registry-v1|C07_negativeAccruals"),
    dict(id="ATLAS_C09_ASSET_GROWTH", model="KR Atlas feature", definition="assets / assets at the same report stage a year earlier - 1",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="asset growth (Cooper-Gulen-Schill 2008); FF CMA / INV", externalKeys="french:Portfolios_Formed_on_INV, CMA; jkp:at_gr1",
         relation="SIMILAR", differences="quarterly-stage y/y versus annual fiscal-year growth lagged to June", mechanism="MIXED_A_B",
         invEvidence="not individually measured before Phase C", extEvidence="CMA positive US; Fama-French 2017 find investment weak in Japan/Asia-Pacific",
         reasons="MARKET;DEFINITION", atlas="kr-alpha-atlas-registry-v1|C09_assetGrowth"),
    dict(id="ATLAS_C11_SHARE_DILUTION", model="KR Atlas feature", definition="DART share count net of treasury over same stage a year earlier",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="net share issuance (Pontiff-Woodgate 2008; FF NI portfolios)", externalKeys="french:Portfolios_Formed_on_NI; jkp:chcsho_12m",
         relation="SIMILAR", differences="treasury-netted count from filings vs CRSP split-adjusted shares", mechanism="B",
         invEvidence="not individually measured before Phase C", extEvidence="net issuance among the more robust post-publication anomalies (Chen-Zimmermann replications)",
         reasons="DATA_DEFECT;MARKET", atlas="kr-alpha-atlas-registry-v1|C11_shareDilution"),
    dict(id="ATLAS_F01_F04_RISK", model="KR Atlas feature", definition="63-day total vol (F01), 252-day beta to KODEX 200 (F03), market-model residual vol (F04)",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="volatility, beta and IVOL sorts (Ang et al. 2006; Frazzini-Pedersen BAB input)", externalKeys="french:Portfolios_Formed_on_VAR, _BETA, _RESVAR; jkp:kor rvol_21d, ivol_capm_252d, beta_60m",
         relation="SIMILAR", differences="as characteristics they match; whether a portfolio built on them is levered (BAB) is a construction choice, not a feature", mechanism="C",
         invEvidence="KR lowvol IC +0.0511 secondary (v2.21)", extEvidence="IVOL puzzle and BAB across markets",
         reasons="CONSTRUCTION;BENCHMARK", atlas="kr-alpha-atlas-registry-v1|F01_totalVolatility63;kr-alpha-atlas-registry-v1|F03_beta252;kr-alpha-atlas-registry-v1|F04_idiosyncraticVol"),
    dict(id="ATLAS_E01_AMIHUD", model="KR Atlas feature", definition="ln mean over 60 sessions of |r| / KRW traded value",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="Amihud (2002) illiquidity", externalKeys="osap:Illiquidity; jkp:ami_126d",
         relation="SIMILAR", differences="60 sessions vs 12 months; traded value is a close x volume proxy, not KRX official ACC_TRDVAL (v2.54)", mechanism="A",
         invEvidence="not individually measured before Phase C", extEvidence="illiquidity premium concentrated in small caps; in a Top120 large-cap universe dispersion is narrow",
         reasons="UNIVERSE;DATA_DEFECT;COSTS", atlas="kr-alpha-atlas-registry-v1|E01_amihudIlliquidity60"),
    dict(id="ATLAS_J01_FILING_EVENT_VS_PEAD", model="KR Atlas feature / KR S2 announcement-wait", definition="1 if the latest DART filing became visible in the last 5 sessions; no earnings surprise measured",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="post-earnings-announcement drift (Bernard-Thomas 1989), SUE", externalKeys="osap:SUE / AnnouncementReturn; jkp:niq_su",
         relation="DEFINITION_MISMATCH", differences="PEAD sorts on the SIZE and SIGN of the surprise; an event indicator without a surprise measure cannot test PEAD", mechanism="B",
         invEvidence="#355 KR S2 announcement-wait v2 +0.02pp, not supported; US v2 quarantined (EVIDENCE-MAP)", extEvidence="PEAD long-lived but reported to have weakened in US large caps (Martineau 2022)",
         reasons="DEFINITION", atlas="kr-alpha-atlas-registry-v1|J01_periodicFilingEvent"),
    dict(id="ATLAS_H10_MEGA_CAP_CONCENTRATION", model="KR Atlas context feature", definition="Samsung Electronics + SK Hynix share of PIT Top120 cap",
         code="pipeline/kr_alpha_atlas_catalogue.py", external="none (benchmark concentration context)", externalKeys="none",
         relation="NEW_INFORMATION", differences="market-structure state, not a firm characteristic", mechanism="NONE",
         invEvidence="median 28.5%, max 57.2% (2026-07) proxy (v2.46)", extEvidence="extreme-winner concentration (Bessembinder 2018) is the general analogue",
         reasons="CONCENTRATION;BENCHMARK", atlas="kr-alpha-atlas-registry-v1|H10_marketConcentrationTop2"),
    # ---- ML inputs ------------------------------------------------------------------------------------------------------
    dict(id="ML_REGIONAL_31_FEATURES", model="regional-alpha-model-v1 (31 features, Ridge/HGBR, H126 rank target)",
         definition="21 price + 5 fundamental level + 4 fundamental acceleration + 1 region-specific, identical in both regions",
         code="pipeline/regional_alpha_features.py feature_manifest()",
         external="machine-learning cross-section (Gu-Kelly-Xiu 2020) on 94 characteristics; JKP 153-factor set", externalKeys="jkp:all_themes",
         relation="NOT_COMPARABLE", differences="a model over three information families (price, fundamental level, fundamental change); Gu-Kelly-Xiu gains come largely from price-trend and liquidity characteristics in a broad universe including small caps",
         mechanism="MIXED", invEvidence="NO_MODEL_EVIDENCE in both regions, executed twice (v2.24)", extEvidence="Gu-Kelly-Xiu: neural nets double the Sharpe of linear models, concentrated in small and illiquid stocks",
         reasons="UNIVERSE;HORIZON;CONCENTRATION;DEFINITION", atlas="regional-alpha-model-v1|RIDGE;regional-alpha-model-v1|HGBR"),
    dict(id="ML_FUNDAMENTAL_ACCELERATION", model="fundamental-acceleration-discovery-v1", definition="sector-neutral z of current-minus-previous filing roe, operating margin, profit margin, earnings growth",
         code="pipeline/fundamental_acceleration.py", external="earnings/profitability momentum, change in ROE (e.g. JKP niq_roe changes; Novy-Marx 2015 fundamental momentum)", externalKeys="jkp:niq_be_chg1, ni_inc8q",
         relation="PARTIAL_OVERLAP", differences="consecutive-filing deltas of ratios, not standardized unexpected earnings", mechanism="B",
         invEvidence="Case D NO_DISCOVERY_EVIDENCE; KR coverage 13.76% (v2.22)", extEvidence="Novy-Marx (2015): fundamental momentum subsumes price momentum in US",
         reasons="DATA_DEFECT;DEFINITION;UNIVERSE", atlas="fundamental-acceleration-discovery-v1|fundamental-acceleration-discovery-v1"),
]


def load_atlas_ids(repo: pathlib.Path) -> set[tuple[str, str]] | None:
    try:
        out = subprocess.run(["git", "-C", str(repo), "show", f"{ATLAS_COMMIT}:{ATLAS_REGISTRY}"],
                             check=True, capture_output=True, text=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    ids = set()
    for line in out.splitlines():
        r = json.loads(line)
        ids.add((r["study"], r["original_id"]))
    return ids


def main(argv: list[str]) -> int:
    repo = pathlib.Path(argv[argv.index("--repo") + 1]) if "--repo" in argv else HERE.parents[1]
    ids = load_atlas_ids(repo)
    seen = set()
    out = []
    for r in ROWS:
        assert r["relation"] in RELATIONS, r["id"]
        assert r["id"] not in seen, r["id"]
        seen.add(r["id"])
        assert all(x in REASONS for x in r["reasons"].split(";")), r["id"]
        refs = [tuple(x.split("|", 1)) for x in r["atlas"].split(";") if x]
        found = "ATLAS_UNAVAILABLE" if ids is None else ";".join("FOUND" if ref in ids else "NOT_IN_REGISTRY" for ref in refs)
        out.append({**r, "atlasRegistryCheck": found})
    cols = ["id", "model", "definition", "code", "external", "externalKeys", "relation", "differences", "mechanism",
            "invEvidence", "extEvidence", "reasons", "atlas", "atlasRegistryCheck"]
    (HERE / "mapping").mkdir(exist_ok=True)
    with (HERE / "mapping" / "investment-external-map.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    summary = {
        "rows": len(out),
        "byRelation": dict(collections.Counter(r["relation"] for r in out)),
        "reasonCandidateCounts": dict(collections.Counter(x for r in out for x in r["reasons"].split(";"))),
        "atlasCommit": ATLAS_COMMIT,
        "atlasRefsNotFound": [r["id"] for r in out if "NOT_IN_REGISTRY" in r["atlasRegistryCheck"]],
        "note": "Mapped by definition and mechanism, not by name. Evidence columns quote published numbers; nothing was computed. "
                "Reasons are candidate explanations a definition makes live, never measured attributions.",
    }
    (HERE / "mapping" / "investment-external-map-summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
