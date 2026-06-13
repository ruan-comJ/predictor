#!/bin/bash
# ===== Quotex M1 Predictor — Daemon 24/7 com Auto-Restart =====
# Este wrapper:
#   - Roda o predictor em loop infinito com restart automático
#   - Limpa session.json a cada restart (evita authorization/reject)
#   - Loga tudo em predictor_daemon.log com rotação diária
#   - Mata processos órfãos na porta 8080 antes de subir
#   - Suporta múltiplos assets via --asset (padrão: EURUSD_otc)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Configurações
ASSET="${1:-EURUSD_otc}"
# Parse fallback from remaining args
FALLBACK_ARGS=""
shift 2>/dev/null || true
while [[ $# -gt 0 ]]; do
    case $1 in
        --fallback)
            FALLBACK_ARGS="--fallback $2"
            shift 2
            ;;
        *)
            shift
            ;;
    esac
done
LOG_FILE="$SCRIPT_DIR/predictor_daemon.log"
PID_FILE="$SCRIPT_DIR/predictor_daemon.pid"
MAX_RESTART_DELAY=60   # max segundos entre restarts (backoff exponencial)
HEALTH_CHECK_INTERVAL=30  # segundos entre health checks internos
HEALTH_CHECK_GRACE=180  # segundos de grace period antes do primeiro health check (aguarda 1ª vela M1 + sync)

# Cores para log
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log() {
    local level="$1"
    shift
    local msg="$*"
    local timestamp=$(date '+%Y-%m-%d %H:%M:%S')
    echo -e "${timestamp} [${level}] ${msg}" | tee -a "$LOG_FILE"
}

log_info()  { log "${GREEN}INFO${NC}"  "$@"; }
log_warn()  { log "${YELLOW}WARN${NC}"  "$@"; }
log_error() { log "${RED}ERROR${NC}" "$@"; }

# Rotação de log diária (mantém últimos 7 dias)
rotate_log() {
    local today=$(date '+%Y-%m-%d')
    if [[ -f "$LOG_FILE" ]]; then
        local log_date=$(stat -c %y "$LOG_FILE" | cut -d' ' -f1)
        if [[ "$log_date" != "$today" ]]; then
            mv "$LOG_FILE" "${LOG_FILE}.${log_date}"
            find "$SCRIPT_DIR" -name "predictor_daemon.log.*" -mtime +7 -delete
            log_info "Log rotacionado (arquivo anterior: ${LOG_FILE}.${log_date})"
        fi
    fi
}

# Mata processo na porta 8080 se existir
kill_port_8080() {
    local pids=$(lsof -ti:8080 2>/dev/null || true)
    if [[ -n "$pids" ]]; then
        log_warn "Matando processos na porta 8080: $pids"
        kill -9 $pids 2>/dev/null || true
        sleep 1
    fi
}

# Verifica se o predictor está respondendo (health check)
health_check() {
    local predictor_pid="$1"
    if ! kill -0 "$predictor_pid" 2>/dev/null; then
        return 1  # processo morreu
    fi
    # Verifica se prediction.json foi atualizado nos últimos 120s
    if [[ -f "$SCRIPT_DIR/prediction.json" ]]; then
        local last_mod=$(stat -c %Y "$SCRIPT_DIR/prediction.json" 2>/dev/null || echo 0)
        local now=$(date +%s)
        if (( now - last_mod > 120 )); then
            log_warn "Health check falhou: prediction.json não atualizado há >120s"
            return 1
        fi
    else
        log_warn "Health check falhou: prediction.json não existe"
        return 1
    fi
    return 0
}

# Inicia uma instância do predictor
start_predictor() {
    local asset="$1"
    local email="${QUOTEX_EMAIL:-spectremayfair@gmail.com}"
    local password="${QUOTEX_PASSWORD:-#9809630632}"

    # Limpa session.json antigo
    rm -f "$SCRIPT_DIR/session.json"

    # Inicia servidor HTTP
    python3 -m http.server 8080 > /dev/null 2>&1 &
    local server_pid=$!
    sleep 2

    if ! kill -0 "$server_pid" 2>/dev/null; then
        log_error "Servidor HTTP falhou ao iniciar"
        return 1
    fi
    log_info "Servidor HTTP iniciado (PID: $server_pid)"

    # Inicia predictor.py com PYTHONPATH para encontrar quotex
    log_info "Iniciando predictor para $asset..."
    if [[ -n "$FALLBACK_ARGS" ]]; then
        log_info "Fallback assets: $FALLBACK_ARGS"
    fi
    export PYTHONPATH="/home/falazion/.hermes/profiles/trader/skills/quotex-trader/scripts:$SCRIPT_DIR"
    PYTHONPATH="/home/falazion/.hermes/profiles/trader/skills/quotex-trader/scripts:$SCRIPT_DIR" \
    python3 predictor.py --asset "$asset" $FALLBACK_ARGS --email "$email" --password "$password" \
        >> "$LOG_FILE" 2>&1 &
    local predictor_pid=$!

    echo "$predictor_pid" > "$PID_FILE"
    echo "$server_pid" >> "$PID_FILE"

    log_info "Predictor iniciado (PID: $predictor_pid)"
    return 0
}

# Para tudo graciosamente
stop_all() {
    if [[ -f "$PID_FILE" ]]; then
        local pids=$(cat "$PID_FILE" 2>/dev/null || true)
        for pid in $pids; do
            if kill -0 "$pid" 2>/dev/null; then
                log_info "Encerrando PID $pid..."
                kill -TERM "$pid" 2>/dev/null || true
                sleep 2
                if kill -0 "$pid" 2>/dev/null; then
                    kill -KILL "$pid" 2>/dev/null || true
                fi
            fi
        done
        rm -f "$PID_FILE"
    fi
    kill_port_8080
    log_info "Todos os processos encerrados"
}

# Trap para sinais
trap 'log_info "Sinal recebido, encerrando..."; stop_all; exit 0' SIGINT SIGTERM

# ===== MAIN LOOP =====
log_info "=== Iniciando Quotex Predictor Daemon 24/7 ==="
log_info "Asset: $ASSET | Log: $LOG_FILE | PID file: $PID_FILE"

restart_delay=5
last_health_check=0

while true; do
    rotate_log
    kill_port_8080

    if start_predictor "$ASSET"; then
        restart_delay=5  # reset backoff em sucesso
        log_info "Predictor rodando. Monitorando..."
        
        # Grace period: aguarda primeira vela M1 antes de iniciar health checks
        log_info "Grace period: aguardando ${HEALTH_CHECK_GRACE}s para primeira vela M1..."
        sleep "$HEALTH_CHECK_GRACE"
        last_health_check=$(date +%s)

        # Loop de health check enquanto o predictor vive
        while true; do
            sleep "$HEALTH_CHECK_INTERVAL"
            now=$(date +%s)

            # Health check a cada HEALTH_CHECK_INTERVAL
            if (( now - last_health_check >= HEALTH_CHECK_INTERVAL )); then
                predictor_pid=$(head -1 "$PID_FILE" 2>/dev/null || echo "")
                if [[ -n "$predictor_pid" ]] && ! health_check "$predictor_pid"; then
                    log_warn "Health check falhou — reiniciando predictor..."
                    break  # sai do inner loop, vai pro restart
                fi
                last_health_check=$now
            fi

            # Verifica se o processo principal ainda existe
            predictor_pid=$(head -1 "$PID_FILE" 2>/dev/null || echo "")
            if [[ -z "$predictor_pid" ]] || ! kill -0 "$predictor_pid" 2>/dev/null; then
                log_warn "Processo do predictor morreu — reiniciando..."
                break
            fi
        done
    else
        log_error "Falha ao iniciar predictor"
    fi

    # Cleanup antes do restart
    stop_all
    log_warn "Aguardando ${restart_delay}s antes de reiniciar (backoff)..."
    sleep "$restart_delay"
    restart_delay=$(( restart_delay * 2 ))
    if (( restart_delay > MAX_RESTART_DELAY )); then
        restart_delay=$MAX_RESTART_DELAY
    fi
done