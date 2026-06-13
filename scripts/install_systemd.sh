#!/bin/bash
# ===== Instala Systemd Services =====
# Uso: sudo ./install_systemd.sh

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SYSTEMD_DIR="/etc/systemd/system"

if [[ $EUID -ne 0 ]]; then
    echo "Execute como root: sudo ./install_systemd.sh"
    exit 1
fi

echo "=== Instalando Systemd Services ==="

# Copia service files
cp "$REPO_DIR/systemd/quotex-predictor.service" "$SYSTEMD_DIR/"
cp "$REPO_DIR/systemd/quotex-backtest.service" "$SYSTEMD_DIR/"
cp "$REPO_DIR/systemd/quotex-backtest.timer" "$SYSTEMD_DIR/"

# Ajusta paths nos service files (substitui /home/trader pelo caminho real)
REAL_PATH="$(cd "$(dirname "$(dirname "$(dirname "${BASH_SOURCE[0]}")")")" && pwd)"
sed -i "s|/home/trader/quotex-predictor|$REAL_PATH|g" /etc/systemd/system/quotex-predictor.service
sed -i "s|/home/trader/quotex-predictor|$REAL_PATH|g" /etc/systemd/system/quotex-backtest.service

# Recarrega systemd
systemctl daemon-reload

# Enable e start
systemctl enable --now quotex-predictor.service
systemctl enable --now quotex-backtest.timer

echo "=== Serviços instalados ==="
systemctl status quotex-predictor.service --no-pager
systemctl status quotex-backtest.timer --no-pager

echo ""
echo "Comandos úteis:"
echo "  systemctl status quotex-predictor.service"
echo "  journalctl -u quotex-predictor.service -f"
echo "  systemctl start quotex-backtest.service  # roda backtest manual"
echo "  systemctl list-timers"