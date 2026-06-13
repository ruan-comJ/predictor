# Architecture - Quotex Predictor System

## System Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         QUOTEX PREDICTOR SYSTEM                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌──────────────┐    ┌─────────────────────┐    ┌──────────────────────┐   │
│  │  Quotex API  │───▶│   Predictor Core    │───▶│  prediction_        │   │
│  │  (WebSocket) │    │   (predictor.py)    │    │  history.jsonl      │   │
│  └──────────────┘    └─────────────────────┘    └──────────┬──────────┘   │
│                                                             │              │
│                              21:00 Cron                      ▼              │
│                    ┌─────────────────────────────┐  ┌─────────────────┐   │
│                    │    Backtest Engine          │  │  Prediction     │   │
│                    │    (backtest_predictor.py)  │  │  History        │   │
│                    └─────────────────────────────┘  └─────────────────┘   │
│                                                             │              │
│                                                             ▼              │
│                    ┌─────────────────────────────┐  ┌─────────────────┐   │
│                    │   Daily Report Generator    │  │  Telegram Bot   │   │
│                    │    (daily_backtest.sh)      │  │  (Hermes)       │   │
│                    └─────────────────────────────┘  └─────────────────┘   │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Core Components

### 1. Predictor Core (`predictor.py`)
- **M1 Candle Sync**: Analisa 15s antes da abertura da vela M1
- **Multi-Timeframe Analysis**: M1, M5, M15, H1 paralelos via `get_historical_candles`
- **Technical Indicators**: ADX, Momentum, Volatilidade, EMA200, VWAP, ATR
- **Key Levels**: S/R, EMA200, VWAP, Round numbers
- **Dynamic Expiry**: Alinha expiração ao próximo nível estrutural
- **No-Trade Zone**: Skip últimos 15s da vela M1
- **Confidence Scoring**: 1-10 com threshold adaptativo (6/7/8)

### 2. Fallback Asset System
- **Health Check**: Verifica `open_status`, `payout > 0`, candles M1 disponíveis
- **Auto-Switch**: Troca para fallback na ordem configurada
- **Auto-Return**: Volta ao principal quando disponível
- **Dashboard Tag**: Mostra `🔄 FALLBACK` quando usando fallback

### 3. Daemon 24/7 (`run_predictor_daemon.sh`)
- **Grace Period**: 180s aguardando primeira vela M1
- **Health Check**: A cada 30s (processo + prediction.json fresco < 120s)
- **Auto-Restart**: Backoff exponencial (5s → 60s max)
- **Session Cleanup**: Limpa `session.json` a cada restart
- **Log Rotation**: Diário, mantém 7 dias

### 4. Backtest Engine (`backtest_predictor.py`)
- **Deep Mode**: Re-calcula MTF, key levels, expiry target no timestamp do sinal
- **Quick Mode**: Só WIN/LOSS + filtros básicos
- **Cache MTF**: Busca M5/M15/H1 1x por range, filtra localmente
- **Enrichment**: Regime, expiry target, spread, adaptive threshold, streak

### 5. Daily Backtest + Telegram (`daily_backtest.sh`)
- Executa `--deep` no `prediction_history.jsonl`
- Gera CSVs + relatório executivo
- Envia via Hermes/Telegram

---

## Data Flow

### Predictor Loop (cada minuto)
```
1. wait_for_next_m1_open() → sleep até 15s antes do open
2. run_analysis_for_asset()
   ├─ get_realtime_price() / get_price_history()
   ├─ analyze_multi_timeframe_trend() [M1,M5,M15,H1 paralelos]
   ├─ analyze_trend() [M1]
   ├─ find_key_levels()
   ├─ calculate_volatility()
   ├─ calculate_confidence() [CALL + PUT]
   ├─ get_trading_session_multiplier()
   ├─ calculate_optimal_expiry() [dynamic]
   └─ check_no_trade_zone()
3. format_prediction_for_dashboard()
4. atomic_write_json(prediction.json)
5. append_history(prediction_history.jsonl)
6. Log no terminal
```

### Backtest Flow (21h)
```
1. load_prediction_history() → filtra asset/data
2. fetch_m1_candles_for_range() → 1 call API para todo range
3. fetch_tf_candles_for_range() [M5,M15,H1] → 3 calls API (cache)
4. Para cada sinal:
   ├─ enrich_signal() [re-calcula MTF, key levels, expiry target, regime]
   ├─ determine_outcome() [busca close real no expiry_ts]
   ├─ apply_user_filters() [conf≥5, MTF, NTZ, spread, regime, adaptive]
   └─ simulate_streak_tracker() [adaptive threshold]
5. calculate_stats() [WR, PF, DD, etc.]
5. write_*() → CSVs + JSONL
6. Gera relatório → Telegram
```

---

## Configuration

### Environment Variables
```bash
QUOTEX_EMAIL=seu@email.com
QUOTEX_PASSWORD=sua_senha
PRIMARY_ASSET=EURUSD_otc
FALLBACK_ASSETS=GBPUSD_otc,EURCAD_otc,BRLUSD_otc
FALLBACK_CHECK_INTERVAL=10
HEALTH_CHECK_GRACE=180
HEALTH_CHECK_INTERVAL=30
```

### Key Constants (`quotex.py` CONFIG)
```python
ADX_STRONG_TREND = 25
ADX_WEAK_TREND = 20
NO_TRADE_ZONE_SECONDS = 15
MIN_EXPIRY_SECONDS = 30
MAX_EXPIRY_SECONDS = 300
SESSION_MULTIPLIER_OVERLAP = 1.0
SESSION_MULTIPLIER_MAJOR = 0.8
SESSION_MULTIPLIER_OFF_HOURS = 0.4
```

---

## Deployment

### Systemd Services
- `quotex-predictor.service` - Daemon 24/7
- `quotex-backtest.service` - Backtest manual
- `quotex-backtest.timer` - Daily 21:00

### Cron Jobs (Hermes)
```bash
# Daily 21:00 backtest + Telegram
hermes cronjob create --name daily-backtest-21h --schedule "0 21 * * *" --script daily_backtest.sh
```

---

## Monitoring

```bash
# Logs predictor
journalctl -u quotex-predictor.service -f

# Logs backtest
journalctl -u quotex-backtest.service -f

# Timer status
systemctl list-timers

# Prediction history size
wc -l /home/trader/quotex-predictor/skill/scripts/prediction_history.jsonl
```