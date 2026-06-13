# Architecture & Data Flow

## System Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         QUOTEX PREDICTOR ECOSYSTEM                          │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐     │
│  │   PREDICTOR      │    │   BACKTEST       │    │   QUOTEX-TRADER  │     │
│  │   (Signal Gen)   │    │   (Validation)   │    │   (Live Exec)    │     │
│  │                  │    │                  │    │                  │     │
│  │ • 24/7 daemon    │    │ • Deep diagnostic│    │ • Auto-execution │     │
│  │ • M1 sync        │    │ • Historical     │    │ • Risk mgmt      │     │
│  │ • MTF analysis   │    │ • Enrichment     │    │ • StreakTracker  │     │
│  │ • Dashboard      │    │ • CSV/JSONL out  │    │ • Real money     │     │
│  └────────┬─────────┘    └────────┬─────────┘    └────────┬─────────┘     │
│           │                       │                       │                │
│           │   prediction_         │                       │                │
│           │   history.jsonl ◄─────┘                       │                │
│           │                       │                       │                │
│           ▼                       ▼                       ▼                │
│  ┌─────────────────────────────────────────────────────────────────────┐  │
│  │                      SHARED ANALYSIS ENGINE (quotex.py)             │  │
│  │  • get_price_history() • analyze_multi_timeframe_trend()           │  │
│  │  • calculate_confidence() • find_key_levels()                      │  │
│  │  • calculate_optimal_expiry() • StreakTracker                      │  │
│  └─────────────────────────────────────────────────────────────────────┘  │
│                                    │                                      │
│                                    ▼                                      │
│  ┌─────────────────────────────────────────────────────────────────────┐  │
│  │                      QUOTEX API (pyquotex)                          │  │
│  │  • WebSocket (realtime price, auth)                                 │  │
│  │  • get_historical_candles() — parallel, native TF                  │  │
│  │  • get_candles() — fallback for non-M1                             │  │
│  └─────────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Predictor Daemon (24/7)

### Process Structure
```
run_predictor_daemon.sh (wrapper)
    │
    ├─▶ python3 -m http.server 8080  (dashboard static files)
    │
    └─▶ python3 predictor.py --asset EURUSD_otc
            │
            ├─▶ Quotex client connect (WebSocket)
            │
            ├─▶ Loop: wait_for_next_m1_open() → sleep until 15s before open
            │
            ├─▶ run_analysis_for_asset() — 15s pre-compute
            │       ├─▶ get_realtime_price() or get_price_history()
            │       ├─▶ analyze_multi_timeframe_trend() — parallel M1/M5/M15/H1
            │       ├─▶ analyze_trend() (M1)
            │       ├─▶ find_key_levels()
            │       ├─▶ calculate_volatility()
            │       ├─▶ calculate_confidence() for CALL & PUT
            │       ├─▶ get_trading_session_multiplier()
            │       ├─▶ check_no_trade_zone()
            │       ├─▶ calculate_optimal_expiry() (dynamic)
            │       └─▶ format_prediction_for_dashboard()
            │
            ├─▶ atomic_write_json(prediction.json)
            ├─▶ append_history(prediction_history.jsonl)
            ├─▶ Health check every 30s (process alive + prediction.json < 120s)
            │
            └─▶ On failure: exponential backoff restart (5s → 60s max)
```

### Synchronization Logic
- **Pre-compute offset**: 15 seconds before M1 candle open
- **Analysis runs at**: `candle_open_ts - 15s` (uses data up to that moment)
- **Prediction targets**: Next M1 candle (opens at `candle_open_ts`)
- **Dashboard update**: Every 2s via `prediction.json` polling

### Health Checks
| Check | Interval | Failure Action |
|-------|----------|----------------|
| Process alive | 30s | Restart |
| `prediction.json` age < 120s | 30s | Restart |
| WebSocket connected | Continuous | Auto-reconnect (pyquotex) |

### Daemon Startup Grace Period
The health check grace period (`HEALTH_CHECK_GRACE=180s`) ensures the predictor has time to:
1. Connect to Quotex WebSocket
2. Sync to next M1 candle boundary (up to 60s)
3. Run first analysis (15s pre-compute)
4. Write first `prediction.json`

Without grace period, health check fires at 30s when predictor is still waiting for M1 sync, causing false restart loop.

```bash
# In run_predictor_daemon.sh
HEALTH_CHECK_GRACE=180  # seconds
# After start_predictor():
sleep "$HEALTH_CHECK_GRACE"
last_health_check=$(date +%s)
```

## Backtest Engine

### Data Flow
```
prediction_history.jsonl (input)
        │
        ▼
load_prediction_history() ──▶ filter by asset/date/limit
        │
        ▼
fetch_m1_candles_for_range() ──▶ 1x API call for full range
        │
        ▼
fetch_tf_candles_for_range() ──▶ M5/M15/H1 1x each (cached)
        │
        ▼
For each signal:
        ├─▶ enrich_signal() — local filtering by candle_open_ts
        │       ├─▶ MTF breakdown (cached candles)
        │       ├─▶ Key levels (M1 candles)
        │       ├─▶ Expiry target (structural levels + ATR)
        │       ├─▶ Market context (regime, session, spread, payout)
        │       └─▶ Streak simulation (adaptive threshold)
        │
        ├─▶ determine_outcome() — find M1 candle at expiry_ts
        │
        └─▶ apply_user_filters() — confidence, MTF, NTZ, spread, regime, adaptive
        │
        ▼
Outputs: enriched.jsonl, summary.csv, failures.jsonl, by_regime.csv, by_expiry_target.csv
```

### Cache Optimization (Critical)
| Before | After |
|--------|-------|
| Per-signal: 3 API calls (M5/M15/H1) | 1x per timeframe total |
| 33 signals = 99 API calls | 33 signals = 4 API calls (M1+M5+M15+H1) |
| ~5 minutes | ~15-20 seconds |

## File System Layout

```\n/home/falazion/.hermes/profiles/trader/skills/trading/quotex-predictor/\n├── SKILL.md                           # Main documentation\n├── scripts/\n│   ├── predictor.py                   # Core analysis loop\n│   ├── backtest_predictor.py          # Deep diagnostic backtest\n│   ├── run_predictor.sh               # Foreground launcher\n│   ├── run_predictor_daemon.sh        # 24/7 daemon wrapper\n│   ├── run_backtest.sh                # Backtest launcher\n│   ├── monitor_daemon.sh              # Cron watchdog (5min)\n│   ├── dashboard.html/.css/.js        # Web UI\n│   ├── prediction.json                # Latest prediction (atomic)\n│   ├── prediction_history.jsonl       # All signals (append-only)\n│   ├── trading_logs.json              # quotex-trader logs (shared)\n│   ├── backtest_enriched.jsonl        # Backtest output\n│   ├── backtest_summary.csv           # Backtest output\n│   ├── backtest_failures.jsonl        # Backtest output\n│   ├── backtest_by_regime.csv         # Backtest output\n│   ├── backtest_by_expiry_target.csv  # Backtest output\n│   ├── predictor_daemon.log           # Daemon logs (rotated daily)\n│   ├── predictor_daemon.pid           # PID tracking\n│   └── session.json                   # Quotex auth (auto-cleared)\n└── references/\n    ├── backtest_methodology.md        # This file\n    ├── oracle_deployment.md           # VPS deployment guide\n    ├── fallback_asset_system.md       # Fallback asset system design\n    └── architecture.md                # This file\n```\n\n## Key Design Decisions

### Python Module Resolution (Critical)

The `quotex` analysis engine lives in the sibling skill `quotex-trader`:

```bash
# In launchers (run_predictor.sh, run_predictor_daemon.sh):
export PYTHONPATH="/home/falazion/.hermes/profiles/trader/skills/quotex-trader/scripts:$SCRIPT_DIR"
python3 predictor.py --asset EURUSD_otc ...
```

**Why**: `predictor.py` imports `from quotex import ...` but `quotex.py` lives in `quotex-trader/scripts/`, not in the predictor skill directory. The daemon launcher must `export` (not inline) PYTHONPATH so it persists across restarts.

### 1. Separation of Concerns
- **Predictor**: Signal generation only (no execution)
- **Backtest**: Validation only (no live API trading)
- **Quotex-Trader**: Live execution (separate skill)
- **Shared**: `quotex.py` analysis engine ensures consistency

### 2. Atomic Writes
- `prediction.json` written via `.tmp` → `rename()` for dashboard safety
- No partial reads possible

### 3. Append-Only History
- `prediction_history.jsonl` never modified, only appended
- Enables reproducible backtests, audit trail

### 4. Local-First Backtest
- M1 candles fetched once, filtered locally per signal
- MTF timeframes cached, filtered locally
- Only 4 API calls regardless of signal count

### 5. Systemd Integration
- `Restart=always` for 24/7 uptime
- `MemoryMax=2G`, `CPUQuota=200%` for ARM safety
- Journal logging (no log file management needed)

### 6. Secure Dashboard Access
- SSH tunnel by default (no public port exposure)
- Cloudflare Tunnel option for HTTPS
- Direct access only if explicitly configured

## Data Structures

### prediction.json (Dashboard Input)
```json
{
  "asset": "EURUSD_otc",
  "direction": "CALL",
  "confidence_score": 7.5,
  "confidence_label": "ENTER",
  "mtf_score": 2.1,
  "mtf_alignment": "partial",
  "htf_bias": "UP",
  "ltf_aligned": true,
  "adx": 28.5,
  "momentum_pct": 0.0012,
  "volatility_pct": 0.08,
  "near_key_level": true,
  "nearest_support": 1.0850,
  "nearest_resistance": 1.0860,
  "session_multiplier": 1.0,
  "dynamic_expiry_sec": 87,
  "no_trade_zone": false,
  "seconds_into_candle": 0,
  "seconds_remaining": 60,
  "current_price": 1.08542,
  "candle_open_ts": 1702345200,
  "candle_open_utc": "14:20:00 UTC",
  "analysis_utc": "14:19:45.123 UTC"
}
```

### prediction_history.jsonl (Append-Only)
Same structure as `prediction.json` + `"raw"` field with full analysis internals.

### backtest_enriched.jsonl (Deep Output)
Adds: `mtf_breakdown`, `expiry_target`, `all_key_levels`, `market_context`, `backtest_result`.

## Error Handling & Resilience

| Layer | Mechanism |
|-------|-----------|
| **API** | 3 retries with exponential backoff (pyquotex) |
| **WebSocket** | Auto-reconnect, session.json cleared on restart |
| **Daemon** | systemd `Restart=always`, wrapper health check 30s |
| **Backtest** | Per-signal try/catch, continues on individual failure |
| **File I/O** | Atomic writes, append-only history |

## Scaling Considerations

| Scenario | Approach |
|----------|----------|
| Multiple assets | Run separate daemon per asset (ports 8080, 8081, 8082...) |
| High frequency | Predictor already M1-sync (1/min), backtest is batch |
| More history | `prediction_history.jsonl` rotates via backup script |
| Live trading | Use `quotex-trader` skill (separate, shares engine) |

## Version Compatibility
- **Python**: 3.10+ (asyncio, dataclasses, zoneinfo)
- **pyquotex**: GitHub commit 5e85fcb6 (native `get_historical_candles`)
- **Quotex API**: WebSocket v3, instruments list for asset discovery