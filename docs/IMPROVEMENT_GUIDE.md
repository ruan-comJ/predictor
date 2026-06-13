# Improvement Guide - Pós-Backtest Adjustments

## Overview

Após rodar o backtest deep, use este guia para identificar o que ajustar e aumentar a assertividade (win rate).

---

## Priority 1: Regime Filter (`backtest_by_regime.csv`)

```csv
regime,session,hour,total,wins,losses,win_rate_pct
trend_bullish,london_ny_overlap,14,45,35,10,77.8
trend_bearish,london,13,19,12,7,63.2
range,asian_offhours,3,120,55,65,45.8
high_vol,ny,15,30,12,18,40.0
```

### Action Table

| Regime | WR | Action | Code |
|--------|-----|--------|------|
| `trend_bullish/bearish` + overlap | > 65% | **KEEP** | Sweet spot |
| `trend_bullish/bearish` + single session | 55-65% | **KEEP** | Acceptable |
| `range` | < 50% | **SKIP** | `regime != "range"` |
| `high_vol` | < 50% | **SKIP** | `volatility_pct < 0.5%` |
| `unknown` | < 50% | **SKIP** | `regime != "unknown"` |

### Implementation

```python
# Em apply_user_filters() ou predictor_loop()

if enriched.market_context.get("regime") in ["range", "high_vol", "unknown"]:
    return False, [f"bad_regime:{regime}"]
```

---

## Priority 2: Expiry Target Quality (`backtest_by_expiry_target.csv`)

```csv
expiry_target_type,total,wins,losses,win_rate_pct
resistance,80,55,25,68.8
support,75,48,27,64.0
round_number,40,22,18,55.0
vwap,25,12,13,48.0
ema200,15,6,9,40.0
```

### Action Table

| Target Type | WR | Action | Fix |
|-------------|-----|--------|-----|
| `resistance`/`support` | > 65% | **BOOST** | Prioritize S/R |
| `round_number` | 55% | **KEEP** | Psychological levels work |
| `vwap` | < 50% | **DEMOTE** | Reduce weight |
| `ema200` | < 50% | **REMOVE** | Remove from targets |

### Implementation

```python
# Em find_next_structural_level()

# Pesos atuais → ajustados
TARGET_WEIGHTS = {
    "support": 1.0,      # AUMENTAR
    "resistance": 1.0,   # AUMENTAR
    "round_number": 0.7, # MANTER
    "vwap": 0.3,         # REDUZIR
    "ema200": 0.1,       # QUASE REMOVER
    "recent_high": 0.5,
    "recent_low": 0.5,
}
```

---

## Priority 3: Confidence Threshold (`backtest_summary.csv`)

```python
# Análise por faixas
confidence_bins = {
    "9-10": {"wins": 12, "losses": 2, "wr": 85.7%},
    "7-8":  {"wins": 35, "losses": 18, "wr": 66.0%},
    "5-6":  {"wins": 40, "losses": 40, "wr": 50.0%},
    "1-4":  {"wins": 5, "losses": 20, "wr": 20.0%},
}
```

### Decision Matrix

| Se `5-6` WR < 55% | → **Aumente min_confidence para 7** |
| Se `7-8` WR > 65% | → **Zone ideal, mantenha threshold 7** |
| Se `9-10` WR > 80% | → **Pode aumentar position size** |

### Implementation

```bash
# No launcher
./run_predictor_daemon.sh EURUSD_otc --fallback ...  # predictor usa 5 default
# Ou ajusta no predictor.py:
MIN_CONFIDENCE = 7  # ou 6.5
```

---

## Priority 4: Failure Analysis (`backtest_failures.jsonl`)

```bash
# Top 10 piores LOSS
cat backtest_failures.jsonl | jq -s 'sort_by(.backtest_result.pips) | .[0:10]' | jq '.[] | {asset, direction, confidence, mtf_alignment, htf_bias, regime, pips, expiry_target_type}'
```

### Common Failure Patterns

| Pattern | Cause | Fix |
|---------|-------|-----|
| `htf_bias` contra direção | Contra-tendência forte | Filtro: `htf_bias == direction` |
| `expiry_target: ema200` | Alvo errado | Priorize S/R |
| `session: asian_offhours` | Liquidez baixa | Skip asiática |
| `spread > 3 pips` | Custo alto | Filtro spread ≤ 2.5 |
| `mtf: sideways` | Sem direção | Exija `mtf != "sideways"` |
| `adaptive_threshold > conf` | Threshold subiu | Respeite threshold |

### Quick Filters to Add

```python
def should_skip_signal(enriched):
    reasons = []
    
    # 1. Regime
    if enriched.market_context.get("regime") in ["range", "high_vol"]:
        reasons.append("bad_regime")
    
    # 2. HTF Alignment
    if enriched.htf_bias not in ["SIDEWAYS"] and enriched.direction != enriched.htf_bias:
        reasons.append("htf_against")
    
    # 3. Expiry Target Quality
    et = enriched.expiry_target or {}
    if et.get("type") in ["ema200", "vwap"]:
        reasons.append("weak_target")
    
    # 4. Session
    if enriched.market_context.get("session") in ["asian_offhours"]:
        reasons.append("bad_session")
    
    # 5. Spread
    if enriched.market_context.get("spread_estimate_pips", 0) > 2.5:
        reasons.append("high_spread")
    
    # 6. MTF
    if enriched.mtf_alignment not in ["full", "partial"]:
        reasons.append("mtf_bad")
    
    # 7. Adaptive Threshold
    if enriched.market_context.get("adaptive_threshold", 7) > enriched.confidence_score:
        reasons.append("below_adaptive_threshold")
    
    return len(reasons) == 0, reasons
```

---

## Priority 5: Risk Management (Live Trading)

```python
# Em quotex-trader / run_automated_trading()

DAILY_MAX_LOSSES = 3
CONSECUTIVE_LOSS_LIMIT = 2
COOLDOWN_BARS = 2  # pula 2 velas após loss

consecutive_losses = 0
daily_losses = 0

for signal in signals:
    if daily_losses >= DAILY_MAX_LOSSES:
        break  # Para o dia
    
    if consecutive_losses >= CONSECUTIVE_LOSS_LIMIT:
        await asyncio.sleep(COOLDOWN_BARS * 60)
        consecutive_losses = 0
        continue
    
    # ... executa trade ...
    
    if result == "LOSS":
        daily_losses += 1
        consecutive_losses += 1
    else:
        consecutive_losses = 0
```

---

## Weekly Improvement Cycle

```
SEGUNDA (Baseline)
├── Roda paper 24/7
├── Backtest 21h → CSVs
└── Documenta: WR, regimes, targets, failures

TERÇA-QUARTA (Analysis)
├── Lê CSVs + failures
├── Identifica top 3 problemas
├── Cria PR com ajustes
└── Deploy na VPS

QUINTA-SEXTA (Validation)
├── Paper trading com novos filtros
├── Backtest diário compara semana anterior
└── Meta: WR filtrado +5% vs baseline

SÁBADO (Review)
├── Semana completa: 100+ trades filtrados?
├── Max DD < 4?
├── Profit Factor > 1.5?
├── Se SIM → Ready para quotex-trader Demo
└── Se NÃO → Repete ciclo
```

---

## Tracking Template

| Semana | WR Filtrado | Trades Filtrados | Max DD | Profit Factor | Top Regime | Top Target | Ações |
|--------|-------------|------------------|--------|---------------|------------|------------|-------|
| 1 | 52% | 67 | 5 | 1.2 | trend_bullish | resistance | Baseline |
| 2 | 58% | 71 | 4 | 1.4 | trend_bullish | resistance | +skip range |
| 3 | 63% | 69 | 3 | 1.6 | trend_bearish | support | +skip ema200 |
| 4 | 66% | 58 | 2 | 1.8 | trend_bullish | resistance | +threshold 7 |

---

## Decision Checklist

Antes de ir para Live:

- [ ] WR filtrado > 55% em 4 semanas consecutivas
- [ ] Max DD ≤ 3
- [ ] Profit Factor ≥ 1.5
- [ ] ≥ 50 trades filtrados/semana
- [ ] Drawdown recovery < 2 dias
- [ ] Backtest convergente (paper vs backtest)
- [ ] Demo quotex-trader 1 semana sem bugs

---

**Lembre-se**: Melhorar 1% por semana = 68% ao ano. Consistência > Home runs.