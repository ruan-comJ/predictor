# Oracle Cloud Free Tier Deployment Guide

## 1. Provision VM

**Shape**: `VM.Standard.A1.Flex` (ARM) - 4 OCPU, 24 GB RAM (Always Free)
**Image**: Ubuntu 22.04 Minimal
**SSH Key**: Upload your public key
**Network**: Allow ingress on ports 22 (SSH), 8080 (Dashboard)

## 2. Initial Server Setup

```bash
# Connect via SSH
ssh ubuntu@<VPS_PUBLIC_IP>

# Update system
sudo apt update && sudo apt upgrade -y

# Install dependencies
sudo apt install -y python3 python3-pip python3-venv git tmux htop

# Create trading user (isolation)
sudo useradd -m -s /bin/bash trader
sudo usermod -aG sudo trader
su - trader
```

## 3. Deploy Repository

```bash
# Clone repo
git clone <your-repo> ~/quotex-predictor
cd ~/quotex-predictor

# Setup Python venv
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install pyquotex  # ou: pip install git+https://github.com/.../pyquotex.git
```

## 4. Configure Credentials

```bash
# Create .env (never commit!)
cp config/.env.example ~/quotex-predictor/skill/scripts/.env
chmod 600 ~/quotex-predictor/skill/scripts/.env

# Edit with your credentials
nano ~/quotex-predictor/skill/scripts/.env
```

## 5. Install Systemd Services

```bash
# Run installer (as root)
sudo ./scripts/install_systemd.sh

# Verify
systemctl status quotex-predictor.service
systemctl status quotex-backtest.timer
```

## 6. Firewall & Network

```bash
# UFW
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 8080/tcp  # Dashboard
sudo ufw enable

# Oracle Cloud Security List (Console)
# Add ingress: Source 0.0.0.0/0, TCP, Port 8080
```

## 7. Dashboard Access

**Option A: SSH Tunnel (recommended, secure)**
```bash
ssh -L 8080:localhost:8080 trader@<VPS_IP>
# Open http://localhost:8080/dashboard.html locally
```

**Option B: Cloudflare Tunnel (public HTTPS, free)**
```bash
# Install cloudflared
# Create tunnel mapping hostname → localhost:8080
```

## 8. Monitoring

```bash
# Live logs
sudo journalctl -u quotex-predictor.service -f --since "1 hour ago"

# Backtest logs
sudo journalctl -u quotex-backtest.service -f

# Disk usage
df -h ~/quotex-predictor

# History size
wc -l ~/quotex-predictor/skill/scripts/prediction_history.jsonl

# Manual backtest
sudo systemctl start quotex-backtest.service
```

## 9. ARM Optimization (A1 Flex)

```bash
# pyquotex works natively on ARM64
# For better performance:
pip install --no-binary :all: pyquotex

# Monitor
htop
watch -n 5 'ps aux | grep predictor'
```

## 10. Backup Strategy

```bash
# Daily backup at 03:00
(crontab -l 2>/dev/null; echo "0 3 * * * ~/quotex-predictor/scripts/backup_predictor.sh") | crontab -

# Or use systemd timer
```

## 11. Cost & Limits

| Resource | Free Tier | Predictor Usage |
|----------|-----------|-----------------|
| ARM Compute | 4 OCPU, 24 GB | ~0.5 OCPU, 500 MB |
| Block Storage | 200 GB | ~1 GB |
| Network | 10 TB/month | < 1 GB/month |

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| `authorization/reject` | Service clears session.json on restart |
| Rate limit (429) | Backtest uses cache; predictor has retry |
| WebSocket disconnect | systemd Restart=always handles it |
| High memory | MemoryMax=2G in systemd |
| Dashboard not loading | Check port 8080 firewall + Security List |

---

## Production Checklist

- [ ] VM provisioned, SSH hardened
- [ ] Systemd service running (24/7)
- [ ] Backtest timer enabled (daily 21:00)
- [ ] Dashboard via SSH tunnel/Cloudflare
- [ ] Logs monitored via journalctl
- [ ] Backups configured & tested
- [ ] Resource alerts (CPU > 80%, Mem > 80%)