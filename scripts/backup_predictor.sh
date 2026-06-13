#!/bin/bash
# ===== Backup Diário =====
# Uso: ./backup_predictor.sh

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$(dirname "${BASH_SOURCE[0]}")")" && pwd)"
SCRIPTS_DIR="$REPO_DIR/skill/scripts"
BACKUP_DIR="$REPO_DIR/backups"

mkdir -p "$BACKUP_DIR"

DATE=$(date +%Y%m%d)
log() { echo "[$(date '+%H:%M:%S')] $*"; }

log "=== Backup $DATE ==="

# Backup prediction_history
if [[ -f "$REPO_DIR/skill/scripts/prediction_history.jsonl" ]]; then
    cp "$REPO_DIR/skill/scripts/prediction_history.jsonl" "$BACKUP_DIR/prediction_history_${DATE}.jsonl"
    log "✓ prediction_history.jsonl"
fi

# Backup trading_logs
if [[ -f "$REPO_DIR/skill/scripts/trading_logs.json" ]]; then
    cp "$REPO_DIR/skill/scripts/trading_logs.json" "$BACKUP_DIR/trading_logs_${DATE}.json"
    log "✓ trading_logs.json"
fi

# Backup CSVs de backtest
for f in backtest_summary.csv backtest_enriched.jsonl backtest_failures.jsonl backtest_by_regime.csv backtest_by_expiry_target.csv; do
    if [[ -f "$REPO_DIR/skill/scripts/$f" ]]; then
        cp "$REPO_DIR/skill/scripts/$f" "$BACKUP_DIR/${f}_${DATE}"
    fi
done

# Rotação: mantém últimos 30 dias
find "$BACKUP_DIR" -name "*.jsonl" -mtime +30 -delete
find "$BACKUP_DIR" -name "*.json" -mtime +30 -delete
find "$BACKUP_DIR" -name "*.csv" -mtime +30 -delete

log "=== Backup Concluído ==="