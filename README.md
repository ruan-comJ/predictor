# Quotex Predictor - Deploy Repository

Sistema completo de análise técnica em tempo real para Quotex (Opções Binárias) com:
- **Predictor 24/7**: Análise sincronizada com abertura de vela M1
- **Dashboard Web**: Visualização em tempo real (porta 8080)
- **Fallback Automático**: Troca de asset se indisponível
- **Backtest Deep Diagnostic**: Validação retrospectiva com enriquecimento completo
- **Deploy Oracle Cloud VPS Free Tier**: Systemd + Cron + Telegram

---

## 🚀 Quick Start (VPS Oracle Free Tier)

```bash
# 1. Clone repo
git clone <this-repo> ~/quotex-predictor
cd ~/quotex-predictor

# 2. Setup Python
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install pyquotex  # ou: pip install git+https://github.com/.../pyquotex.git

# 3. Configure credentials
cp config/.env.example scripts/.env
# Edite scripts/.env com suas credenciais

# 4. Test predictor
./scripts/run_predictor.sh --asset EURUSD_otc --fallback GBPUSD_otc,EURCAD_otc

# 5. Install systemd service (produção)
sudo cp systemd/quotex-predictor.service /etc/systemd/system/
sudo cp systemd/quotex-backtest.service /etc/systemd/system/
sudo cp systemd/quotex-backtest.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now quotex-predictor.service
sudo systemctl enable --now quotex-backtest.timer

# 6. Dashboard via SSH Tunnel
ssh -L 8080:localhost:8080 trader@<VPS_IP>
# Abra http://localhost:8080/dashboard.html
```

---

## 📁 Estrutura do Repositório

```
quotex-predictor/
├── skill/                    # Skill Hermes (source of truth)
│   ├── SKILL.md             # Documentação completa
│   └── scripts/             # Scripts Python/Shell
│       ├── predictor.py              # Core predictor loop
│       ├── backtest_predictor.py     # Deep diagnostic backtest
│       ├── run_predictor.sh          # Launcher foreground
│       ├── run_predictor_daemon.sh   # Daemon 24/7 com auto-restart
│       ├── run_backtest.sh           # Launcher backtest
│       ├── dashboard.html/.css/.js   # Web dashboard
│       └── ...
├── scripts/                  # Scripts de deploy/utilitários
│   ├── daily_backtest.sh       # Backtest diário + Telegram
│   ├── backup_predictor.sh     # Backup diário
│   └── install.sh              # Instalação automatizada
├── systemd/                    # Systemd services
│   ├── quotex-predictor.service
│   ├── quotex-backtest.service
│   └── quotex-backtest.timer
├── config/                     # Config templates
│   ├── .env.example
│   └── hermes_config.yaml
├── analysis/                   # Análise de resultados
│   └── analyze_backtest.py     # Diagnóstico automático de ajustes
├── docs/                       # Documentação extra
│   ├── ARCHITECTURE.md
│   ├── BACKTEST_METHODOLOGY.md
│   ├── FALLBACK_SYSTEM.md
│   ├── ORACLE_DEPLOYMENT.md
│   ├── DAILY_BACKTEST_TELEGRAM.md
│   └── IMPROVEMENT_GUIDE.md
└── install.sh                  # Instalação one-shot
```

---

## 🔧 Componentes Principais

| Componente | Arquivo | Função |
|------------|---------|--------|
| **Predictor Core** | `scripts/predictor.py` | Loop M1 sincronizado, MTF, dynamic expiry |
| **Daemon 24/7** | `scripts/run_predictor_daemon.sh` | Auto-restart, health check, grace period |
| **Backtest Deep** | `scripts/backtest_predictor.py` | Validação retrospectiva + enriquecimento |
| **Dashboard** | `scripts/dashboard.html` | Web UI tempo real (porta 8080) |
| **Fallback System** | `predictor.py` | Auto-switch assets + auto-return |
| **Daily Backtest** | `scripts/daily_backtest.sh` | Cron 21h + relatório Telegram |

---

## 📊 Fluxo de Dados

```
┌─────────────┐     ┌──────────────────┐     ┌─────────────────┐
│  Quotex API │────▶│  Predictor Daemon │────▶│ prediction_     │
│  (WebSocket)│     │  (M1 sync + MTF)  │     │ history.jsonl   │
└─────────────┘     └──────────────────┘     └────────┬────────┘
                                                      │
                              21:00 Cron              ▼
┌─────────────┐     ┌──────────────────┐     ┌─────────────────┐
│  Telegram   │◀────│  Backtest Engine  │◀────│ prediction_     │
│  Report     │     │  (Deep Diagnostic)│     │ history.jsonl   │
└─────────────┘     └──────────────────┘     └─────────────────┘
```

---

## 📖 Documentação

| Documento | Descrição |
|-----------|-----------|
| [SKILL.md](skill/SKILL.md) | Documentação completa da skill |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Arquitetura do sistema |
| [BACKTEST_METHODOLOGY.md](docs/BACKTEST_METHODOLOGY.md) | Metodologia do backtest |
| [FALLBACK_SYSTEM.md](docs/FALLBACK_SYSTEM.md) | Sistema de fallback de assets |
| [ORACLE_DEPLOYMENT.md](docs/ORACLE_DEPLOYMENT.md) | Deploy Oracle Cloud Free Tier |
| [DAILY_BACKTEST_TELEGRAM.md](docs/DAILY_BACKTEST_TELEGRAM.md) | Cron 21h + Telegram |
| [IMPROVEMENT_GUIDE.md](docs/IMPROVEMENT_GUIDE.md) | Guia de ajustes pós-backtest |

---

## ⚙️ Configuração Rápida

### Credenciais (`.env`)
```bash
QUOTEX_EMAIL=seu@email.com
QUOTEX_PASSWORD=sua_senha
```

### Assets Suportados
- `EURUSD_otc` (padrão)
- `GBPUSD_otc`
- `EURCAD_otc`
- `BRLUSD_otc`
- `NZDJPY_otc`

### Fallback Config
```bash
# Passa lista separada por vírgula
--fallback GBPUSD_otc,EURCAD_otc,BRLUSD_otc
```

---

## 📅 Cron Jobs (Hermes)

```bash
# Backtest diário às 21h + Telegram
hermes cronjob create \
  --name daily-backtest-21h \
  --schedule "0 21 * * *" \
  --script daily_backtest.sh
```

---

## 🔗 Links Úteis

- [Oracle Cloud Free Tier](https://www.oracle.com/cloud/free/) - VM ARM 4 OCPU / 24GB RAM
- [pyquotex GitHub](https://github.com/...) - Biblioteca Python
- [Hermes Agent](https://github.com/nousresearch/hermes-agent) - Agente autônomo

---

## ⚠️ Disclaimer

**Este sistema é para análise e paper trading apenas.** Não executa trades automaticamente. Use por sua conta e risco. Opções binárias envolvem risco substancial de perda.