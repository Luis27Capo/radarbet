"""Motor matemático: eliminación de vig (Power Method), +EV, Kelly fraccionado, CLV y Brier Score."""

from typing import Dict, List
import config


def remove_vig_power(outcomes_odds: Dict[str, float]) -> Dict[str, float]:
    """
    Calcula probabilidades reales limpias usando el método Power (superior al proporcional
    porque corrige el sesgo favorito-underdog de las casas de apuestas).
    Encuentra k tal que sum((1 / odd_i) ** k) = 1.
    """
    implied = {name: 1.0 / odd for name, odd in outcomes_odds.items() if odd > 1.0}
    if not implied:
        return {}

    total_implied = sum(implied.values())
    if total_implied <= 1.0:
        # Mercado sin margen positivo (raro, normalización simple)
        return {k: v / total_implied for k, v in implied.items()}

    # Bisección numérica para hallar k > 1
    low, high = 1.0, 5.0
    for _ in range(60):
        mid = (low + high) / 2.0
        s = sum(p ** mid for p in implied.values())
        if s > 1.0:
            low = mid
        else:
            high = mid

    k = (low + high) / 2.0
    raw = {name: p ** k for name, p in implied.items()}
    norm = sum(raw.values())
    return {name: val / norm for name, val in raw.items()}


def calculate_ev(fair_prob: float, bookmaker_odds: float) -> float:
    """Valor Esperado: EV = (P_real * Cuota) - 1."""
    return (fair_prob * bookmaker_odds) - 1.0


def calculate_rushbet_min_odds(fair_prob: float, target_ev: float = config.RUSHBET_TARGET_EV) -> float:
    """Cuota mínima decimal que debe pagar RushBet para tener al menos `target_ev` de valor."""
    if fair_prob <= 0:
        return 99.0
    return round((1.0 + target_ev) / fair_prob, 3)


def calculate_kelly_fraction(
    fair_prob: float,
    bookmaker_odds: float,
    kelly_mult: float = 1.0,
) -> float:
    """
    Criterio de Kelly fraccionado con tope de seguridad.
    f* = ((b * p) - q) / b, donde b = cuota - 1, q = 1 - p.
    """
    b = bookmaker_odds - 1.0
    if b <= 0:
        return 0.0
    q = 1.0 - fair_prob
    full_kelly = ((b * fair_prob) - q) / b
    if full_kelly <= 0:
        return 0.0

    adjusted = full_kelly * config.KELLY_FRACTION * kelly_mult
    return min(adjusted, config.MAX_STAKE_PCT)


def calculate_clv(recommended_odds: float, closing_fair_prob: float) -> float:
    """
    Closing Line Value (CLV): mide si tomamos una cuota superior al precio justo de cierre.
    CLV > 0 sostenido es el indicador más fiable de rentabilidad a largo plazo.
    """
    if closing_fair_prob <= 0:
        return 0.0
    closing_fair_odds = 1.0 / closing_fair_prob
    return (recommended_odds / closing_fair_odds) - 1.0


def calculate_brier_score(predictions: List[tuple]) -> float:
    """
    Brier Score = promedio((p_predicha - resultado_binario)^2).
    0.0 es perfecto, 0.25 equivale a lanzar una moneda al aire.
    """
    if not predictions:
        return 0.25
    return sum((p - y) ** 2 for p, y in predictions) / len(predictions)
