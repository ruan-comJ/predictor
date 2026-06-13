#!/bin/bash
# ===== Monitor do Daemon — rodado via cron a cada 5 min =====
# Verifica se o daemon está vivo; se não, inicia.

SCRIPT_DIR="/home/falazion/.hermes/profiles/trader/skills/trading/quotex-predictor/scripts"
DAEMON_SCRIPT="$SCRIPT_DIR/run_predictor_daemon.sh"
PID_FILE="$SCRIPT_DIR/predictor_daemon.pid"
LOG_FILE="$SCRIPT_DIR/daemon_monitor.log"
ASSET="${ASSET:-EURUSD_otc}"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >> "$LOG_FILE"
}

# Verifica se o daemon (processo principal do wrapper) está rodando
if [[ -f "$PID_FILE" ]]; then
    main_pid=$(head -1 "$PID_FILE" 2>/dev/null || echo "")
    if [[ -n "$main_pid" ]] && kill -0 "$main_pid" 2>/dev/null; then
        # Daemon vivo — verifica se prediction.json está fresco (< 180s)
        if [[ -f "$SCRIPT_DIR/prediction.json" ]]; then
            last_mod=$(stat -c %Y "$SCRIPT_DIR/prediction.json" 2>/dev/null || echo 0)
            now=$(date +%s)
            if (( now - last_mod < 180 )); then
                log "OK: Daemon rodando (PID $main_pid), prediction.json atualizado"
                exit 0
            fi
        fi
        log "WARN: Daemon PID $main_pid existe mas prediction.json desatualizado"
    else
        log "WARN: PID file existe mas processo $main_pid não encontrado"
    fi
else
    log "WARN: PID file não encontrado"
fi

# Se chegou aqui, precisa (re)iniciar
log "ACTION: Iniciando daemon para $ASSET..."
cd "$SCRIPT_DIR"
nohup "$DAEMON_SCRIPT" "$ASSET" >> "$SCRIPT_DIR/predictor_daemon.log" 2>&1 &
disown
log "Daemon iniciado em background"