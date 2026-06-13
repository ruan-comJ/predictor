# Daily Backtest Cron Job + Telegram Reports

## Overview

Sistema automatizado que roda todo dia às 21h, executa backtest deep nos sinais do dia, e envia relatório executivo via Telegram (Hermes).

---

## Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌──────────────┐
│  Systemd Timer  │────▶│  daily_backtest  │────▶│   Hermes     │
│  (21:00 daily)  │     │  .sh + Python    │     │  /Telegram   │
└─────────────────┘     └────────┬─────────┘     └──────────────┘
                                 │
                                 ▼
                    ┌──────────────────────────┐
                    │  backtest_predictor.py   │
                    │     --deep --no-output   │
                    └────────────┬─────────────┘
                                 │
                    ┌────────────┼────────────┐
                    ▼            ▼            ▼
            backtest_        backtest_      backtest_
            summary.csv      _by_regime.    _by_expiry_
            (all signals)    csv (regime)  target.csv
```

---

## Setup

### 1. Hermes Telegram Config

```yaml
# ~/.hermes/config.yaml
telegram:
  bot_token: "YOUR_BOT_TOKEN"      # @BotFather
  default_chat_id: "YOUR_CHAT_ID"  # @userinfobot
  enabled: true
```

Test:
```bash
hermes send_message --platform telegram --message "Teste deploy backtest"
```

### 2. Cron Job (Hermes)

```bash
# Cria job daily 21h
hermes cronjob create \
  --name daily-backtest-21h \
  --schedule "0 21 * * *" \
  --script daily_backtest.sh \
  --profile <seu-profile>
```

Or via systemd (alternativa):
```bash
# Systemd timer (already in systemd/quotex-backtest.timer)
sudo systemctl enable --now quotex-backtest.timer
```

### 3. Script: daily_backtest.sh

```bash
#!/bin/bash
# Roda backtest deep + envia Telegram

ASSET="${1:-EURUSD_otc}"
DATE=$(date +%Y-%m-%d)
REPORT_FILE="/tmp/backtest_report_${DATE}.txt"

cd /home/trader/quotex-predictor/skill/scripts
source venv/bin/activate

# Roda backtest deep
python3 backtest_predictor.py --asset "$ASSET" --deep --no-output 2>&1 | tee "$REPORT_FILE"

# Extrai métricas + envia Telegram
# ... (script completo em scripts/daily_backtest.sh)

# Envia via Hermes
hermes send_message --platform telegram --message "$(cat "$REPORT_FILE")"
```

---

## Report Format (Telegram)

```
=== BACKTEST DIÁRIO - 2026-06-14 ===
Asset: EURUSD_otc
Timestamp: 2026-06-14 21:00:12

Total sinais: 1,440
Sinais filtrados: 87 | Wins: 52 | WR: 59.8%

Profit Factor: 1.56

--- TOP REGIMES ---
trend_bullish | london_ny_overlap | 14h | 23 trades | 78.3% WR
trend_bearish | london | 13h | 19 trades | 63.2% WR
range | asian_offhours | 3h | 45 trades | 40.0% WR

--- EXPIRY TARGETS ---
resistance | 45 trades | 68.9% WR
support | 38 trades | 63.2% WR
vwap | 12 trades | 48.0% WR

--- FALHAS RECENTES ---
EURUSD_otc PUT conf=6.2 regime=range target=ema200 pips=-12.4
EURUSD_otc CALL conf=5.8 regime=high_vol target=vwap pips=-8.7
```

---

## Metrics Explanation

| Métrica | Fórmula | Interpretação |
|---------|---------|---------------|
| **Total sinais** | Count linhas | 1440 = 24h × 60min |
| **Sinais filtrados** | would_enter=True | Seus trades reais |
| **Win Rate filtrado** | Wins/Filtrados × 100 | **KPI principal** |
| **Profit Factor** | Σwins_pips / Σlosses_pips | > 1.3 = lucrativo |
| **Max Drawdown** | Max losses consecutivas | < 4 = controlado |

---

## Hermes Cron Job Setup

```bash
# Via Hermes CLI
hermes cronjob create \
  --name daily-backtest-21h \
  --schedule "0 21 * * *" \
  --script daily_backtest.sh \
  --profile trader

# Lista jobs
hermes cronjob list

# Teste manual
hermes cronjob run --name daily-backtest-21h
```

### Cron Expression Reference

| Expression | Meaning |
|------------|---------|
| `0 21 * * *` | Daily 21:00 |
| `0 21 * * 1-5` | Weekdays 21:00 |
| `0 */6 * * *` | Every 6 hours |
| `0 9 * * 1` | Monday 09:00 |

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Telegram not sending | Check `hermes config`, `bot_token`, `chat_id` |
| Backtest fails | Check `prediction_history.jsonl` exists |
| No CSVs generated | Check `backtest_predictor.py` logs |
| Hermes cron not running | `hermes cronjob list`, check profile |

---

## Security

- **Never commit** `.env` with credentials
- Use `chmod 600` on `.env`
- Telegram bot token = full access to bot
- Chat ID = only your chat receives messages

---

## Testing

```bash
# Test backtest manual
cd ~/quotex-predictor/skill/scripts
source venv/bin/activate
./daily_backtest.sh EURUSD_otc

# Test telegram
hermes send_message --platform telegram --message "Teste $(date)"

# Test cron job
hermes cronjob run --name daily-backtest-21h
```