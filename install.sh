#!/bin/bash
# ===== Quotex Predictor - Instalação Automatizada =====
# Uso: ./install.sh

set -euo pipefail

# Cores
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log_info()  { echo -e "${GREEN}[INFO]${NC} $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$REPO_DIR/skill"
SCRIPTS_DIR="$SKILL_DIR/scripts"

log_info "=== Quotex Predictor - Instalação ==="
log_info "Diretório: $REPO_DIR"

# 1. Verifica Python
if ! command -v python3 &> /dev/null; then
    log_error "Python3 não encontrado. Instale: sudo apt install python3 python3-venv"
    exit 1
fi
log_info "Python3: $(python3 --version)"

# 2. Cria venv
log_info "Criando virtual environment..."
python3 -m venv "$SCRIPTS_DIR/venv"
source "$SCRIPTS_DIR/venv/bin/activate"

# 3. Atualiza pip
pip install --upgrade pip

# 4. Instala pyquotex
log_info "Instalando pyquotex..."
pip install pyquotex  # ou: pip install git+https://github.com/.../pyquotex.git

# 5. Torna scripts executáveis
log_info "Tornando scripts executáveis..."
chmod +x "$SCRIPTS_DIR"/*.sh
chmod +x "$SCRIPTS_DIR"/*.py

# 6. Configura .env
if [[ ! -f "$SCRIPTS_DIR/.env" ]]; then
    log_info "Criando .env a partir do exemplo..."
    cp "$REPO_DIR/config/.env.example" "$SCRIPTS_DIR/.env"
    log_warn "EDITE $SCRIPTS_DIR/.env com suas credenciais Quotex!"
else
    log_info ".env já existe"
fi

# 7. Testes rápidos
log_info "Testando imports..."
cd "$SCRIPTS_DIR"
python3 -c "
import sys
sys.path.insert(0, '.')
from quotex import (
    get_price_history, analyze_multi_timeframe_trend, calculate_confidence,
    find_key_levels, calculate_volatility, get_trading_session_multiplier,
    calculate_optimal_expiry, check_no_trade_zone, calculate_ema200,
    calculate_vwap_approx, calculate_atr, find_next_structural_level,
    analyze_trend, StreakTracker, CONFIG
)
from pyquotex.stable_api import Quotex
print('✓ Todos os imports OK')
"

# 8. Torna scripts de deploy executáveis
chmod +x "$REPO_DIR/scripts"/*.sh 2>/dev/null || true
chmod +x "$REPO_DIR/analysis"/*.py 2>/dev/null || true

log_info "=== Instalação Concluída ==="
echo ""
echo "Próximos passos:"
echo "1. Edite $SCRIPTS_DIR/.env com suas credenciais Quotex"
echo "2. Teste: cd $SCRIPTS_DIR && ./run_predictor.sh --asset EURUSD_otc --fallback GBPUSD_otc,EURCAD_otc"
echo "3. Para produção: sudo ./install_systemd.sh"
echo ""
log_info "Pronto!"