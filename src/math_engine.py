"""Motor matemático v2.0: Power de-vig, +EV, Kelly fraccionado, CLV, Brier, Drawdown e Índice de Confianza."""

from typing import Dict, List, Optional, Tuple
import config


def remove_vig_power(outcomes_odds: Dict[str, float]) -> Dict[str, float]:
    """Calcula probabilidades reales limpias usando el método Power."""
    implied = {name: 1.0 / odd for name, odd in outcomes_odds.items() if odd > 1.0}
    if not implied:
        return {}

    total_implied = sum(implied.values())
    if total_implied <= 1.0:
        return {k: v / total_implied for k, v in implied.items()}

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
    return (fair_prob * bookmaker_odds) - 1.0


def calculate_rushbet_min_odds(fair_prob: float, target_ev: float = config.RUSHBET_TARGET_EV) -> float:
    if fair_prob <= 0:
        return 99.0
    return round((1.0 + target_ev) / fair_prob, 3)


def calculate_kelly_fraction(
    fair_prob: float,
    bookmaker_odds: float,
    kelly_mult: float = 1.0,
) -> float:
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
    if closing_fair_prob <= 0:
        return 0.0
    closing_fair_odds = 1.0 / closing_fair_prob
    return (recommended_odds / closing_fair_odds) - 1.0


def calculate_brier_score(predictions: List[Tuple[float, float]]) -> float:
    if not predictions:
        return 0.25
    return sum((p - y) ** 2 for p, y in predictions) / len(predictions)


def calculate_confidence_stars(
    ev_val: float,
    integrity_status: str,
    hours_until_start: float,
    league_avg_clv: Optional[float] = None,
) -> int:
    """Calcula un puntaje de confianza de 1 a 5 estrellas."""
    score = 2
    if ev_val >= 0.055:
        score += 2
    elif ev_val >= 0.035:
        score += 1

    if integrity_status == "SAFE":
        score += 1
    elif integrity_status == "WARNING":
        score -= 1

    if hours_until_start <= 12.0:
        score += 1

    if league_avg_clv is not None:
        if league_avg_clv >= 1.5:
            score += 1
        elif league_avg_clv < 0:
            score -= 1

    return max(1, min(5, score))


def calculate_drawdown_and_streak(
    initial_bankroll: float, settled_rows: List[Dict]
) -> Tuple[float, str]:
    """Calcula Max Drawdown (%) y racha actual (ej. '3G' o '2P')."""
    if not settled_rows:
        return 0.0, "Sin racha"

    running = initial_bankroll
    peak = initial_bankroll
    max_dd = 0.0

    for row in settled_rows:
        running += float(row["profit_cop"])
        if running > peak:
            peak = running
        dd = ((peak - running) / peak) * 100.0 if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd

    # Racha actual ignorando VOID
    non_void = [r["status"] for r in settled_rows if r["status"] in ("WON", "LOST")]
    if not non_void:
        return round(max_dd, 2), "Sin racha"

    last = non_void[-1]
    count = 0
    for st in reversed(non_void):
        if st == last:
            count += 1
        else:
            break
    label = f"{count}{'G' if last == 'WON' else 'P'}"
    return round(max_dd, 2), label
