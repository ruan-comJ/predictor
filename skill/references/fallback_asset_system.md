# Fallback Asset System

## Overview

The fallback asset system ensures continuous operation when the primary trading asset becomes temporarily unavailable (maintenance, zero payout, broker closure, etc.).

## Architecture

### Health Check (`is_asset_tradable`)

Runs every `FALLBACK_CHECK_INTERVAL` candles (default: 10):

1. **Instruments List Check**
   - Asset exists in `client.api.instruments`
   - `open_status == true` (not closed by broker)
   - `payout > 0` (not zeroed by broker)

2. **Candle Availability Check**
   - Fetches 1 M1 candle (2 min window, 10s timeout)
   - Validates API responsiveness

Returns: `(is_tradable: bool, reason: str)`

### Fallback Logic (`try_switch_asset`)

Priority order:
1. **Return to primary** - If currently on fallback, check primary first
2. **Iterate fallbacks** - Test each configured fallback in order
3. **Wait & retry** - If none available, sleep 60s and re-check

### State Tracking

- `primary_asset` - Original asset from `--asset`
- `current_asset` - Currently active asset
- `using_fallback` - Boolean flag
- `candle_count` - For periodic health checks

## Configuration

### CLI Arguments

```bash
# Foreground
./run_predictor.sh --asset EURUSD_otc --fallback GBPUSD_otc,EURCAD_otc,BRLUSD_otc

# Daemon
./run_predictor_daemon.sh EURUSD_otc --fallback GBPUSD_otc,EURCAD_otc,BRLUSD_otc
```

### Environment Variables

- `FALLBACK_CHECK_INTERVAL` (default: 10) - Candles between health checks

### Code Constants

```python
FALLBACK_CHECK_INTERVAL = 10  # in predictor.py
```

## Dashboard Indication

When using fallback asset, dashboard log shows:
```
[Predictor] 14:20:00 UTC | GBPUSD_otc @ 1.2650 | PUT | Conf: 7.1 | MTF: full HTF: UP 🔄 FALLBACK
```

## Common Scenarios

| Scenario | Behavior |
|----------|----------|
| Weekend maintenance (OTC) | Switches to fallback, returns when primary reopens |
| Zero payout (broker risk-off) | Detects `payout <= 0`, switches immediately |
| Asset delisted | Permanent switch to fallback |
| Temporary API glitch | Retries every 10 candles, no false switches |

## Logging Examples

```
[Predictor] ⚠️ Asset EURUSD_otc indisponível: zero_payout (0%)
[Predictor] Testando fallback: GBPUSD_otc...
[Predictor] 🔄 Switch: EURUSD_otc → GBPUSD_otc (reason: ok)

... 10 candles later ...

[Predictor] Verificando se asset principal EURUSD_otc voltou...
[Predictor] ✅ Asset principal EURUSD_otc disponível novamente → voltando
```

## Integration with Backtest

The backtest engine does NOT simulate fallback switching (runs on historical data for single asset). For multi-asset backtest, run separately per asset and combine CSVs.

## Troubleshooting

| Issue | Cause | Fix |
|-------|-------|-----|
| Constant switching | Fallback also unstable | Add more fallbacks, increase check interval |
| Never returns to primary | Primary check fails | Verify `is_asset_tradable` logic for primary |
| Dashboard shows stale asset | `current_asset` not updated | Check `using_fallback` flag logic |