"""Notificador gratuito v2.1 vía Telegram con ruta exacta para 1xBet/RushBet y latido diario."""

import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
import requests
import config
from src.market_guide import get_exact_bet_guide


def format_colombia_time(iso_utc: str) -> str:
    dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
    col = dt + timedelta(hours=config.COLOMBIA_UTC_OFFSET_HOURS)
    return col.strftime("%d/%m %I:%M %p COT")


def send_telegram_message(text: str) -> bool:
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
        print("[Telegram] Sin credenciales configuradas; imprimiendo alerta en consola:")
        print(text)
        return False

    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": config.TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    for attempt in range(1, config.HTTP_MAX_RETRIES + 1):
        try:
            resp = requests.post(url, json=payload, timeout=15)
            resp.raise_for_status()
            return True
        except Exception as exc:
            if attempt < config.HTTP_MAX_RETRIES:
                time.sleep(config.HTTP_BACKOFF_SECONDS * attempt)
            else:
                print(f"[Telegram] Error enviando mensaje tras {attempt} intentos: {exc}")
    return False


def format_recommendation_alert(rec: Dict[str, Any]) -> str:
    badge = "🟢 LIMPIO TIER-1" if rec["integrity_status"] == "SAFE" else "🟡 REVISAR NOTICIAS"
    stars = "★" * int(rec.get("confidence_stars", 3)) + "☆" * (5 - int(rec.get("confidence_stars", 3)))
    hora_col = format_colombia_time(rec["commence_time"])
    guide = get_exact_bet_guide(rec["sport_key"], rec["home_team"], rec["away_team"], rec["selection"])
    return (
        f"🎯 <b>NUEVA OPORTUNIDAD +EV ({rec['sport_title']})</b>\n"
        f"🏟️ {rec['home_team']} vs {rec['away_team']}\n"
        f"🕒 {hora_col} | Confianza: {stars}\n\n"
        f"✅ <b>Mercado exacto:</b> {guide['market_label']}\n"
        f"🟦 <b>1xBet:</b> {guide['onexbet_path']} (@{rec['recommended_odds']:.2f} | <b>+{rec['ev_pct']:.2f}% EV</b>)\n"
        f"🇨🇴 <b>RushBet:</b> {guide['rushbet_path']} (solo si paga ≥ <b>@{rec['rushbet_min_odds']:.2f}</b>)\n"
        f"⚖️ <b>Pinnacle (Sharp):</b> @{rec['sharp_odds']:.2f} (Prob. real: {rec['fair_prob']*100:.1f}%)\n"
        f"💰 <b>Stake simulado (Kelly):</b> {rec['kelly_pct']:.2f}% (${rec['simulated_stake_cop']:,.0f} COP)\n"
        f"🛡️ <b>Integridad:</b> {badge}\n"
        f"📌 <i>{guide['rule_note']}</i>"
    )


def format_settlement_summary(settled: List[Dict[str, Any]], current_bankroll: float) -> str:
    wins = sum(1 for s in settled if s["status"] == "WON")
    losses = sum(1 for s in settled if s["status"] == "LOST")
    voids = sum(1 for s in settled if s["status"] == "VOID")
    net = sum(float(s["profit_cop"]) for s in settled)
    sign = "+" if net >= 0 else ""
    lines = [
        "📊 <b>RESULTADOS LIQUIDADOS (¿QUÉ HUBIERA PASADO?)</b>",
        f"Lote: {wins}G | {losses}P | {voids} Anuladas | Neto: {sign}${net:,.0f} COP",
        f"Banca simulada actual: <b>${current_bankroll:,.0f} COP</b>\n",
    ]
    for s in settled[:8]:
        icon = "✅" if s["status"] == "WON" else ("⚪" if s["status"] == "VOID" else "❌")
        p_sign = "+" if s["profit_cop"] >= 0 else ""
        lines.append(
            f"{icon} {s['selection']} (@{s['recommended_odds']:.2f}) → {p_sign}${s['profit_cop']:,.0f} COP | CLV: {s['clv_pct']:+.2f}%"
        )
    return "\n".join(lines)


def format_daily_heartbeat(
    credits_remaining: Optional[int],
    bankroll_cop: float,
    watchlist_count: int,
    pending_count: int,
) -> str:
    rem_str = f"{credits_remaining}/{config.MONTHLY_CREDIT_LIMIT}" if credits_remaining is not None else "N/D"
    return (
        "🤖 <b>Resumen diario — ValueBet Scanner v2.1 activo</b>\n"
        f"• Banca simulada: <b>${bankroll_cop:,.0f} COP</b>\n"
        f"• Picks activos (+EV): {pending_count} | Partidos en Radar RushBet: {watchlist_count}\n"
        f"• Créditos API restantes este mes: <b>{rem_str}</b>\n"
        "Abre tu panel móvil para ver los Parleys sugeridos del día y el Balance Diario."
    )
