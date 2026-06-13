#!/usr/bin/env python3
"""
M1 Candle-Open Predictor — Análise no EXATO momento em que a vela M1 abre.
Uso: python3 predictor.py --asset EURUSD_otc
Dashboard: python3 -m http.server 8080  (abra http://localhost:8080/dashboard.html)
"""

import asyncio
import json
import os
import sys
import time
import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional, Tuple, List

# Ensure pyquotex is importable (installed in user site-packages)
sys.path.insert(0, '/home/falazion/.hermes/profiles/trader/home/.local/lib/python3.12/site-packages')

# Adiciona o diretório da skill ao path para importar funções de análise
SKILL_DIR = Path(__file__).parent
sys.path.insert(0, str(SKILL_DIR))

from quotex import (
    get_price_history,
    analyze_multi_timeframe_trend,
    calculate_confidence,
    find_key_levels,
    calculate_volatility,
    get_trading_session_multiplier,
    calculate_optimal_expiry,
    check_no_trade_zone,
    calculate_ema200,
    calculate_vwap_approx,
    calculate_atr,
)
from pyquotex.stable_api import Quotex

# ─── Fallback Asset Handling ───
FALLBACK_CHECK_INTERVAL = 10  # check asset health every N candles

async def is_asset_tradable(client: Quotex, asset: str) -> Tuple[bool, str]:
    """
    Verifica se asset está disponível para trading.
    Returns (is_tradable, reason)
    """
    try:
        # 1. Verifica se está na lista de instruments
        instruments = getattr(client.api, 'instruments', None)
        if instruments:
            asset_info = next((a for a in instruments if a[1] == asset), None)
            if not asset_info:
                return False, "not_in_instruments_list"
            if not asset_info[14]:  # open_status
                return False, "closed_by_broker"
            if asset_info[5] <= 0:  # payout
                return False, f"zero_payout ({asset_info[5]}%)"
        
        # 2. Tenta buscar 1 vela M1 (leve)
        candles = await client.get_historical_candles(
            asset=asset,
            amount_of_seconds=120,  # 2 min apenas
            period=60,
            max_workers=1,
            timeout=10
        )
        if not candles or len(candles) == 0:
            return False, "no_candles_returned"
        
        return True, "ok"
        
    except Exception as e:
        return False, f"api_error: {type(e).__name__}"


def parse_fallback_list(fallback_str: Optional[str]) -> List[str]:
    """Parse comma-separated fallback string into list"""
    if not fallback_str:
        return []
    return [a.strip() for a in fallback_str.split(",") if a.strip()]


PREDICTION_FILE = SKILL_DIR / "prediction.json"
HISTORY_FILE = SKILL_DIR / "prediction_history.jsonl"


def atomic_write_json(path: Path, data: dict):
    """Escrita atômica para evitar leituras parciais pelo dashboard."""
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    tmp.replace(path)


def append_history(record: dict):
    """Append em JSONL para histórico persistente."""
    with open(HISTORY_FILE, "a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def wait_for_next_m1_open() -> tuple:
    """
    Calcula segundos até o próximo abertura de vela M1 (segundo 00).
    Retorna (sleep_secs, candle_open_ts).
    """
    now = datetime.now(timezone.utc)
    next_minute = (now.replace(second=0, microsecond=0).timestamp()) + 60
    sleep_secs = next_minute - now.timestamp()
    if sleep_secs <= 0:
        sleep_secs = 60
    return sleep_secs, next_minute


async def run_analysis_for_asset(client: Quotex, asset: str, streak_tracker=None) -> Dict[str, Any]:
    """
    Executa análise completa MTF para um asset específico.
    Usa as mesmas funções do quotex.py (get_automatic_direction + calculate_confidence).
    """
    try:
        # 1. Pega preço atual (realtime ou último close)
        realtime_price_data = await client.get_realtime_price(asset)
        if realtime_price_data and len(realtime_price_data) > 0:
            latest = realtime_price_data[-1]
            current_price = latest.get('price') or latest.get('close') or latest.get('c')
        else:
            current_price = None

        if current_price is None:
            candles_for_price = await get_price_history(client, asset, count=10, timeout=60)
            if candles_for_price and len(candles_for_price) > 0:
                current_price = candles_for_price[-1].get('close', 0)
            else:
                raise RuntimeError("Could not get price from any source")

        # 2. Análise MTF (multi-timeframe)
        mtf_analysis = await analyze_multi_timeframe_trend(client, asset, current_price)

        # 3. Análise de tendência M1 (para compatibilidade/key_levels)
        candles = await get_price_history(client, asset, count=50, timeout=60)
        from quotex import analyze_trend
        trend = await analyze_trend(candles, current_price)

        # 4. Key levels
        key_levels = await find_key_levels(candles, current_price)

        # 5. Volatilidade
        volatility = await calculate_volatility(candles)

        # 6. Calcula confidence para ambas direções
        call_confidence = await calculate_confidence(
            "CALL", trend, key_levels, volatility, current_price, asset, mtf_analysis=mtf_analysis
        )
        put_confidence = await calculate_confidence(
            "PUT", trend, key_levels, volatility, current_price, asset, mtf_analysis=mtf_analysis
        )

        # 7. Seleciona melhor direção
        if call_confidence['score'] >= put_confidence['score']:
            best_direction = "CALL"
            best_confidence = call_confidence
        else:
            best_direction = "PUT"
            best_confidence = put_confidence

        # 8. Sessão multiplier
        session_mult = get_trading_session_multiplier(asset)

        # 9. Dynamic expiry (Phase 3) - usar M1 candles para cálculo preciso
        dynamic_expiry = 60  # default
        no_trade_zone = False
        seconds_into = 0
        seconds_remain = 60
        
        # Calcula no-trade zone (últimos 15s da vela M1)
        is_no_trade, seconds_into, seconds_remain = check_no_trade_zone()
        no_trade_zone = is_no_trade
        
        # Se tem MTF e velas, tenta calcular expiry dinâmico usando M1 candles
        try:
            # Busca mais candles M1 para cálculo preciso do expiry
            m1_candles = await get_price_history(client, asset, count=200, period=60, timeout=60)
            if m1_candles and len(m1_candles) >= 50:
                dynamic_expiry = calculate_optimal_expiry(
                    current_price=current_price,
                    direction=best_direction,
                    candles=m1_candles,
                    key_levels=key_levels,
                    duration_requested=60
                )
        except Exception as e:
            # Se falhar, mantém o expiry padrão
            pass

        return {
            "asset": asset,
            "direction": best_direction,
            "confidence": best_confidence,
            "call_confidence": call_confidence,
            "put_confidence": put_confidence,
            "trend": trend,
            "mtf_analysis": mtf_analysis,
            "key_levels": key_levels,
            "volatility": volatility,
            "current_price": current_price,
            "session_multiplier": session_mult,
            "dynamic_expiry_sec": dynamic_expiry,
            "no_trade_zone": no_trade_zone,
            "seconds_into_candle": seconds_into,
            "seconds_remaining": seconds_remain,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "error": None,
        }

    except Exception as e:
        return {
            "asset": asset,
            "direction": "UNKNOWN",
            "confidence": {"score": 0, "recommendation": "SKIP", "trend_aligned": False},
            "error": str(e),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }


def format_prediction_for_dashboard(analysis: Dict[str, Any], candle_open_ts: int) -> Dict[str, Any]:
    """Normaliza saída para o dashboard consumir."""
    conf = analysis.get("confidence", {})
    mtf = analysis.get("mtf_analysis", {})
    trend = analysis.get("trend", {})
    key_levels = analysis.get("key_levels", {})
    volatility = analysis.get("volatility", {})

    return {
        "asset": analysis.get("asset", "UNKNOWN"),
        "direction": analysis.get("direction", "UNKNOWN").upper(),
        "confidence_score": round(conf.get("score", 0), 2),
        "confidence_label": conf.get("recommendation", "SKIP"),
        "trend_aligned": conf.get("trend_aligned", False),
        "mtf_score": round(mtf.get("score", 0), 2),
        "mtf_alignment": mtf.get("alignment", "unknown"),
        "htf_bias": mtf.get("htf_bias", "unknown"),
        "ltf_aligned": mtf.get("ltf_aligned", False),
        "adx": round(trend.get("adx", 0), 1),
        "momentum_pct": round(trend.get("momentum", 0), 4),
        "volatility_pct": round(volatility.get("range_pct", 0), 4),
        "is_high_volatility": volatility.get("is_high_volatility", False),
        "near_key_level": key_levels.get("near_level", False),
        "nearest_support": round(key_levels.get("nearest_support", 0), 5),
        "nearest_resistance": round(key_levels.get("nearest_resistance", 0), 5),
        "session_multiplier": round(analysis.get("session_multiplier", 1.0), 2),
        "dynamic_expiry_sec": analysis.get("dynamic_expiry_sec", 60),
        "no_trade_zone": analysis.get("no_trade_zone", False),
        "seconds_into_candle": analysis.get("seconds_into_candle", 0),
        "seconds_remaining": analysis.get("seconds_remaining", 60),
        "current_price": round(analysis.get("current_price", 0), 5),
        "candle_open_ts": candle_open_ts,
        "candle_open_utc": datetime.fromtimestamp(candle_open_ts, tz=timezone.utc).strftime("%H:%M:%S UTC"),
        "analysis_utc": datetime.now(timezone.utc).strftime("%H:%M:%S.%f UTC")[:-3],
        "raw": analysis,
    }


async def predictor_loop(asset: str, email: str, password: str, fallback_list: List[str] = None):
    """Loop principal: sincroniza com vela M1, analisa, escreve prediction.json."""
    if fallback_list is None:
        fallback_list = []
    
    primary_asset = asset
    current_asset = asset
    using_fallback = False
    candle_count = 0
    
    print(f"[Predictor] Iniciando para {asset} — sincronizando com velas M1...")
    if fallback_list:
        print(f"[Predictor] Fallbacks configurados: {', '.join(fallback_list)}")
    print(f"[Predictor] Dashboard: python3 -m http.server 8080  ->  http://localhost:8080/dashboard.html")

    client = Quotex(email=email, password=password)
    check, msg = await client.connect()
    if not check:
        print(f"[Predictor] ERRO: Falha ao conectar na Quotex: {msg}")
        return

    print("[Predictor] Conectado. Aguardando próxima vela M1...")

    # Streak tracker opcional (para session multiplier adaptativo)
    try:
        from quotex import StreakTracker
        tracker = StreakTracker("trading_logs.json")
    except Exception:
        tracker = None

    async def try_switch_asset() -> bool:
        """Tenta trocar para um asset disponível. Returns True se trocou."""
        nonlocal current_asset, using_fallback
        
        # Se estamos em fallback, tenta voltar ao principal primeiro
        if using_fallback and current_asset != primary_asset:
            print(f"[Predictor] Verificando se asset principal {primary_asset} voltou...")
            is_ok, reason = await is_asset_tradable(client, primary_asset)
            if is_ok:
                print(f"[Predictor] ✅ Asset principal {primary_asset} disponível novamente → voltando")
                current_asset = primary_asset
                using_fallback = False
                return True
        
        # Tenta fallbacks em ordem
        for fb in fallback_list:
            if fb == current_asset:
                continue
            print(f"[Predictor] Testando fallback: {fb}...")
            is_ok, reason = await is_asset_tradable(client, fb)
            if is_ok:
                print(f"[Predictor] 🔄 Switch: {current_asset} → {fb} (reason: {reason})")
                current_asset = fb
                using_fallback = True
                return True
            else:
                print(f"[Predictor] Fallback {fb} indisponível: {reason}")
        
        return False

    try:
        while True:
            candle_count += 1
            
            # Health check periódico (a cada FALLBACK_CHECK_INTERVAL velas)
            if candle_count % FALLBACK_CHECK_INTERVAL == 0:
                is_ok, reason = await is_asset_tradable(client, current_asset)
                if not is_ok:
                    print(f"[Predictor] ⚠️ Asset {current_asset} indisponível: {reason}")
                    switched = await try_switch_asset()
                    if not switched:
                        print(f"[Predictor] ❌ NENHUM asset disponível! Aguardando 60s...")
                        await asyncio.sleep(60)
                        continue
                    # Asset trocado, continua com novo asset
            
            # 1. Sincroniza com abertura da próxima vela M1
            sleep_secs, candle_open_ts = wait_for_next_m1_open()
            PRECOMPUTE_OFFSET = 15.0  # seconds before candle open to precompute analysis
            
            if sleep_secs > PRECOMPUTE_OFFSET:
                # Sleep until precompute point
                await asyncio.sleep(sleep_secs - PRECOMPUTE_OFFSET)
                # Compute analysis based on data up to now (just before candle open)
                analysis = await run_analysis_for_asset(client, current_asset, tracker)
                prediction = format_prediction_for_dashboard(analysis, int(candle_open_ts))
                atomic_write_json(PREDICTION_FILE, prediction)
                append_history(prediction)
                # Log that we have precomputed
                direction = prediction["direction"]
                score = prediction["confidence_score"]
                label = prediction["confidence_label"]
                expiry = prediction["dynamic_expiry_sec"]
                price = prediction["current_price"]
                ntz = " ⚠️ NO-TRADE-ZONE" if prediction["no_trade_zone"] else ""
                mtf_align = prediction["mtf_alignment"]
                htf = prediction["htf_bias"]
                fb_tag = " 🔄 FALLBACK" if using_fallback else ""
                print(f"[Predictor] {prediction['candle_open_utc']} | {current_asset} @ {price} | {direction} | Conf: {score} ({label}) | Expiry: {expiry}s | MTF: {mtf_align} HTF: {htf}{ntz}{fb_tag} (precomputed)")
                # Now wait for the remaining offset to reach candle open
                await asyncio.sleep(PRECOMPUTE_OFFSET)
            else:
                # Not enough time, just wait for candle open then compute (fallback)
                await asyncio.sleep(sleep_secs)
                # Small delay for feed stabilization
                await asyncio.sleep(0.1)
                # 3. Executa análise
                print(f"[Predictor] Analisando {current_asset} na abertura da vela...")
                analysis = await run_analysis_for_asset(client, current_asset, tracker)
                # 4. Formata e enriquece
                prediction = format_prediction_for_dashboard(analysis, int(candle_open_ts))
                # 5. Escreve prediction.json (atômico)
                atomic_write_json(PREDICTION_FILE, prediction)
                # 6. Append no histórico
                append_history(prediction)
                # 7. Log no terminal
                direction = prediction["direction"]
                score = prediction["confidence_score"]
                label = prediction["confidence_label"]
                expiry = prediction["dynamic_expiry_sec"]
                price = prediction["current_price"]
                ntz = " ⚠️ NO-TRADE-ZONE" if prediction["no_trade_zone"] else ""
                mtf_align = prediction["mtf_alignment"]
                htf = prediction["htf_bias"]
                fb_tag = " 🔄 FALLBACK" if using_fallback else ""
                print(f"[Predictor] {prediction['candle_open_utc']} | {current_asset} @ {price} | {direction} | Conf: {score} ({label}) | Expiry: {expiry}s | MTF: {mtf_align} HTF: {htf}{ntz}{fb_tag}")

    except KeyboardInterrupt:
        print("\n[Predictor] Encerrado pelo usuário")
    except Exception as e:
        print(f"[Predictor] ERRO no loop: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await client.close()


def main():
    parser = argparse.ArgumentParser(description="M1 Candle-Open Predictor para Quotex")
    parser.add_argument("--asset", required=True, help="Asset para analisar (ex: EURUSD_otc, BRLUSD_otc, GBPUSD_otc)")
    parser.add_argument("--fallback", type=str, help="Assets fallback separados por vírgula (ex: GBPUSD_otc,EURCAD_otc,BRLUSD_otc)")
    parser.add_argument("--email", default=os.getenv("QUOTEX_EMAIL", "spectremayfair@gmail.com"), help="Email Quotex")
    parser.add_argument("--password", default=os.getenv("QUOTEX_PASSWORD", "#9809630632"), help="Senha Quotex")
    args = parser.parse_args()

    fallback_list = parse_fallback_list(args.fallback)
    asyncio.run(predictor_loop(args.asset, args.email, args.password, fallback_list))


if __name__ == "__main__":
    main()