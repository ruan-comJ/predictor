# Fallback Asset System Design

## Overview

Sistema de failover automático para assets Quotex. Quando o asset principal fica indisponível (manutenção, payout=0, removido), o sistema troca automaticamente para o próximo fallback disponível e retorna quando o principal volta.

---

## Health Check (`is_asset_tradable`)

```python
async def is_asset_tradable(client: Quotex, asset: str) -> Tuple[bool, str]:
    """
    Returns (is_tradable, reason)
    """
    # 1. Instruments list check
    instruments = getattr(client.api, 'instruments', None)
    if instruments:
        asset_info = next((a for a in instruments if a[1] == asset), None)
        if not asset_info:
            return False, "not_in_instruments_list"
        if not asset_info[14]:  # open_status
            return False, "closed_by_broker"
        if asset_info[5] <= 0:  # payout
            return False, f"zero_payout ({asset_info[5]}%)"
    
    # 2. Candle availability (lightweight)
    candles = await client.get_historical_candles(
        asset=asset, amount_of_seconds=120, period=60,
        max_workers=1, timeout=10
    )
    if not candles or len(candles) == 0:
        return False, "no_candles_returned"
    
    return True, "ok"
```

**Checks performed:**
1. Asset existe na lista de instruments
2. `open_status == True` (broker não fechou)
3. `payout > 0` (não zerou payout)
4. Consegue buscar pelo menos 1 vela M1 (2 min)

---

## Switching Logic

```
PRIMARY ASSET (EURUSD_otc)
       │
       ▼
Health Check (cada 10 velas)
       │
       ├─ OK → Continua no principal
       │
       └─ FAIL → Try Switch
                    │
                    ├─ Fallback 1 (GBPUSD_otc) ── OK? ──▶ SWITCH ✓
                    │                              │
                    │                              └─ AUTO-RETURN quando principal volta
                    │
                    ├─ Fallback 2 (EURCAD_otc) ── OK? ──▶ SWITCH ✓
                    │
                    └─ Fallback 3 (BRLUSD_otc) ── OK? ──▶ SWITCH ✓
                                       │
                                       └─ TODOS FAIL → Aguarda 60s → Repete
```

---

## Auto-Return Logic

```python
async def try_switch_asset() -> bool:
    # 1. Se em fallback, tenta voltar ao principal PRIMEIRO
    if using_fallback and current_asset != primary_asset:
        is_ok, _ = await is_asset_tradable(client, primary_asset)
        if is_ok:
            current_asset = primary_asset
            using_fallback = False
            return True
    
    # 2. Tenta fallbacks em ordem
    for fb in fallback_list:
        if fb == current_asset: continue
        is_ok, reason = await is_asset_tradable(client, fb)
        if is_ok:
            current_asset = fb
            using_fallback = True
            return True
    
    return False  # Nenhum disponível
```

---

## Configuration

```bash
# CLI
./run_predictor_daemon.sh EURUSD_otc --fallback GBPUSD_otc,EURCAD_otc,BRLUSD_otc

# Environment (opcional)
FALLBACK_ASSETS=GBPUSD_otc,EURCAD_otc,BRLUSD_otc
FALLBACK_CHECK_INTERVAL=10  # velas entre health checks
```

### Fallback Candidates (OTC 24/7)

| Asset | Payout típico | Liquidez | Sessão ideal |
|-------|--------------|----------|--------------|
| EURUSD_otc | 82% | Alta | London/NY |
| GBPUSD_otc | 80% | Alta | London/NY |
| EURCAD_otc | 76% | Média | London/NY |
| BRLUSD_otc | 75% | Baixa | NY |
| NZDJPY_otc | 78% | Média | Ásia/Tokyo |

---

## Dashboard Indication

Quando usando fallback, dashboard mostra:
```
[Predictor] 14:30:00 UTC | GBPUSD_otc @ 1.2650 | PUT | Conf: 7.1 | Expiry: 87s | MTF: full HTF: UP 🔄 FALLBACK
```

Tag `🔄 FALLBACK` indica que não está no asset principal.

---

## Logging

```
[Predictor] ⚠️ Asset EURUSD_otc indisponível: zero_payout (0%)
[Predictor] Testando fallback: GBPUSD_otc...
[Predictor] 🔄 Switch: EURUSD_otc → GBPUSD_otc (reason: ok)
[Predictor] 14:30:00 UTC | GBPUSD_otc @ 1.2650 | PUT | Conf: 7.1 ... 🔄 FALLBACK

... 10 velas depois ...

[Predictor] Verificando se asset principal EURUSD_otc voltou...
[Predictor] ✅ Asset principal EURUSD_otc disponível novamente → voltando
[Predictor] 14:40:00 UTC | EURUSD_otc @ 1.0852 | CALL | Conf: 8.3 ...
```

---

## Edge Cases Handled

| Cenário | Comportamento |
|---------|---------------|
| Principal volta durante fallback | Auto-return imediato no próximo health check |
| Todos fallbacks indisponíveis | Aguarda 60s, repete health check |
| Fallback falha após switch | Próximo health check tenta próximo fallback |
| Rate limit durante check | Retry logic em `is_asset_tradable` (timeout 10s) |
| WebSocket disconnect | Daemon restart via systemd, mantém fallback state |

---

## Configuration Tuning

| Parâmetro | Default | Quando ajustar |
|-----------|---------|----------------|
| `FALLBACK_CHECK_INTERVAL` | 10 velas | Menor = detecta mais rápido, mais API calls |
| `HEALTH_CHECK_GRACE` | 180s | Maior se primeira vela demora para sincronizar |
| `HEALTH_CHECK_INTERVAL` | 30s | Menor = detecta crash mais rápido |

---

## Testing Fallback

```bash
# Simula asset indisponível (modifica instruments list ou payout)
# Ou usa asset inexistente como principal:
./run_predictor_daemon.sh INEXISTENTE_otc --fallback EURUSD_otc,GBPUSD_otc

# Logs esperados:
# [Predictor] ⚠️ Asset INEXISTENTE_otc indisponível: not_in_instruments_list
# [Predictor] Testando fallback: EURUSD_otc...
# [Predictor] 🔄 Switch: INEXISTENTE_otc → EURUSD_otc (reason: ok)
```