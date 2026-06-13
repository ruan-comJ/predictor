#!/bin/bash
# ===== Backtest Predictor Launcher =====
# Executa backtest profundo nos sinais do predictor
#
# Uso: ./run_backtest.sh --asset EURUSD_otc [--deep|--quick] [--min-confidence 5.0] [--replay-date 2025-01-15]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Verifica se o predictor.py existe (para confirmar que estamos no lugar certo)
if [ ! -f "predictor.py" ]; then
    echo "[Erro] predictor.py não encontrado em $SCRIPT_DIR"
    exit 1
fi

# Verifica se prediction_history.jsonl existe
if [ ! -f "prediction_history.jsonl" ]; then
    echo "[Aviso] prediction_history.jsonl não encontrado."
    echo "        Rode o predictor primeiro para gerar sinais."
    echo ""
fi

echo "[Backtest] Iniciando backtest para $1..."
echo "[Backtest] Diretório: $SCRIPT_DIR"
echo ""

# Passa todos os argumentos para o script Python
python3 backtest_predictor.py "$@"

echo ""
echo "[Backtest] Concluído. Verifique os arquivos de saída:"
echo "  - backtest_enriched.jsonl  (sinais enriquecidos completos)"
echo "  - backtest_summary.csv     (resumo para Excel)"
echo "  - backtest_failures.jsonl  (apenas LOSS para análise)"
echo "  - backtest_by_regime.csv   (win rate por regime/sessão/hora)"
echo "  - backtest_by_expiry_target.csv (win rate por tipo de target)"