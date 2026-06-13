# Backtest Methodology — Deep Diagnostic Engine

## Overview
The backtest engine validates predictor signals against actual historical market data, providing deep diagnostic enrichment for each signal.

## Pipeline

### 1. Signal Loading
- Reads `prediction_history.jsonl` (one JSON per line)
- Filters by asset and optional date (`--replay-date YYYY-MM-DD`)
- Optional limit (`--limit N` for last N signals)

### 2. Historical Data Fetching (Optimized)
- **M1 candles**: Fetched once covering full range `[min_ts, max_ts]` via `get_historical_candles(period=60)`
- **M5/M15/H1 candles**: Fetched once each (cached) — **no per-signal API calls**
  - M5: 24h history (86400s, period=300)
  - M15: 48h history (172800s, period=900)
  - H1: 7d history (604800s, period=3600)
- Per-signal filtering done locally: `candle.time <= signal.candle_open_ts`

### 3. Per-Signal Enrichment (`--deep` mode)

| Enrichment | Source | Description |
|------------|--------|-------------|
| **MTF Breakdown** | Cached M1/M5/M15/H1 | Re-calculates trend, strength, ADX, momentum per TF at signal timestamp |
| **Expiry Target** | M1 candles + key levels | Identifies structural level (S/R/EMA200/VWAP/Round), distance, estimated candles via ATR |
| **All Key Levels** | M1 candles | Supports, resistances, recent high/low, EMA200, VWAP, round numbers |
| **Market Context** | Computed | Regime (trend_bullish/bearish/range/high_vol), session (london_ny_overlap/london/ny/asian_offhours), spread estimate (M1 high-low/close at analysis_time), payout %, adaptive threshold from streak simulation |
| **Streak Simulation** | Past filtered trades | Simulates `StreakTracker` state for adaptive threshold (6/7/8) and position sizing |

### 4. Outcome Determination
- `expiry_ts = candle_open_ts + dynamic_expiry_sec`
- Finds M1 candle covering `expiry_ts`
- Compares `close_at_expiry` vs `entry_price` (signal's `current_price`)
- CALL: WIN if close > entry | PUT: WIN if close < entry

### 5. User Filters (applied to determine `would_enter`)
| Filter | Condition |
|--------|-----------|
| Confidence | `confidence_score >= min_confidence` (default 5.0) |
| MTF Alignment | `mtf_alignment in ['full', 'partial']` |
| No-Trade-Zone | `no_trade_zone == false` |
| Payout | `payout_pct >= 75%` |
| Spread | `spread_estimate_pips <= 3` |
| Regime | `regime != 'high_vol'` |
| Adaptive Threshold | `confidence_score >= adaptive_threshold` |

### 6. Outputs

| File | Purpose |
|------|---------|
| `backtest_enriched.jsonl` | Complete enriched signals (all original + enrichments + backtest_result) |
| `backtest_summary.csv` | Flattened for Excel: asset, direction, confidence, MTF, regime, session, outcome, pips, would_enter, filter_reasons, expiry_target_type, etc. |
| `backtest_failures.jsonl` | Only LOSS trades that passed filters (for failure analysis) |
| `backtest_by_regime.csv` | Win rate by regime/session/hour |
| `backtest_by_expiry_target.csv` | Win rate by expiry target type (S/R/EMA/VWAP/Round) |

## Performance
- **Before optimization**: ~5 min for 33 signals (99 API calls)
- **After optimization**: ~15-20s for 33 signals (4 API calls total: M1+M5+M15+H1 once each)

## Usage
```bash
# Deep backtest (full enrichment)
./run_backtest.sh --asset EURUSD_otc --deep

# Quick backtest (WIN/LOSS + basic filters only)
./run_backtest.sh --asset EURUSD_otc --quick

# Replay specific date
./run_backtest.sh --asset EURUSD_otc --replay-date 2025-01-15 --deep

# Limit to last N signals
./run_backtest.sh --asset EURUSD_otc --deep --limit 10

# Custom confidence threshold
./run_backtest.sh --asset EURUSD_otc --deep --min-confidence 6.0
```