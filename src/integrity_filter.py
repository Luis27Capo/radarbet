"""Filtro anti-corrupción y detector de movimientos anómalos (Steam Filter)."""

from datetime import datetime, timezone
from typing import Optional, Tuple
import config


def is_whitelisted_sport(sport_key: str, sport_title: str = "") -> bool:
    """Aprueba solo competencias Tier-1 donde domina el factor humano y hay alto escrutinio."""
    key_lower = sport_key.lower()
    title_lower = sport_title.lower()

    for banned in config.BLACKLIST_KEYWORDS:
        if banned in key_lower or banned in title_lower:
            return False

    if sport_key in config.FIXED_WHITELIST_SPORTS:
        return True

    if any(key_lower.startswith(prefix) for prefix in config.DYNAMIC_TENNIS_PREFIXES):
        return True

    return False


def is_valid_prematch_window(commence_time_iso: str) -> Tuple[bool, float]:
    """
    Valida que el partido esté en la ventana pre-partido segura (30 min a 48 h).
    Descarta eventos en vivo (donde ocurre el 77% de las alertas de amaño).
    """
    dt = datetime.fromisoformat(commence_time_iso.replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    hours_until = (dt - now).total_seconds() / 3600.0
    valid = config.MIN_HOURS_BEFORE_START <= hours_until <= config.MAX_HOURS_BEFORE_START
    return valid, hours_until


def evaluate_odds_integrity(
    current_fair_prob: float,
    previous_fair_prob: Optional[float],
    bookmaker_odds: float,
) -> Tuple[str, str]:
    """
    Evalúa si el movimiento de cuota es saludable o sospechoso.
    Retorna (status, note) donde status in {'SAFE', 'WARNING', 'BLOCKED'}.
    """
    if bookmaker_odds < config.MIN_ODDS or bookmaker_odds > config.MAX_ODDS:
        return "BLOCKED", f"Cuota {bookmaker_odds:.2f} fuera del rango seguro ({config.MIN_ODDS}-{config.MAX_ODDS})."

    if previous_fair_prob is not None:
        prob_jump = current_fair_prob - previous_fair_prob
        if prob_jump >= config.ANOMALY_PROB_JUMP_BLOCK:
            return (
                "BLOCKED",
                f"Salto anómalo en Pinnacle (+{prob_jump*100:.1f}% prob.). Posible lesión crítica o flujo irregular.",
            )
        if prob_jump >= config.ANOMALY_PROB_JUMP_WARN:
            return (
                "WARNING",
                f"Movimiento brusco en Pinnacle (+{prob_jump*100:.1f}% prob.). Verificar alineación/lesiones antes de jugar.",
            )

    return "SAFE", "Mercado Tier-1 pre-partido estable sin anomalías."
