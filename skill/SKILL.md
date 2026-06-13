---
name: quotex-predictor
description: Real-time technical analysis predictor for Quotex binary options, synchronized with M1 candle opens.
category: trading
---

# Quotex Predictor Skill

Real-time technical analysis predictor for Quotex binary options, synchronized with M1 candle opens.

## Overview

This skill provides a standalone analysis pipeline that:
- Runs analysis 15 seconds before each M1 candle open to reduce latency
- Uses the same multi-timeframe engine as quotex-trader (MTF, ADX, key levels, volatility, dynamic expiry, no-trade zone)
- Outputs a JSON prediction file and serves a web dashboard for real-time visualization
- Does NOT execute trades – pure signal generation for manual review

## Components

- `predictor.py` – Core analysis loop (asyncio, pyquotex)
- `dashboard.html` + `dashboard.css` + `dashboard.js` – Web interface
- `run_predictor.sh` – Launcher that starts HTTP server and predictor
- `run_predictor_daemon.sh` – 24/7 daemon wrapper with auto-restart, health checks, log rotation
- `monitor_daemon.sh` – Cron watchdog (runs every 5 min) to ensure daemon stays up
- `backtest_predictor.py` – Deep diagnostic backtest engine
- `run_backtest.sh` – Launcher for backtest execution
- `prediction.json` – Latest prediction (atomic write)
- `prediction_history.jsonl` – Persistent log of all predictions

## Usage

### 1. Make launchers executable (once)
```bash
chmod +x scripts/run_predictor.sh scripts/run_predictor_daemon.sh scripts/run_backtest.sh scripts/monitor_daemon.sh
```

### 2. Start the predictor (foreground, for testing)
```bash
./scripts/run_predictor.sh --asset EURUSD_otc
```
Replace `EURUSD_otc` with any Quotex asset (e.g., BRLUSD_otc, GBPUSD_otc, NZDJPY_otc, EURCAD_otc).

#### With fallback assets (auto-switch on unavailability)
```bash
./scripts/run_predictor.sh --asset EURUSD_otc --fallback GBPUSD_otc,EURCAD_otc,BRLUSD_otc
```
- Health check every 10 candles (configurable via `FALLBACK_CHECK_INTERVAL`)
- Auto-switches to first available fallback when primary asset becomes unavailable
- Auto-returns to primary asset when it becomes available again
- Dashboard shows `🔄 FALLBACK` tag when using fallback asset

### 3. Start 24/7 daemon (background, auto-restart)
```bash
./scripts/run_predictor_daemon.sh EURUSD_otc
```

#### With fallback assets (daemon mode)
```bash
./scripts/run_predictor_daemon.sh EURUSD_otc --fallback GBPUSD_otc,EURCAD_otc,BRLUSD_otc
```
- Auto-restarts on crash/health-check failure with exponential backoff (5s → 60s max)
- Health check every 30s (process alive + prediction.json fresh < 120s)
- **Grace period: 180s** — waits for first M1 candle sync before health checks start (avoids false restarts during M1 alignment)
- Clears session.json on each restart to avoid auth/reject errors
- Log rotation daily, keeps 7 days
- Kills orphan processes on port 8080 before starting

### 4. Cron watchdog (install once)
```bash
# @reboot start daemon
# every 5min monitor daemon
# (cron jobs managed via Hermes cronjob tool)
```

### 5. View dashboard
Open browser to `http://localhost:8080/dashboard.html` and place alongside Quotex platform.

### 6. Stop
Press `Ctrl+C` in the launcher terminal.

## Prediction Output

Each prediction includes:
- `asset`, `direction` (CALL/PUT), `confidence_score` (1‑10)
- `mtf_score`, `mtf_alignment`, `htf_bias`, `ltf_aligned`
- Technical indicators: ADX, momentum %, volatility %, session multiplier
- Key levels: nearest support/resistance, near_level flag
- Dynamic expiry (seconds) and no-trade zone flag
- Timing: seconds into/remaining in current M1 candle

## Interpretation

- **Confidence 7‑10** (green): strong signal
- **Confidence 5‑6** (yellow): moderate signal
- **Confidence 1‑4** (red): weak signal – wait
- **NO‑TRADE‑ZONE**: avoid trading during last 15s of M1 candle
- **MTF alignment**: `full` > `partial` > `sideways` > `conflicted`
- **Expiry dinâmico**: suggested time to align with next structural level

## Backtesting (Deep Diagnostic)

The skill includes a comprehensive backtest engine that validates predictor signals against actual market data:

### Components
- `backtest_predictor.py` – Deep diagnostic backtest engine
- `run_backtest.sh` – Launcher for backtest execution
- `references/backtest_methodology.md` – Detailed methodology, filter logic, output interpretation, usage patterns

### Capabilities
- Reads `prediction_history.jsonl` and fetches actual M1 candles for each signal's time range
- Re-calculates full MTF breakdown (M1/M5/M15/H1) at signal timestamp
- Identifies expiry target type (support/resistance/EMA200/VWAP/round number) and distance
- Extracts complete key levels (supports, resistances, EMA200, VWAP, round numbers)
- Estimates spread at analysis time, classifies market regime (trend/range/high_vol), determines session
- Simulates StreakTracker state for adaptive threshold (6/7/8) and position sizing
- Determines WIN/LOSS using actual close price at dynamic expiry timestamp
- Applies user filters: confidence ≥ 5, MTF full/partial, no NTZ, payout ≥ 75%, spread ≤ 3 pips, regime filter, adaptive threshold

### Outputs
- `backtest_enriched.jsonl` – Full enriched signals (all original + MTF breakdown + expiry target + key levels + market context + backtest result)
- `backtest_summary.csv` – Flattened CSV for Excel (asset, direction, confidence, MTF, regime, session, outcome, pips, would_enter, filter_reasons, expiry_target_type, etc.)
- `backtest_failures.jsonl` – Only LOSS trades that passed filters (for failure analysis)
- `backtest_by_regime.csv` – Win rate by regime/session/hour
- `backtest_by_expiry_target.csv` – Win rate by expiry target type (S/R/EMA/VWAP/Round)

### Usage

```bash
# Deep backtest (full enrichment, re-calculates MTF/key levels/expiry target)
./scripts/run_backtest.sh --asset EURUSD_otc --deep

# Quick backtest (only WIN/LOSS + basic filters)
./scripts/run_backtest.sh --asset EURUSD_otc --quick

# Replay specific date
./scripts/run_backtest.sh --asset EURUSD_otc --replay-date 2025-01-15 --deep

# Custom confidence threshold
./scripts/run_backtest.sh --asset EURUSD_otc --deep --min-confidence 6.0

# Limit to last N signals (useful for deep mode on large histories)
./scripts/run_backtest.sh --asset EURUSD_otc --deep --limit 20
```

### Requirements
- `prediction_history.jsonl` must exist (run predictor first)
- Valid Quotex credentials (same as predictor)
- Internet connection for historical candle API calls

## Configuration

The launcher removes any existing `session.json` before starting to avoid `authorization/reject` errors.

Credentials are read from environment variables `QUOTEX_EMAIL` and `QUOTEX_PASSWORD` (defaults: spectremayfair@gmail.com / #9809630632) or can be overridden by editing the launcher.

## Notes

- This skill is independent of `quotex-trader`; it does not modify or depend on its state.
- The analysis engine is identical to that used in quotex-trader to ensure signal consistency.
- Zero‑risk: no trades are placed automatically.

## Oracle Cloud VPS Deployment (Free Tier)

### 1. Provision Oracle Cloud Free Tier VM

```bash
# Shape: VM.Standard.A1.Flex (ARM) - 4 OCPU, 24 GB RAM (Free)
# Image: Ubuntu 22.04 Minimal
# SSH key: upload your public key
# Network: allow ingress on ports 22 (SSH), 8080 (dashboard)
```

### 2. Initial Server Setup

```bash
# Connect via SSH
ssh ubuntu@<VPS_PUBLIC_IP>

# Update system
sudo apt update && sudo apt upgrade -y

# Install Python 3.11+, pip, git, tmux
sudo apt install -y python3 python3-pip python3-venv git tmux htop

# Create trading user (optional, for isolation)
sudo useradd -m -s /bin/bash trader
sudo usermod -aG sudo trader
su - trader
```

### 3. Deploy Skill to VPS

```bash
# Clone or copy skill directory to VPS
# Option A: Git (recommended)
git clone <your-repo> ~/quotex-predictor
cd ~/quotex-predictor

# Option B: SCP from local
# scp -r /home/falazion/.hermes/profiles/trader/skills/trading/quotex-predictor trader@<VPS_IP>:~/quotex-predictor

# Setup Python venv
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install pyquotex  # Install from GitHub if needed: pip install git+https://github.com/.../pyquotex.git
```

### 4. Configure Credentials

```bash
# Create .env file (never commit this)
cat > ~/quotex-predictor/scripts/.env << 'EOF'
QUOTEX_EMAIL=spectremayfair@gmail.com
QUOTEX_PASSWORD=#9809630632
EOF
chmod 600 ~/quotex-predictor/scripts/.env

# Update launcher to source .env
# Edit run_predictor_daemon.sh, add after line: SCRIPT_DIR="..."
# source "$SCRIPT_DIR/.env" 2>/dev/null || true
```

### 5. Run as Systemd Service (Production)

```bash
# Create systemd service for predictor daemon
sudo tee /etc/systemd/system/quotex-predictor.service > /dev/null << 'EOF'
[Unit]
Description=Quotex M1 Predictor Daemon
After=network.target

[Service]
Type=simple
User=trader
WorkingDirectory=/home/trader/quotex-predictor/scripts
Environment=QUOTEX_EMAIL=spectremayfair@gmail.com
Environment=QUOTEX_PASSWORD=#9809630632
ExecStart=/home/trader/quotex-predictor/scripts/run_predictor_daemon.sh EURUSD_otc
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

# Resource limits (adjust for ARM)
MemoryMax=2G
CPUQuota=200%

[Install]
WantedBy=multi-user.target
EOF

# Create systemd service for backtest (weekly)
sudo tee /etc/systemd/system/quotex-backtest.service > /dev/null << 'EOF'
[Unit]
Description=Quotex Predictor Weekly Backtest
After=network.target

[Service]
Type=oneshot
User=trader
WorkingDirectory=/home/trader/quotex-predictor/scripts
Environment=QUOTEX_EMAIL=spectremayfair@gmail.com
Environment=QUOTEX_PASSWORD=#9809630632
ExecStart=/home/trader/quotex-predictor/scripts/run_backtest.sh --asset EURUSD_otc --deep
StandardOutput=journal
StandardError=journal
EOF

# Weekly timer for backtest
sudo tee /etc/systemd/system/quotex-backtest.timer > /dev/null << 'EOF'
[Unit]
Description=Run Quotex Backtest Weekly

[Timer]
OnCalendar=weekly
Persistent=true
RandomizedDelaySec=1h

[Install]
WantedBy=timers.target
EOF

# Enable and start
sudo systemctl daemon-reload
sudo systemctl enable --now quotex-predictor.service
sudo systemctl enable --now quotex-backtest.timer

# Check status
sudo systemctl status quotex-predictor.service
sudo journalctl -u quotex-predictor.service -f
```

### 6. Firewall & Network

```bash
# UFW (Ubuntu firewall)
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 8080/tcp  # Dashboard
sudo ufw enable

# Oracle Cloud Security List (in Console)
# Add ingress rule: Source 0.0.0.0/0, Protocol TCP, Port 8080
```

### 7. Access Dashboard Remotely

```bash
# Option A: SSH Tunnel (secure, no public exposure)
ssh -L 8080:localhost:8080 trader@<VPS_IP>
# Then open http://localhost:8080/dashboard.html locally

# Option B: Cloudflare Tunnel (public HTTPS, free)
# Install cloudflared, create tunnel, map hostname to localhost:8080

# Option C: Direct (if firewall allows)
# Open http://<VPS_PUBLIC_IP>:8080/dashboard.html
```

### 8. Monitoring & Logs

```bash
# View predictor logs
sudo journalctl -u quotex-predictor.service -f --since "1 hour ago"

# View backtest logs
sudo journalctl -u quotex-backtest.service -f

# Check disk usage
df -h /home/trader/quotex-predictor

# Check prediction history size
wc -l /home/trader/quotex-predictor/scripts/prediction_history.jsonl

# Manual backtest trigger
sudo systemctl start quotex-backtest.service
```

### 9. ARM Optimization (Oracle A1 Flex)

```bash
# pyquotex works natively on ARM64
# For better performance, build from source if needed:
# pip install --no-binary :all: pyquotex

# Monitor CPU/Memory
htop
# Or use: watch -n 5 'ps aux | grep predictor'
```

### 10. Backup Strategy

```bash
# Daily backup of prediction_history.jsonl
cat > ~/backup_predictor.sh << 'EOF'
#!/bin/bash
DATE=$(date +%Y%m%d)
cp ~/quotex-predictor/scripts/prediction_history.jsonl ~/backups/prediction_history_${DATE}.jsonl
cp ~/quotex-predictor/scripts/trading_logs.json ~/backups/trading_logs_${DATE}.json
# Keep last 30 days
find ~/backups -name "*.jsonl" -mtime +30 -delete
find ~/backups -name "*.json" -mtime +30 -delete
EOF
chmod +x ~/backup_predictor.sh

# Cron for daily backup at 03:00
(crontab -l 2>/dev/null; echo "0 3 * * * ~/backup_predictor.sh") | crontab -
```

### 11. Cost & Limits (Oracle Free Tier)

| Resource | Free Tier Limit | Predictor Usage |
|----------|-----------------|-----------------|
| ARM Compute | 4 OCPU, 24 GB RAM | ~0.5 OCPU, ~500 MB RAM |
| Block Storage | 200 GB | ~1 GB (logs + history) |
| Network | 10 TB/month | < 1 GB/month |
| Always Free | Yes | No cost |

### 12. Troubleshooting

| Issue | Solution |
|-------|----------|
| `authorization/reject` | Service auto-clears session.json on restart; check logs |
| Rate limit (HTTP 429) | Backtest uses cache; predictor has retry logic |
| WebSocket disconnect | systemd Restart=always handles it |
| High memory | Limit MemoryMax=2G in systemd; ARM is efficient |
| Dashboard not loading | Check port 8080 firewall + Oracle Security List |

---

**Production Checklist:**
- [ ] VM provisioned and SSH hardened
- [ ] Systemd service running (predictor 24/7)
- [ ] Backtest timer enabled (weekly deep backtest)
- [ ] Dashboard accessible via SSH tunnel or Cloudflare
- [ ] Logs monitored via journalctl
- [ ] Backups configured and tested
- [ ] Resource alerts set (CPU > 80%, Memory > 80%)

## References

- `references/backtest_methodology.md` – Detailed backtest methodology, filter logic, output interpretation
- `references/fallback_asset_system.md` – Fallback asset system design, health checks, switching logic
- `references/architecture.md` – System architecture, data flow, component interaction
- `references/oracle_deployment.md` – Oracle Cloud VPS deployment guide (Free Tier)
- `references/daily_backtest_telegram.md` – Daily backtest cron job setup with Telegram reports