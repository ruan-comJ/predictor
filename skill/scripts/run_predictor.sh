#!/bin/bash
# ===== Quotex M1 Predictor Launcher =====
# Este script inicia:
# 1. Servidor HTTP para o dashboard (porta 8080)
# 2. O predictor de análise em tempo real
#
# Uso: ./run_predictor.sh --asset EURUSD_otc [--fallback GBPUSD_otc,EURCAD_otc]
# Para parar: Ctrl+C (para o predictor) - o servidor será encerrado automaticamente

# Determina o diretório onde este script está localizado
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# O diretório raiz dos scripts é o próprio SCRIPT_DIR (já estamos na pasta scripts)
# Mas os arquivos predictor.py, dashboard.html, etc estão diretamente neste diretório

# Função para limpar processos ao sair
cleanup() {
    echo -e "\n[Launcher] Encerrando servidor HTTP..."
    if [ ! -z "$SERVER_PID" ]; then
        kill "$SERVER_PID" 2>/dev/null
        wait "$SERVER_PID" 2>/dev/null
    fi
    echo "[Launcher] Servidor encerrado. Adeus!"
}

# Captura sinais de término para limpeza adequada
trap cleanup SIGINT SIGTERM EXIT

# Verifica se Python está disponível
if ! command -v python3 &> /dev/null; then
    echo "[Erro] Python3 não encontrado. Por favor, instale o Python 3.7+"
    exit 1
fi

# Verifica se o script do predictor existe no diretório atual
if [ ! -f "predictor.py" ]; then
    echo "[Erro] predictor.py não encontrado em $SCRIPT_DIR"
    echo "Arquivos disponíveis:"
    ls -la
    exit 1
fi

# Remover session.json existente para evitar problemas de autorização/reject
echo "[Launcher] Removendo session.json antigo (se existir)..."
rm -f "$SCRIPT_DIR/session.json"

# Inicia o servidor HTTP em background
echo "[Launcher] Iniciando servidor HTTP na porta 8080..."
python3 -m http.server 8080 > /dev/null 2>&1 &
SERVER_PID=$!
sleep 2 # Aguarda o servidor iniciar

# Verifica se o servidor iniciou
if ! ps -p $SERVER_PID > /dev/null; then
    echo "[Erro] Falha ao iniciar o servidor HTTP"
    exit 1
fi

echo "[Launcher] Servidor HTTP iniciado (PID: $SERVER_PID)"
echo "[Launcher] Dashboard disponível em: http://localhost:8080/dashboard.html"
echo "[Launcher] Pressione Ctrl+C para encerrar ambos os processos"
echo "[Launcher] ------------------------------------------------"

# Executa o predictor com os argumentos fornecidos
export PYTHONPATH="/home/falazion/.hermes/profiles/trader/skills/quotex-trader/scripts:$SCRIPT_DIR"
python3 predictor.py "$@"
# Quando o predictor terminar, o trap será acionado e fará o cleanup