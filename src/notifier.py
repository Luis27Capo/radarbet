"""Notificador gratuito vía Telegram Bot API."""

from typing import Any, Dict, List
import requests
import config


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
    try:
        resp = requests.post(url, json=payload, timeout=15)
        resp.raise_for_status()
        return True
    except Exception as exc:
        print(f"[Telegram] Error enviando mensaje: {exc}")
        return False


def format_recommendation_alert(rec: Dict[str, Any]) -> str:
    badge = "🟢 LIMPIO" if rec["integrity_status"] == "SAFE" else "🟡 REVISAR NOTICIAS"
    return (
        f"🎯 <b>NUEVA OPORTUNIDAD +EV ({rec['sport_title']})</b>\n"
        f"🏟️ {rec['home_team']} vs {rec['away_team']}\n"
        f"🕒 Inicio (UTC): {rec['commence_time']}\n\n"
        f"✅ <b>Selección:</b> {rec['selection']}\n"
        f"📈 <b>1xBet:</b> @{rec['recommended_odds']:.2f} | <b>EV:</b> +{rec['ev_pct']:.2f}%\n"
        f"⚖️ <b>Pinnacle (Sharp):</b> @{rec['sharp_odds']:.2f} (Prob. real: {rec['fair_prob']*100:.1f}%)\n"
        f"🇨🇴 <b>RushBet (Cuota mínima rentable):</b> ≥ @{rec['rushbet_min_odds']:.2f}\n"
        f"💰 <b>Stake simulado (Kelly):</b> {rec['kelly_pct']:.2f}% (${rec['simulated_stake_cop']:,.0f} COP)\n"
        f"🛡️ <b>Integridad:</b> {badge}\n"
        f"ℹ️ {rec.get('integrity_note', '')}"
    )


def format_settlement_summary(settled: List[Dict[str, Any]], current_bankroll: float) -> str:
    wins = sum(1 for s in settled if s["status"] == "WON")
    losses = sum(1 for s in settled if s["status"] == "LOST")
    net = sum(float(s["profit_cop"]) for s in settled)
    sign = "+" if net >= 0 else ""
    lines = [
        "📊 <b>RESULTADOS LIQUIDADOS (¿QUÉ HUBIERA PASADO?)</b>",
        f"Resumen lote: {wins} ganadas | {losses} perdidas | Neto: {sign}${net:,.0f} COP",
        f"Banca simulada actual: <b>${current_bankroll:,.0f} COP</b>\n",
    ]
    for s in settled[:8]:
        icon = "✅" if s["status"] == "WON" else "❌"
        p_sign = "+" if s["profit_cop"] >= 0 else ""
        lines.append(
            f"{icon} {s['selection']} (@{s['recommended_odds']:.2f}) → {p_sign}${s['profit_cop']:,.0f} COP | CLV: {s['clv_pct']:+.2f}%"
        )
    return "\n".join(lines)
