# Oracle Cloud VPS Deployment Guide (Free Tier)

## Why Oracle Cloud Free Tier
- **Always Free** (no 30-day expiry like AWS/GCP/Azure)
- **ARM Compute**: VM.Standard.A1.Flex — 4 OCPU, 24 GB RAM
- **Storage**: 200 GB block volume
- **Network**: 10 TB/month egress
- **Cost**: $0/month for our usage (~0.5 OCPU, ~500 MB RAM, <1 GB/month network)

## Architecture on VPS

```
┌─────────────────────────────────────────────────────────────────┐
│                    ORACLE CLOUD FREE TIER                       │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │              VM.Standard.A1.Flex (ARM)                   │   │
│  │  4 OCPU • 24 GB RAM • Ubuntu 22.04 Minimal               │   │
│  │                                                         │   │
│  │  ┌─────────────────────────────────────────────────┐   │   │
│  │  │              systemd (PID 1)                    │   │   │
│  │  │  ┌──────────────────┐  ┌────────────────────┐  │   │   │
│  │  │  │ quotex-predictor │  │ quotex-backtest    │  │   │   │
│  │  │  │ .service         │  │ .timer (weekly)    │  │   │   │
│  │  │  │                  │  │                    │  │   │   │
│  │  │  │ run_predictor_   │  │ run_backtest.sh    │  │   │   │
│  │  │  │ daemon.sh        │  │ --deep             │  │   │   │
│  │  │  │                  │  │                    │   │   │   │
│  │  │  │ ▸ 24/7 daemon    │  │ ▸ Deep backtest    │  │   │   │
│  │  │  │ ▸ Auto-restart   │  │ ▸ Gera CSVs/JSONL  │  │   │   │
│  │  │  │ ▸ Health check   │  │ ▸ Salva em scripts/│  │   │   │
│  │  │  │ ▸ Log rotation   │  │                    │  │   │   │
│  │  │  └────────┬─────────┘  └────────┬─────────┘  │   │   │
│  │  │           │                     │             │   │   │
│  │  │           ▼                     ▼             │   │   │
│  │  │  ┌─────────────────────────────────────────┐  │   │   │
│  │  │  │         Python venv + pyquotex          │  │   │   │
│  │  │  │  ▸ predictor.py (analysis engine)       │  │   │   │
│  │  │  │  ▸ backtest_predictor.py (diagnostic)   │  │   │   │
│  │  │  │  ▸ quotex.py (shared functions)         │  │   │   │
│  │  │  └─────────────────────────────────────────┘  │   │   │
│  │  └─────────────────────────────────────────────┘   │   │
│  └─────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
```

## Step-by-Step Deployment

### 1. Provision VM
- **Shape**: VM.Standard.A1.Flex (ARM)
- **OCPU**: 4 (max free)
- **Memory**: 24 GB (max free)
- **Image**: Ubuntu 22.04 Minimal
- **SSH Key**: Upload your public key
- **Network**: VCN with public subnet, Security List allowing:
  - Port 22 (SSH) — your IP only
  - Port 8080 (dashboard) — your IP only (or 0.0.0.0/0 if using SSH tunnel)

### 2. Initial Server Setup
```bash
ssh ubuntu@<VPS_PUBLIC_IP>

# Update & install deps
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-pip python3-venv git tmux htop ufw

# Create trading user (isolation)
sudo useradd -m -s /bin/bash trader
sudo usermod -aG sudo trader
su - trader
```

### 3. Deploy Skill
```bash
# Option A: Git (recommended)
git clone <your-repo> ~/quotex-predictor
cd ~/quotex-predictor

# Option B: SCP from local
# scp -r /path/to/quotex-predictor trader@<VPS_IP>:~/quotex-predictor

# Python venv
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install pyquotex  # or: pip install git+https://github.com/.../pyquotex.git
```

### 4. Configure Credentials
```bash
# Create .env (never commit)
cat > ~/quotex-predictor/scripts/.env << 'EOF'
QUOTEX_EMAIL=spectremayfair@gmail.com
QUOTEX_PASSWORD=#9809630632
EOF
chmod 600 ~/quotex-predictor/scripts/.env

# Update launcher to source .env
# Edit run_predictor_daemon.sh, add after SCRIPT_DIR line:
# source "$SCRIPT_DIR/.env" 2>/dev/null || true
```

### 5. Systemd Services (Production)

#### Predictor Daemon (24/7)
```bash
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

# Resource limits for ARM
MemoryMax=2G
CPUQuota=200%

[Install]
WantedBy=multi-user.target
EOF
```

#### Weekly Backtest (Timer)
```bash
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
```

#### Enable & Start
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now quotex-predictor.service
sudo systemctl enable --now quotex-backtest.timer

# Verify
sudo systemctl status quotex-predictor.service
sudo journalctl -u quotex-predictor.service -f
```

### 6. Firewall & Network
```bash
# UFW
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 8080/tcp  # Dashboard
sudo ufw enable

# Oracle Cloud Console → Security Lists → Ingress Rules
# Add: Source 0.0.0.0/0, Protocol TCP, Port 8080 (or restrict to your IP)
```

### 7. Dashboard Access (Secure)

#### Option A: SSH Tunnel (Recommended — no public exposure)
```bash
# On your LOCAL machine
ssh -L 8080:localhost:8080 trader@<VPS_IP>
# Then open http://localhost:8080/dashboard.html
```

#### Option B: Cloudflare Tunnel (Free HTTPS)
```bash
# On VPS
wget https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64
chmod +x cloudflared
sudo mv cloudflared /usr/local/bin/
cloudflared tunnel login
cloudflared tunnel create quotex-predictor
cloudflared tunnel route dns quotex-predictor predictor.yourdomain.com
# Run as service or: cloudflared tunnel run quotex-predictor
```

#### Option C: Direct (if firewall allows)
```
http://<VPS_PUBLIC_IP>:8080/dashboard.html
```

### 8. Monitoring & Logs
```bash
# Live logs
sudo journalctl -u quotex-predictor.service -f

# Last hour
sudo journalctl -u quotex-predictor.service --since "1 hour ago"

# Service status
sudo systemctl status quotex-predictor.service

# Check prediction history size
wc -l ~/quotex-predictor/scripts/prediction_history.jsonl

# Manual backtest trigger
sudo systemctl start quotex-backtest.service
```

### 9. ARM Optimization
```bash
# pyquotex works natively on ARM64
# Build from source if needed for performance:
pip install --no-binary :all: pyquotex

# Monitor resources
htop
# Or: watch -n 5 'ps aux | grep predictor'
```

### 10. Backup Strategy
```bash
# Daily backup script
cat > ~/backup_predictor.sh << 'EOF'
#!/bin/bash
DATE=$(date +%Y%m%d)
mkdir -p ~/backups
cp ~/quotex-predictor/scripts/prediction_history.jsonl ~/backups/prediction_history_${DATE}.jsonl
cp ~/quotex-predictor/scripts/trading_logs.json ~/backups/trading_logs_${DATE}.json 2>/dev/null || true
# Keep last 30 days
find ~/backups -name "*.jsonl" -mtime +30 -delete
find ~/backups -name "*.json" -mtime +30 -delete
EOF
chmod +x ~/backup_predictor.sh

# Cron: daily at 03:00
(crontab -l 2>/dev/null; echo "0 3 * * * ~/backup_predictor.sh") | crontab -
```

### 11. Resource Usage (Free Tier Limits)

| Resource | Free Tier | Predictor Usage | Margin |
|----------|-----------|-----------------|--------|
| ARM OCPU | 4 | ~0.5 | 87% free |
| RAM | 24 GB | ~500 MB | 98% free |
| Block Storage | 200 GB | ~1 GB | 99.5% free |
| Network Egress | 10 TB/mo | < 1 GB/mo | 99.9% free |

### 12. Troubleshooting

| Issue | Solution |
|-------|----------|
| `authorization/reject` | Service auto-clears session.json on restart; check `journalctl -u quotex-predictor` |
| Rate limit (HTTP 429) | Backtest uses cache; predictor has retry logic (3x with backoff) |
| WebSocket disconnect | systemd `Restart=always` handles it; check logs |
| High memory | `MemoryMax=2G` in systemd; ARM is efficient |
| Dashboard not loading | Check port 8080: `sudo ufw status` + Oracle Security List ingress rule |

## Production Checklist
- [ ] VM provisioned and SSH hardened (key-only, disable password auth)
- [ ] Systemd service running (predictor 24/7)
- [ ] Backtest timer enabled (weekly deep backtest)
- [ ] Dashboard accessible via SSH tunnel or Cloudflare
- [ ] Logs monitored via journalctl
- [ ] Backups configured and tested (restore test)
- [ ] Resource alerts set (CPU > 80%, Memory > 80%)
- [ ] Security: UFW + Oracle Security Lists restrict to your IP