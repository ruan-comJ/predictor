#!/usr/bin/env python3
"""
Backtest Predictor - Deep Diagnostic Engine
Lê prediction_history.jsonl, busca velas M1 reais, enriquece com análise completa,
simula resultado (WIN/LOSS), gera relatórios e CSVs para Excel.

Uso:
    python3 backtest_predictor.py --asset EURUSD_otc --deep
    python3 backtest_predictor.py --asset EURUSD_otc --quick
    python3 backtest_predictor.py --asset EURUSD_otc --replay-date 2025-01-15
"""

import asyncio
import json
import os
import sys
import argparse
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, asdict
from collections import defaultdict
import math

# ─── Paths ───
SKILL_DIR = Path(__file__).parent
sys.path.insert(0, str(SKILL_DIR))

# Adiciona path do quotex-trader para importar quotex.py
QUOTEX_TRADER_DIR = Path("/home/falazion/.hermes/profiles/trader/skills/quotex-trader/scripts")
sys.path.insert(0, str(QUOTEX_TRADER_DIR))

# Ensure pyquotex is importable (installed in user site-packages)
sys.path.insert(0, '/home/falazion/.hermes/profiles/trader/home/.local/lib/python3.12/site-packages')

# ─── Imports da engine quotex ───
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
    find_next_structural_level,
    analyze_trend,
    StreakTracker,
    CONFIG,
)
from pyquotex.stable_api import Quotex

# ─── Arquivos ───
HISTORY_FILE = SKILL_DIR / "prediction_history.jsonl"
ENRICHED_FILE = SKILL_DIR / "backtest_enriched.jsonl"
SUMMARY_CSV = SKILL_DIR / "backtest_summary.csv"
FAILURES_FILE = SKILL_DIR / "backtest_failures.jsonl"
BY_REGIME_CSV = SKILL_DIR / "backtest_by_regime.csv"
BY_EXPIRY_TARGET_CSV = SKILL_DIR / "backtest_by_expiry_target.csv"


# ─── Data Classes ───
@dataclass
class EnrichedSignal:
    """Sinal original + enriquecimento completo + resultado backtest"""
    # Originais
    asset: str
    direction: str
    confidence_score: float
    confidence_label: str
    current_price: float
    candle_open_ts: int
    dynamic_expiry_sec: int
    mtf_alignment: str
    htf_bias: str
    ltf_aligned: bool
    adx: float
    momentum_pct: float
    volatility_pct: float
    near_key_level: bool
    nearest_support: float
    nearest_resistance: float
    session_multiplier: float
    no_trade_zone: bool
    analysis_utc: str
    
    # Calculados
    expiry_ts: int = 0
    
    # Enriquecimento MTF
    mtf_breakdown: Dict[str, Any] = None
    
    # Enriquecimento Expiry
    expiry_target: Dict[str, Any] = None
    
    # Enriquecimento Key Levels
    all_key_levels: Dict[str, Any] = None
    
    # Contexto mercado
    market_context: Dict[str, Any] = None
    
    # Backtest result
    backtest_result: Dict[str, Any] = None


@dataclass
class BacktestStats:
    """Estatísticas agregadas"""
    total_signals: int = 0
    filtered_signals: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float = 0.0
    filtered_win_rate: float = 0.0
    profit_factor: float = 0.0
    max_drawdown: int = 0
    max_consecutive_losses: int = 0
    avg_expiry_sec: float = 0.0


# ─── Helpers ───
def load_prediction_history(asset: Optional[str] = None, date_filter: Optional[str] = None) -> List[Dict]:
    """Carrega prediction_history.jsonl filtrando por asset/data"""
    signals = []
    if not HISTORY_FILE.exists():
        print(f"[Erro] {HISTORY_FILE} não encontrado. Rode o predictor primeiro.")
        return signals
    
    with open(HISTORY_FILE, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                sig = json.loads(line)
                if asset and sig.get("asset") != asset:
                    continue
                if date_filter:
                    sig_date = sig.get("analysis_utc", "").split()[0]  # "14:20:00.123 UTC" -> precisamos do candle_open_ts
                    # Usa candle_open_ts para data
                    sig_dt = datetime.fromtimestamp(sig.get("candle_open_ts", 0), tz=timezone.utc)
                    if sig_dt.strftime("%Y-%m-%d") != date_filter:
                        continue
                signals.append(sig)
            except json.JSONDecodeError:
                continue
    return signals


async def fetch_m1_candles_for_range(client: Quotex, asset: str, start_ts: int, end_ts: int) -> List[Dict]:
    """
    Busca velas M1 cobrindo [start_ts, end_ts] usando get_historical_candles.
    Retorna lista de velas M1 ordenadas por tempo.
    """
    # Calcula quantos segundos de história precisamos
    now_ts = int(datetime.now(timezone.utc).timestamp())
    # Se o range é no passado, usamos amount_of_seconds relativo a agora
    # get_historical_candles pega 'amount_of_seconds' antes de agora
    seconds_back = now_ts - start_ts
    if seconds_back <= 0:
        seconds_back = 86400  # fallback 24h
    
    # Adiciona margem de segurança
    seconds_back = min(seconds_back + 3600, 604800)  # max 7 dias
    
    print(f"[Backtest] Buscando velas M1 {asset}: {seconds_back}s atrás ({seconds_back/3600:.1f}h)")
    
    try:
        candles = await client.get_historical_candles(
            asset=asset,
            amount_of_seconds=seconds_back,
            period=60,
            max_workers=3,
            timeout=120
        )
        if candles:
            # Filtra apenas velas no nosso range
            filtered = [c for c in candles if start_ts <= c.get("time", 0) <= end_ts]
            filtered.sort(key=lambda x: x.get("time", 0))
            print(f"[Backtest] Got {len(candles)} total, {len(filtered)} no range [{start_ts}-{end_ts}]")
            return filtered
    except Exception as e:
        print(f"[Backtest] Erro buscando velas M1: {e}")
    return []


def find_candle_at_timestamp(candles: List[Dict], ts: int) -> Optional[Dict]:
    """Encontra a vela M1 que cobre o timestamp ts"""
    for c in candles:
        candle_time = c.get("time", 0)
        if candle_time <= ts < candle_time + 60:
            return c
    # Se não achou exato, pega a mais próxima anterior
    candidates = [c for c in candles if c.get("time", 0) <= ts]
    if candidates:
        return max(candidates, key=lambda x: x.get("time", 0))
    return None


async def fetch_tf_candles_for_range(
    client: Quotex, 
    asset: str, 
    start_ts: int, 
    end_ts: int, 
    period: int,
    max_history_seconds: int
) -> List[Dict]:
    """
    Busca velas de qualquer timeframe cobrindo [start_ts, end_ts].
    period: 60=M1, 300=M5, 900=M15, 3600=H1
    max_history_seconds: limite da API por timeframe (M1=86400, M5=86400, M15=172800, H1=604800)
    """
    now_ts = int(datetime.now(timezone.utc).timestamp())
    seconds_back = now_ts - start_ts
    if seconds_back <= 0:
        seconds_back = max_history_seconds
    
    seconds_back = min(seconds_back + 3600, max_history_seconds)
    
    period_name = {60: "M1", 300: "M5", 900: "M15", 3600: "H1"}.get(period, f"{period}s")
    print(f"[Backtest] Buscando velas {period_name} {asset}: {seconds_back}s atrás ({seconds_back/3600:.1f}h)")
    
    try:
        candles = await client.get_historical_candles(
            asset=asset,
            amount_of_seconds=seconds_back,
            period=period,
            max_workers=3,
            timeout=120
        )
        if candles:
            # Para M1, filtra pelo range exato (já que timestamps batem)
            # Para timeframes maiores, retorna tudo (seconds_back já cobre o período)
            # O filtro por sinal é feito depois em enrich_signal
            if period == 60:
                filtered = [c for c in candles if start_ts <= c.get("time", 0) <= end_ts]
            else:
                filtered = candles  # M5/M15/H1: retorna tudo, filtra por sinal depois
            
            filtered.sort(key=lambda x: x.get("time", 0))
            print(f"[Backtest] Got {len(candles)} total {period_name}, {len(filtered)} no range")
            return filtered
    except Exception as e:
        print(f"[Backtest] Erro buscando velas {period_name}: {e}")
    return []


def classify_market_regime(trends: Dict, volatility_pct: float, adx: float) -> str:
    """Classifica regime: trend_bullish, trend_bearish, range, high_vol, news"""
    if volatility_pct > 1.0:
        return "high_vol"
    if adx > 25:
        htf_bias = trends.get("htf_bias", "unknown")
        if htf_bias == "UP":
            return "trend_bullish"
        elif htf_bias == "DOWN":
            return "trend_bearish"
    if adx < 20:
        return "range"
    return "unknown"


def simulate_streak_tracker(trades: List[Dict], lookback: int = 20) -> Dict:
    """Simula StreakTracker para obter threshold adaptativo no momento de cada trade"""
    # trades = lista de dicts com 'result' (WIN/LOSS) em ordem cronológica
    # Retorna dict com streak, win_rate, suggested_multiplier, adaptive_threshold
    
    wins = sum(1 for t in trades if t.get("result") == "WIN")
    losses = sum(1 for t in trades if t.get("result") == "LOSS")
    total = len(trades)
    
    if total == 0:
        return {"streak": 0, "win_rate": 0.5, "suggested_multiplier": 1.0, "adaptive_threshold": 6}
    
    # Streak atual (consecutivos do final)
    streak = 0
    for t in reversed(trades):
        if t.get("result") == "WIN":
            if streak >= 0:
                streak += 1
            else:
                break
        else:
            if streak <= 0:
                streak -= 1
            else:
                break
    
    win_rate = wins / total if total > 0 else 0.5
    
    # Multiplier
    if streak >= 3:
        multiplier = 0.5
    elif streak <= -3:
        multiplier = 0.5
    elif win_rate > 0.6:
        multiplier = 1.2
    else:
        multiplier = 1.0
    
    # Adaptive threshold (baseado no quotex.py)
    recent_trades = trades[-lookback:] if len(trades) >= lookback else trades
    result_trades = [t for t in recent_trades if t.get("result") in ("WIN", "LOSS")]
    if result_trades:
        recent_wins = sum(1 for t in result_trades if t.get("result") == "WIN")
        recent_wr = recent_wins / len(result_trades)
        if recent_wr >= 0.6:
            adaptive_threshold = 6
        elif recent_wr >= 0.5:
            adaptive_threshold = 7
        else:
            adaptive_threshold = 8
    else:
        adaptive_threshold = 7
    
    return {
        "streak": streak,
        "win_rate": win_rate,
        "suggested_multiplier": multiplier,
        "adaptive_threshold": adaptive_threshold
    }


# ─── Deep Enrichment ───
async def enrich_signal(
    client: Quotex,
    signal: Dict,
    m1_candles: List[Dict],
    past_trades: List[Dict],
    deep: bool = True,
    m5_candles: List[Dict] = None,
    m15_candles: List[Dict] = None,
    h1_candles: List[Dict] = None
) -> EnrichedSignal:
    """
    Enriquece um sinal com toda análise profunda.
    Re-calcula MTF, key levels, expiry target, regime, etc no timestamp do sinal.
    """
    # ─── Campos originais ───
    asset = signal.get("asset", "")
    direction = signal.get("direction", "")
    confidence_score = signal.get("confidence_score", 0)
    confidence_label = signal.get("confidence_label", "")
    current_price = signal.get("current_price", 0)
    candle_open_ts = signal.get("candle_open_ts", 0)
    dynamic_expiry_sec = signal.get("dynamic_expiry_sec", 60)
    mtf_alignment = signal.get("mtf_alignment", "")
    htf_bias = signal.get("htf_bias", "")
    ltf_aligned = signal.get("ltf_aligned", False)
    adx = signal.get("adx", 0)
    momentum_pct = signal.get("momentum_pct", 0)
    volatility_pct = signal.get("volatility_pct", 0)
    near_key_level = signal.get("near_key_level", False)
    nearest_support = signal.get("nearest_support", 0)
    nearest_resistance = signal.get("nearest_resistance", 0)
    session_multiplier = signal.get("session_multiplier", 1.0)
    no_trade_zone = signal.get("no_trade_zone", False)
    analysis_utc = signal.get("analysis_utc", "")
    
    expiry_ts = candle_open_ts + dynamic_expiry_sec
    
    # ─── Cria objeto enriquecido ───
    enriched = EnrichedSignal(
        asset=asset,
        direction=direction,
        confidence_score=confidence_score,
        confidence_label=confidence_label,
        current_price=current_price,
        candle_open_ts=candle_open_ts,
        dynamic_expiry_sec=dynamic_expiry_sec,
        mtf_alignment=mtf_alignment,
        htf_bias=htf_bias,
        ltf_aligned=ltf_aligned,
        adx=adx,
        momentum_pct=momentum_pct,
        volatility_pct=volatility_pct,
        near_key_level=near_key_level,
        nearest_support=nearest_support,
        nearest_resistance=nearest_resistance,
        session_multiplier=session_multiplier,
        no_trade_zone=no_trade_zone,
        analysis_utc=analysis_utc,
        expiry_ts=expiry_ts,
    )
    
    if not deep:
        return enriched
    
    # ─── 1. MTF Breakdown (re-calcula no timestamp do sinal) ───
    try:
        # Usa candles em cache (buscados 1x no run_backtest) filtrados localmente
        mtf_breakdown = {}
        
        # M1 usa m1_candles (já filtrado localmente)
        m1_for_signal = [c for c in m1_candles if c.get("time", 0) <= candle_open_ts]
        if len(m1_for_signal) >= 50:
            trend = await analyze_trend(m1_for_signal, current_price)
            mtf_breakdown["M1"] = {
                "trend": trend.get("direction", "unknown"),
                "strength": round(trend.get("strength", 0), 1),
                "adx": round(trend.get("adx", 0), 1),
                "momentum": round(trend.get("momentum", 0), 4),
                "candles": len(m1_for_signal),
            }
        else:
            mtf_breakdown["M1"] = {"error": f"insufficient M1 candles ({len(m1_for_signal)})"}
        
        # M5 usa m5_candles (cache)
        if m5_candles:
            m5_for_signal = [c for c in m5_candles if c.get("time", 0) <= candle_open_ts]
            if len(m5_for_signal) >= 30:
                trend = await analyze_trend(m5_for_signal, current_price)
                mtf_breakdown["M5"] = {
                    "trend": trend.get("direction", "unknown"),
                    "strength": round(trend.get("strength", 0), 1),
                    "adx": round(trend.get("adx", 0), 1),
                    "momentum": round(trend.get("momentum", 0), 4),
                    "candles": len(m5_for_signal),
                }
            else:
                mtf_breakdown["M5"] = {"error": f"insufficient M5 candles after filter ({len(m5_for_signal)})"}
        else:
            mtf_breakdown["M5"] = {"error": "M5 cache not available"}
        
        # M15 usa m15_candles (cache)
        if m15_candles:
            m15_for_signal = [c for c in m15_candles if c.get("time", 0) <= candle_open_ts]
            if len(m15_for_signal) >= 20:
                trend = await analyze_trend(m15_for_signal, current_price)
                mtf_breakdown["M15"] = {
                    "trend": trend.get("direction", "unknown"),
                    "strength": round(trend.get("strength", 0), 1),
                    "adx": round(trend.get("adx", 0), 1),
                    "momentum": round(trend.get("momentum", 0), 4),
                    "candles": len(m15_for_signal),
                }
            else:
                mtf_breakdown["M15"] = {"error": f"insufficient M15 candles after filter ({len(m15_for_signal)})"}
        else:
            mtf_breakdown["M15"] = {"error": "M15 cache not available"}
        
        # H1 usa h1_candles (cache)
        if h1_candles:
            h1_for_signal = [c for c in h1_candles if c.get("time", 0) <= candle_open_ts]
            if len(h1_for_signal) >= 15:
                trend = await analyze_trend(h1_for_signal, current_price)
                mtf_breakdown["H1"] = {
                    "trend": trend.get("direction", "unknown"),
                    "strength": round(trend.get("strength", 0), 1),
                    "adx": round(trend.get("adx", 0), 1),
                    "momentum": round(trend.get("momentum", 0), 4),
                    "candles": len(h1_for_signal),
                }
            else:
                mtf_breakdown["H1"] = {"error": f"insufficient H1 candles after filter ({len(h1_for_signal)})"}
        else:
            mtf_breakdown["H1"] = {"error": "H1 cache not available"}
        
        enriched.mtf_breakdown = mtf_breakdown
    except Exception as e:
        enriched.mtf_breakdown = {"error": str(e)}
    
    # ─── 2. Key Levels completas ───
    try:
        # Usa as velas M1 já buscadas (filtradas até candle_open_ts)
        m1_for_levels = [c for c in m1_candles if c.get("time", 0) <= candle_open_ts]
        if len(m1_for_levels) >= 20:
            kl = await find_key_levels(m1_for_levels, current_price)
            # Adiciona níveis extras
            ema200 = calculate_ema200(m1_for_levels)
            vwap = calculate_vwap_approx(m1_for_levels)
            
            enriched.all_key_levels = {
                "nearest_support": round(kl.get("nearest_support", 0), 5),
                "nearest_resistance": round(kl.get("nearest_resistance", 0), 5),
                "near_level": kl.get("near_level", False),
                "recent_high": round(kl.get("recent_high", 0), 5),
                "recent_low": round(kl.get("recent_low", 0), 5),
                "ema200": round(ema200, 5) if ema200 else None,
                "vwap": round(vwap, 5) if vwap else None,
                "round_numbers": [
                    round(math.floor(current_price * 100) / 100, 5),
                    round(math.ceil(current_price * 100) / 100, 5),
                ],
            }
    except Exception as e:
        enriched.all_key_levels = {"error": str(e)}
    
    # ─── 3. Expiry Target (qual nível mirou) ───
    try:
        m1_for_expiry = [c for c in m1_candles if c.get("time", 0) <= candle_open_ts]
        if len(m1_for_expiry) >= 20:
            key_levels_for_expiry = enriched.all_key_levels or {}
            ema200 = key_levels_for_expiry.get("ema200")
            vwap = key_levels_for_expiry.get("vwap")
            
            target_price, level_name = find_next_structural_level(
                current_price, direction, m1_for_expiry, key_levels_for_expiry, ema200, vwap
            )
            
            if target_price:
                distance = abs(target_price - current_price)
                atr = calculate_atr(m1_for_expiry, period=14)
                candles_needed = distance / atr if atr > 0 else 0
                
                enriched.expiry_target = {
                    "type": level_name,
                    "level": round(target_price, 5),
                    "distance_pips": round(distance / current_price * 10000, 1),
                    "estimated_candles": round(candles_needed, 2),
                    "atr": round(atr, 5),
                }
    except Exception as e:
        enriched.expiry_target = {"error": str(e)}
    
    # ─── 4. Market Context ───
    try:
        # Payout (precisa do client - buscamos uma vez e cacheamos)
        # Por ora simulamos baseado no asset
        payout_map = {"EURUSD_otc": 82, "GBPUSD_otc": 80, "BRLUSD_otc": 75, "NZDJPY_otc": 78, "EURCAD_otc": 76}
        payout = payout_map.get(asset, 80)
        
        # Spread estimate da vela M1 no analysis_time (45s antes do open)
        analysis_ts = candle_open_ts - 15
        analysis_candle = find_candle_at_timestamp(m1_candles, analysis_ts)
        spread_pips = 0
        if analysis_candle:
            h = analysis_candle.get("high", 0)
            l = analysis_candle.get("low", 0)
            c = analysis_candle.get("close", 0)
            if c > 0:
                spread_pips = round((h - l) / c * 10000, 1)
        
        # Regime
        regime = classify_market_regime(
            {"htf_bias": htf_bias}, volatility_pct, adx
        )
        
        # Session
        session_dt = datetime.fromtimestamp(candle_open_ts, tz=timezone.utc)
        session_hour = session_dt.hour
        if 13 <= session_hour < 16:
            session_name = "london_ny_overlap"
        elif 8 <= session_hour < 16:
            session_name = "london"
        elif 13 <= session_hour < 21:
            session_name = "ny"
        else:
            session_name = "asian_offhours"
        
        # Streak simulation
        streak_info = simulate_streak_tracker(past_trades)
        
        enriched.market_context = {
            "regime": regime,
            "session": session_name,
            "session_hour": session_hour,
            "spread_estimate_pips": spread_pips,
            "payout_pct": payout,
            "adaptive_threshold": streak_info["adaptive_threshold"],
            "streak": streak_info["streak"],
            "win_rate": round(streak_info["win_rate"], 3),
            "suggested_multiplier": streak_info["suggested_multiplier"],
        }
    except Exception as e:
        enriched.market_context = {"error": str(e)}
    
    return enriched


# ─── Backtest Core ───
def determine_outcome(enriched: EnrichedSignal, m1_candles: List[Dict]) -> Dict:
    """Determina WIN/LOSS baseado no close real no expiry_ts"""
    expiry_candle = find_candle_at_timestamp(m1_candles, enriched.expiry_ts)
    if not expiry_candle:
        return {"outcome": "UNKNOWN", "close_at_expiry": None, "error": "No candle at expiry_ts"}
    
    close_at_expiry = expiry_candle.get("close", 0)
    entry_price = enriched.current_price
    direction = enriched.direction
    
    if direction == "CALL":
        outcome = "WIN" if close_at_expiry > entry_price else "LOSS"
        pips = round((close_at_expiry - entry_price) / entry_price * 10000, 1)
    else:  # PUT
        outcome = "WIN" if close_at_expiry < entry_price else "LOSS"
        pips = round((entry_price - close_at_expiry) / entry_price * 10000, 1)
    
    return {
        "outcome": outcome,
        "close_at_expiry": round(close_at_expiry, 5),
        "entry_price": round(entry_price, 5),
        "pips": pips,
        "expiry_candle_time": expiry_candle.get("time", 0),
    }


def apply_user_filters(enriched: EnrichedSignal, min_confidence: float = 5.0) -> Tuple[bool, List[str]]:
    """Aplica filtros do usuário (conf >= 5, MTF full/partial, no NTZ)"""
    reasons = []
    
    if enriched.confidence_score < min_confidence:
        reasons.append(f"confidence<{min_confidence}")
    
    if enriched.mtf_alignment not in ["full", "partial"]:
        reasons.append(f"mtf={enriched.mtf_alignment}")
    
    if enriched.no_trade_zone:
        reasons.append("no_trade_zone")
    
    # Filtros extras baseados no enriquecimento
    if enriched.market_context:
        ctx = enriched.market_context
        if ctx.get("payout_pct", 100) < 75:
            reasons.append("payout<75%")
        if ctx.get("spread_estimate_pips", 0) > 3:
            reasons.append("spread>3pips")
        if ctx.get("regime") == "high_vol":
            reasons.append("high_vol_regime")
        if ctx.get("adaptive_threshold", 7) > enriched.confidence_score:
            reasons.append(f"below_adaptive_threshold({ctx['adaptive_threshold']})")
    
    would_enter = len(reasons) == 0
    return would_enter, reasons


async def run_backtest(
    asset: str,
    deep: bool = True,
    min_confidence: float = 5.0,
    date_filter: Optional[str] = None,
    limit: Optional[int] = None
) -> Tuple[List[EnrichedSignal], BacktestStats]:
    """Executa backtest completo"""
    
    print(f"\n{'='*60}")
    print(f"BACKTEST {asset} | deep={deep} | min_conf={min_confidence}")
    if date_filter:
        print(f"Date filter: {date_filter}")
    if limit:
        print(f"Limit: {limit} sinais")
    print(f"{'='*60}\n")
    
    # 1. Carrega sinais
    signals = load_prediction_history(asset=asset, date_filter=date_filter)
    if not signals:
        print("Nenhum sinal encontrado.")
        return [], BacktestStats()
    
    # Aplica limit se especificado
    if limit and limit > 0:
        signals = signals[-limit:]  # Últimos N sinais
        print(f"[Backtest] Limitado a últimos {len(signals)} sinais")
    else:
        print(f"[Backtest] Carregados {len(signals)} sinais do prediction_history.jsonl")
    
    # 2. Conecta Quotex para buscar velas M1 e re-calcular MTF
    email = "spectremayfair@gmail.com"
    password = "#9809630632"
    
    client = Quotex(email=email, password=password)
    check, msg = await client.connect()
    if not check:
        print(f"[Erro] Falha ao conectar: {msg}")
        return [], BacktestStats()
    
    print("[Backtest] Conectado à Quotex")
    
    # 3. Determina range de timestamps para buscar velas
    timestamps = [s.get("candle_open_ts", 0) for s in signals]
    expiry_timestamps = [s.get("candle_open_ts", 0) + s.get("dynamic_expiry_sec", 60) for s in signals]
    min_ts = min(min(timestamps), min(expiry_timestamps)) - 3600  # 1h antes
    max_ts = max(max(timestamps), max(expiry_timestamps)) + 3600  # 1h depois
    
    # 4. Busca velas de todos timeframes necessários (1x cada)
    print(f"[Backtest] Buscando velas de {datetime.fromtimestamp(min_ts, tz=timezone.utc)} até {datetime.fromtimestamp(max_ts, tz=timezone.utc)}")
    
    # M1 (para outcome, key levels, expiry target)
    m1_candles = await fetch_m1_candles_for_range(client, asset, min_ts, max_ts)
    
    if not m1_candles:
        print("[Erro] Não conseguiu buscar velas M1")
        await client.close()
        return [], BacktestStats()
    
    print(f"[Backtest] Got {len(m1_candles)} velas M1")
    
    # M5, M15, H1 (para MTF breakdown no deep mode)
    m5_candles = []
    m15_candles = []
    h1_candles = []
    
    if deep:
        print("[Backtest] Buscando velas M5, M15, H1 para MTF breakdown (cache local)...")
        m5_candles = await fetch_tf_candles_for_range(client, asset, min_ts, max_ts, period=300, max_history_seconds=86400)
        m15_candles = await fetch_tf_candles_for_range(client, asset, min_ts, max_ts, period=900, max_history_seconds=172800)
        h1_candles = await fetch_tf_candles_for_range(client, asset, min_ts, max_ts, period=3600, max_history_seconds=604800)
        print(f"[Backtest] Cache MTF pronto: M5={len(m5_candles)}, M15={len(m15_candles)}, H1={len(h1_candles)}")
    
    # 5. Processa cada sinal
    enriched_signals = []
    past_trades = []  # Para simular streak tracker
    
    for i, signal in enumerate(signals):
        print(f"\r[Backtest] Processando {i+1}/{len(signals)}...", end="", flush=True)
        
        enriched = await enrich_signal(
            client, signal, m1_candles, past_trades, deep=deep,
            m5_candles=m5_candles, m15_candles=m15_candles, h1_candles=h1_candles
        )
        
        # Determina outcome
        outcome = determine_outcome(enriched, m1_candles)
        
        # Aplica filtros do usuário
        would_enter, filter_reasons = apply_user_filters(enriched, min_confidence)
        
        enriched.backtest_result = {
            **outcome,
            "would_enter": would_enter,
            "filter_reasons": filter_reasons,
        }
        
        # Se entrou, adiciona ao past_trades para streak simulation
        if would_enter and outcome.get("outcome") in ["WIN", "LOSS"]:
            past_trades.append({
                "result": outcome["outcome"],
                "asset": asset,
                "direction": enriched.direction,
                "timestamp": enriched.candle_open_ts,
            })
        
        enriched_signals.append(enriched)
    
    print(f"\n[Backtest] Processados {len(enriched_signals)} sinais")
    
    await client.close()
    
    # 6. Calcula estatísticas
    stats = calculate_stats(enriched_signals)
    
    return enriched_signals, stats


def calculate_stats(enriched_signals: List[EnrichedSignal]) -> BacktestStats:
    """Calcula estatísticas agregadas"""
    stats = BacktestStats()
    stats.total_signals = len(enriched_signals)
    
    all_outcomes = []
    filtered_outcomes = []
    consecutive_losses = 0
    max_consecutive = 0
    total_pips = 0
    wins_pips = 0
    losses_pips = 0
    
    for sig in enriched_signals:
        result = sig.backtest_result
        if not result:
            continue
        
        outcome = result.get("outcome")
        pips = result.get("pips", 0)
        would_enter = result.get("would_enter", False)
        
        if outcome in ["WIN", "LOSS"]:
            all_outcomes.append(outcome)
            total_pips += pips
            
            if outcome == "WIN":
                wins_pips += abs(pips)
                consecutive_losses = 0
            else:
                losses_pips += abs(pips)
                consecutive_losses += 1
                max_consecutive = max(max_consecutive, consecutive_losses)
            
            if would_enter:
                filtered_outcomes.append(outcome)
    
    # Win rates
    if all_outcomes:
        stats.wins = all_outcomes.count("WIN")
        stats.losses = all_outcomes.count("LOSS")
        stats.win_rate = round(stats.wins / len(all_outcomes) * 100, 1)
    
    if filtered_outcomes:
        stats.filtered_signals = len(filtered_outcomes)
        filtered_wins = filtered_outcomes.count("WIN")
        stats.filtered_win_rate = round(filtered_wins / len(filtered_outcomes) * 100, 1)
    
    # Profit factor
    if losses_pips > 0:
        stats.profit_factor = round(wins_pips / losses_pips, 2)
    elif wins_pips > 0:
        stats.profit_factor = 99.9
    
    stats.max_consecutive_losses = max_consecutive
    stats.max_drawdown = max_consecutive
    
    # Avg expiry
    if enriched_signals:
        stats.avg_expiry_sec = round(sum(s.dynamic_expiry_sec for s in enriched_signals) / len(enriched_signals), 0)
    
    return stats# ─── Reports & Output ───
def print_stats(stats: BacktestStats, asset: str):
    """Imprime estatísticas no terminal"""
    print(f"\n{'='*60}")
    print(f"RESULTADO BACKTEST - {asset}")
    print(f"{'='*60}")
    print(f"Total sinais:          {stats.total_signals}")
    print(f"Sinais filtrados:      {stats.filtered_signals}")
    print(f"Wins (todos):          {stats.wins}")
    print(f"Losses (todos):        {stats.losses}")
    print(f"Win Rate (todos):      {stats.win_rate}%")
    print(f"Win Rate (filtrados):  {stats.filtered_win_rate}%")
    print(f"Profit Factor:         {stats.profit_factor}")
    print(f"Max Drawdown:          {stats.max_drawdown}")
    print(f"Max Consecutive Losses: {stats.max_consecutive_losses}")
    print(f"Avg Expiry:            {stats.avg_expiry_sec}s")
    print(f"{'='*60}\n")


def write_enriched_jsonl(enriched_signals: List[EnrichedSignal]):
    """Escreve sinais enriquecidos completos"""
    with open(ENRICHED_FILE, "w") as f:
        for sig in enriched_signals:
            f.write(json.dumps(asdict(sig), ensure_ascii=False) + "\n")
    print(f"[Output] Enriquecido salvo em: {ENRICHED_FILE}")


def write_summary_csv(enriched_signals: List[EnrichedSignal]):
    """CSV resumido para Excel"""
    import csv
    
    fieldnames = [
        "asset", "direction", "confidence_score", "confidence_label",
        "current_price", "candle_open_ts", "dynamic_expiry_sec",
        "mtf_alignment", "htf_bias", "ltf_aligned", "adx", "momentum_pct",
        "volatility_pct", "near_key_level", "nearest_support", "nearest_resistance",
        "session_multiplier", "no_trade_zone", "expiry_ts",
        "outcome", "close_at_expiry", "pips", "would_enter", "filter_reasons",
        "regime", "session", "spread_pips", "payout_pct", "adaptive_threshold",
        "streak", "expiry_target_type", "expiry_target_level", "expiry_distance_pips",
    ]
    
    with open(SUMMARY_CSV, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        
        for sig in enriched_signals:
            br = sig.backtest_result or {}
            mc = sig.market_context or {}
            et = sig.expiry_target or {}
            
            row = {
                "asset": sig.asset,
                "direction": sig.direction,
                "confidence_score": sig.confidence_score,
                "confidence_label": sig.confidence_label,
                "current_price": sig.current_price,
                "candle_open_ts": sig.candle_open_ts,
                "dynamic_expiry_sec": sig.dynamic_expiry_sec,
                "mtf_alignment": sig.mtf_alignment,
                "htf_bias": sig.htf_bias,
                "ltf_aligned": sig.ltf_aligned,
                "adx": sig.adx,
                "momentum_pct": sig.momentum_pct,
                "volatility_pct": sig.volatility_pct,
                "near_key_level": sig.near_key_level,
                "nearest_support": sig.nearest_support,
                "nearest_resistance": sig.nearest_resistance,
                "session_multiplier": sig.session_multiplier,
                "no_trade_zone": sig.no_trade_zone,
                "expiry_ts": sig.expiry_ts,
                "outcome": br.get("outcome", ""),
                "close_at_expiry": br.get("close_at_expiry", ""),
                "pips": br.get("pips", ""),
                "would_enter": br.get("would_enter", False),
                "filter_reasons": ";".join(br.get("filter_reasons", [])),
                "regime": mc.get("regime", ""),
                "session": mc.get("session", ""),
                "spread_pips": mc.get("spread_estimate_pips", ""),
                "payout_pct": mc.get("payout_pct", ""),
                "adaptive_threshold": mc.get("adaptive_threshold", ""),
                "streak": mc.get("streak", ""),
                "expiry_target_type": et.get("type", ""),
                "expiry_target_level": et.get("level", ""),
                "expiry_distance_pips": et.get("distance_pips", ""),
            }
            writer.writerow(row)
    
    print(f"[Output] CSV resumo salvo em: {SUMMARY_CSV}")


def write_failures_jsonl(enriched_signals: List[EnrichedSignal]):
    """Apenas LOSS com contexto completo para análise de falhas"""
    with open(FAILURES_FILE, "w") as f:
        for sig in enriched_signals:
            br = sig.backtest_result or {}
            if br.get("outcome") == "LOSS" and br.get("would_enter", False):
                f.write(json.dumps(asdict(sig), ensure_ascii=False) + "\n")
    print(f"[Output] Falhas salvas em: {FAILURES_FILE}")


def write_by_regime_csv(enriched_signals: List[EnrichedSignal]):
    """Win rate por regime/sessão/hora"""
    import csv
    from collections import defaultdict
    
    stats = defaultdict(lambda: {"wins": 0, "losses": 0, "total": 0})
    
    for sig in enriched_signals:
        br = sig.backtest_result or {}
        mc = sig.market_context or {}
        outcome = br.get("outcome")
        would_enter = br.get("would_enter", False)
        
        if outcome not in ["WIN", "LOSS"] or not would_enter:
            continue
        
        regime = mc.get("regime", "unknown")
        session = mc.get("session", "unknown")
        hour = mc.get("session_hour", 0)
        key = f"{regime}|{session}|{hour}"
        
        stats[key]["total"] += 1
        if outcome == "WIN":
            stats[key]["wins"] += 1
        else:
            stats[key]["losses"] += 1
    
    with open(BY_REGIME_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["regime", "session", "hour", "total", "wins", "losses", "win_rate_pct"])
        for key, v in sorted(stats.items()):
            regime, session, hour = key.split("|")
            wr = round(v["wins"] / v["total"] * 100, 1) if v["total"] > 0 else 0
            writer.writerow([regime, session, hour, v["total"], v["wins"], v["losses"], wr])
    
    print(f"[Output] Por regime salvo em: {BY_REGIME_CSV}")


def write_by_expiry_target_csv(enriched_signals: List[EnrichedSignal]):
    """Win rate por tipo de target do expiry (S/R/EMA/VWAP/Round)"""
    import csv
    from collections import defaultdict
    
    stats = defaultdict(lambda: {"wins": 0, "losses": 0, "total": 0})
    
    for sig in enriched_signals:
        br = sig.backtest_result or {}
        et = sig.expiry_target or {}
        outcome = br.get("outcome")
        would_enter = br.get("would_enter", False)
        
        if outcome not in ["WIN", "LOSS"] or not would_enter:
            continue
        
        target_type = et.get("type", "unknown")
        stats[target_type]["total"] += 1
        if outcome == "WIN":
            stats[target_type]["wins"] += 1
        else:
            stats[target_type]["losses"] += 1
    
    with open(BY_EXPIRY_TARGET_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["expiry_target_type", "total", "wins", "losses", "win_rate_pct"])
        for target_type, v in sorted(stats.items()):
            wr = round(v["wins"] / v["total"] * 100, 1) if v["total"] > 0 else 0
            writer.writerow([target_type, v["total"], v["wins"], v["losses"], wr])
    
    print(f"[Output] Por expiry target salvo em: {BY_EXPIRY_TARGET_CSV}")# ─── Main ───
async def main():
    parser = argparse.ArgumentParser(description="Backtest Predictor - Deep Diagnostic")
    parser.add_argument("--asset", required=True, help="Asset (ex: EURUSD_otc)")
    parser.add_argument("--deep", action="store_true", help="Análise profunda completa (MTF, key levels, expiry target, regime)")
    parser.add_argument("--quick", action="store_true", help="Modo rápido (só WIN/LOSS + filtros básicos)")
    parser.add_argument("--min-confidence", type=float, default=5.0, help="Confidence mínimo para filtro (default: 5.0)")
    parser.add_argument("--replay-date", type=str, help="Filtrar por data YYYY-MM-DD")
    parser.add_argument("--limit", type=int, help="Limitar a últimos N sinais (ex: --limit 10)")
    parser.add_argument("--no-output", action="store_true", help="Não salvar arquivos de saída")
    
    args = parser.parse_args()
    
    if args.quick:
        deep = False
    else:
        deep = True  # default é deep
    
    print(f"\n{'#'*60}")
    print(f"# BACKTEST PREDICTOR")
    print(f"# Asset: {args.asset}")
    print(f"# Deep: {deep}")
    print(f"# Min Confidence: {args.min_confidence}")
    if args.replay_date:
        print(f"# Date Filter: {args.replay_date}")
    if args.limit:
        print(f"# Limit: {args.limit} sinais")
    print(f"{'#'*60}")
    
    enriched_signals, stats = await run_backtest(
        asset=args.asset,
        deep=deep,
        min_confidence=args.min_confidence,
        date_filter=args.replay_date,
        limit=args.limit
    )
    
    if not enriched_signals:
        print("Nenhum sinal processado.")
        return
    
    print_stats(stats, args.asset)
    
    if not args.no_output:
        print("\n[Output] Salvando arquivos...")
        write_enriched_jsonl(enriched_signals)
        write_summary_csv(enriched_signals)
        write_failures_jsonl(enriched_signals)
        write_by_regime_csv(enriched_signals)
        write_by_expiry_target_csv(enriched_signals)
        print("\n[Output] Todos os arquivos salvos com sucesso!")
    
    # Resumo rápido dos melhores/worst
    print("\n--- TOP INSIGHTS ---")
    
    # Best regime
    regime_stats = {}
    for sig in enriched_signals:
        br = sig.backtest_result or {}
        mc = sig.market_context or {}
        if br.get("would_enter") and br.get("outcome") in ["WIN", "LOSS"]:
            regime = mc.get("regime", "unknown")
            if regime not in regime_stats:
                regime_stats[regime] = {"wins": 0, "losses": 0}
            if br["outcome"] == "WIN":
                regime_stats[regime]["wins"] += 1
            else:
                regime_stats[regime]["losses"] += 1
    
    for regime, v in sorted(regime_stats.items(), key=lambda x: (x[1]["wins"]/(x[1]["wins"]+x[1]["losses"]) if x[1]["wins"]+x[1]["losses"]>0 else 0), reverse=True):
        total = v["wins"] + v["losses"]
        if total >= 5:
            wr = round(v["wins"]/total*100, 1)
            print(f"  Regime {regime}: {wr}% WR ({v['wins']}W/{v['losses']}L, n={total})")
    
    # Best expiry target
    target_stats = {}
    for sig in enriched_signals:
        br = sig.backtest_result or {}
        et = sig.expiry_target or {}
        if br.get("would_enter") and br.get("outcome") in ["WIN", "LOSS"]:
            ttype = et.get("type", "unknown")
            if ttype not in target_stats:
                target_stats[ttype] = {"wins": 0, "losses": 0}
            if br["outcome"] == "WIN":
                target_stats[ttype]["wins"] += 1
            else:
                target_stats[ttype]["losses"] += 1
    
    for ttype, v in sorted(target_stats.items(), key=lambda x: (x[1]["wins"]/(x[1]["wins"]+x[1]["losses"]) if x[1]["wins"]+x[1]["losses"]>0 else 0), reverse=True):
        total = v["wins"] + v["losses"]
        if total >= 3:
            wr = round(v["wins"]/total*100, 1)
            print(f"  Expiry Target {ttype}: {wr}% WR ({v['wins']}W/{v['losses']}L, n={total})")


if __name__ == "__main__":
    asyncio.run(main())