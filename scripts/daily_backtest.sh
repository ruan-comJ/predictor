#!/bin/bash
# ===== Daily Backtest + Telegram Report =====
# Executa backtest deep e envia relatório via Telegram (Hermes)
# Uso: ./daily_backtest.sh [asset]

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$(dirname "${BASH_SOURCE[0]}")")" && pwd)"
SKILL_DIR="$REPO_DIR/skill"
SCRIPTS_DIR="$SKILL_DIR/scripts"

# Config
ASSET="${1:-EURUSD_otc}"
DATE=$(date +%Y-%m-%d)
REPORT_FILE="/tmp/backtest_report_${DATE}.txt"

log() { echo "[$(date '+%H:%M:%S')] $*"; }

log "=== Iniciando Backtest Diário $DATE ==="

cd "$SCRIPTS_DIR"
source venv/bin/activate

# Roda backtest deep
log "Rodando backtest deep para $ASSET..."
python3 backtest_predictor.py --asset "$ASSET" --deep --no-output 2>&1 | tee "$REPORT_FILE"

# Verifica se arquivos foram gerados
if [[ ! -f backtest_summary.csv ]]; then
    log "ERRO: backtest_summary.csv não gerado"
    exit 1
fi

# Gera relatório executivo
{
    echo "=== BACKTEST DIÁRIO - $DATE ==="
    echo "Asset: $ASSET"
    echo "Timestamp: $(date)"
    echo ""
    
    # Stats gerais
    TOTAL=$(tail -n +2 backtest_summary.csv | wc -l)
    echo "Total sinais: $TOTAL"
    
    # Filtrados
    FILTERED=$(awk -F',' '$23 == "True" {count++} END {print count+0}' backtest_summary.csv)
    WINS=$(awk -F',' '$23 == "True" && $20 == "WIN" {count++} END {print count+0}' backtest_summary.csv)
    if [[ $FILTERED -gt 0 ]]; then
        WR=$(( WINS * 100 / FILTERED ))
        echo "Sinais filtrados: $FILTERED | Wins: $WINS | WR: ${WR}%"
    fi
    
    # Profit Factor (aproximado via pips)
    if [[ $FILTERED -gt 0 ]]; then
        # Usa python para cálculo mais preciso
        PF=$(python3 -c "
import csv
wins_pips = 0
losses_pips = 0
with open('backtest_summary.csv') as f:
    reader = csv.DictReader(f)
    for row in reader:
        if row['would_enter'] == 'True' and row['outcome'] in ('WIN', 'LOSS'):
            pips = float(row['pips'] or 0)
            if row['outcome'] == 'WIN':
                wins_pips += abs(pips)
            else:
                losses_pips += abs(pips)
pf = wins_pips / losses_pips if losses_pips > 0 else 999
print(f'{pf:.2f}')
")
        echo "Profit Factor: $PF"
    fi
    
    echo ""
    echo "--- TOP REGIMES ---"
    if [[ -f backtest_by_regime.csv ]]; then
        tail -n +2 backtest_by_regime.csv | sort -t',' -k7 -nr | head -5 | while IFS=',' read -r regime session hour total wins losses wr; do
            echo "$regime | $session | $hourh | $total trades | $wr% WR"
        done
    fi
    
    echo ""
    echo "--- TOP EXPIRY TARGETS ---"
    if [[ -f backtest_by_expiry_target.csv ]]; then
        tail -n +2 backtest_by_expiry_target.csv | sort -t',' -k5 -nr | head -5 | while IFS=',' read -r target total wins losses wr; do
            echo "$target | $total trades | $wr% WR"
        done
    fi
    
    echo ""
    echo "--- FALHAS RECENTES ---"
    if [[ -f backtest_failures.jsonl ]]; then
        python3 -c "
import json
with open('backtest_failures.jsonl') as f:
    for i, line in enumerate(f):
        if i >= 5: break
        d = json.loads(line)
        br = d.get('backtest_result', {})
        mc = d.get('market_context', {})
        et = d.get('expiry_target', {})
        print(f\"  {d['asset']} {d['direction']} conf={d['confidence_score']} regime={mc.get('regime')} target={et.get('type')} pips={br.get('pips')}\")
"
    fi
    
} > "$REPORT_FILE"

cat "$REPORT_FILE"

# Envia via Hermes/Telegram (se configurado)
if command -v hermes &> /dev/null; then
    log "Enviando relatório via Hermes/Telegram..."
    hermes send_message --platform telegram --message "$(cat "$REPORT_FILE")" 2>/dev/null || log "Hermes não configurado ou erro no envio"
else
    log "Hermes CLI não encontrado - relatório salvo em $REPORT_FILE"
fi

log "=== Backtest Concluído ==="