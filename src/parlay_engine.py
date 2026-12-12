"""Generador inteligente de 1 a 2 Parleys recomendados del día (combinadas de partidos distintos)."""

from typing import Any, Dict, List
import config
from src.market_guide import get_exact_bet_guide


def _build_parlay_object(
    name: str,
    profile: str,
    legs: List[Dict[str, Any]],
    bankroll_cop: float,
) -> Dict[str, Any]:
    comb_prob = 1.0
    comb_sharp_odd = 1.0
    comb_onexbet_odd = 1.0
    has_all_onexbet = True
    enriched_legs = []

    for leg in legs:
        p = float(leg["fair_prob"])
        s_odd = float(leg["sharp_odds"])
        comb_prob *= p
        comb_sharp_odd *= s_odd
        ox = leg.get("onexbet_odds")
        if ox and float(ox) > 1.0:
            comb_onexbet_odd *= float(ox)
        else:
            has_all_onexbet = False
            comb_onexbet_odd *= s_odd

        guide = get_exact_bet_guide(
            leg["sport_key"], leg["home_team"], leg["away_team"], leg["selection"]
        )
        enriched_legs.append(
            {
                "event_id": leg["event_id"],
                "sport_title": leg["sport_title"],
                "match": f"{leg['home_team']} vs {leg['away_team']}",
                "commence_time": leg["commence_time"],
                "selection": leg["selection"],
                "fair_prob": p,
                "sharp_odds": s_odd,
                "onexbet_odds": float(ox) if ox else None,
                "rushbet_min_odds": float(leg["rushbet_min_odds"]),
                "onexbet_path": guide["onexbet_path"],
                "rushbet_path": guide["rushbet_path"],
            }
        )

    fair_comb_odd = (1.0 / comb_prob) if comb_prob > 0 else 99.0
    rushbet_min_comb = round(fair_comb_odd * (1.0 + config.RUSHBET_TARGET_EV), 2)
    comb_ev_pct = round(((comb_prob * comb_onexbet_odd) - 1.0) * 100.0, 2)

    # Stake muy conservador para parleys (máximo 1% de la banca simulada)
    b = comb_onexbet_odd - 1.0
    if b > 0 and comb_ev_pct > 0:
        full_k = ((b * comb_prob) - (1.0 - comb_prob)) / b
        stake_pct = min(max(0.0025, full_k * 0.125), 0.01)
    else:
        stake_pct = 0.005  # 0.5% fijo para combinada recreativa/controlada

    stake_cop = max(1000.0, round((bankroll_cop * stake_pct) / 100.0) * 100.0)

    return {
        "name": name,
        "profile": profile,
        "legs": enriched_legs,
        "combined_prob_pct": round(comb_prob * 100.0, 1),
        "combined_onexbet_odds": round(comb_onexbet_odd, 2),
        "has_exact_onexbet": has_all_onexbet,
        "rushbet_min_combined_odds": rushbet_min_comb,
        "combined_ev_pct": comb_ev_pct,
        "suggested_stake_cop": stake_cop,
        "stake_pct": round(stake_pct * 100.0, 2),
    }


def generate_daily_parlays(
    watchlist: List[Dict[str, Any]],
    pending_recs: List[Dict[str, Any]],
    bankroll_cop: float,
) -> List[Dict[str, Any]]:
    """
    Genera hasta 2 parleys no correlacionados (partidos distintos, filtro SAFE):
    1) Parley Conservador (2-3 favoritos más sólidos del día, prob >= 55%).
    2) Parley de Valor / Potencial (2-3 selecciones con mejor EV o relación cuota/prob).
    """
    # Unificar candidatos seguros (1 mejor selección por partido para evitar correlación)
    candidates: List[Dict[str, Any]] = []
    seen_pairs = set()

    for r in pending_recs:
        if r.get("integrity_status") != "SAFE":
            continue
        key = (r["event_id"], r["selection"])
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        candidates.append(
            {
                "event_id": r["event_id"],
                "sport_key": r["sport_key"],
                "sport_title": r["sport_title"],
                "home_team": r["home_team"],
                "away_team": r["away_team"],
                "commence_time": r["commence_time"],
                "selection": r["selection"],
                "fair_prob": float(r["fair_prob"]),
                "sharp_odds": float(r["sharp_odds"]),
                "onexbet_odds": float(r["recommended_odds"]),
                "onexbet_ev_pct": float(r["ev_pct"]),
                "rushbet_min_odds": float(r["rushbet_min_odds"]),
            }
        )

    for w in watchlist:
        if w.get("integrity_status") != "SAFE":
            continue
        key = (w["event_id"], w["selection"])
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        ox = w.get("onexbet_odds")
        ev = w.get("onexbet_ev_pct")
        if ev is None and ox:
            ev = round(((float(w["fair_prob"]) * float(ox)) - 1.0) * 100.0, 2)
        candidates.append(
            {
                "event_id": w["event_id"],
                "sport_key": w["sport_key"],
                "sport_title": w["sport_title"],
                "home_team": w["home_team"],
                "away_team": w["away_team"],
                "commence_time": w["commence_time"],
                "selection": w["selection"],
                "fair_prob": float(w["fair_prob"]),
                "sharp_odds": float(w["sharp_odds"]),
                "onexbet_odds": float(ox) if ox else None,
                "onexbet_ev_pct": float(ev) if ev is not None else -2.0,
                "rushbet_min_odds": float(w["rushbet_min_odds"]),
            }
        )

    if len({c["event_id"] for c in candidates}) < 2:
        return []

    parlays: List[Dict[str, Any]] = []

    # --- Parley 1: Conservador (mayor probabilidad real en partidos distintos) ---
    sorted_safe = sorted(
        [c for c in candidates if 0.52 <= c["fair_prob"] <= 0.85],
        key=lambda x: (x["fair_prob"], x["onexbet_ev_pct"]),
        reverse=True,
    )
    legs_1: List[Dict[str, Any]] = []
    used_events_1 = set()
    for c in sorted_safe:
        if c["event_id"] in used_events_1:
            continue
        used_events_1.add(c["event_id"])
        legs_1.append(c)
        if len(legs_1) == 3:
            break

    if len(legs_1) >= 2:
        parlays.append(
            _build_parlay_object(
                name="Parley #1 — Sólido del Día",
                profile="Alta probabilidad combinada (favoritos Tier-1)",
                legs=legs_1,
                bankroll_cop=bankroll_cop,
            )
        )

    # --- Parley 2: Mayor Potencial / Mejor EV (evitando repetir exactamente el #1) ---
    sorted_value = sorted(
        [c for c in candidates if 0.34 <= c["fair_prob"] <= 0.72],
        key=lambda x: (x["onexbet_ev_pct"], x["fair_prob"]),
        reverse=True,
    )
    legs_2: List[Dict[str, Any]] = []
    used_events_2 = set()
    first_sig = {(l["event_id"], l["selection"]) for l in legs_1}

    for c in sorted_value:
        if c["event_id"] in used_events_2:
            continue
        # Preferir eventos distintos al Parley #1 si hay suficientes partidos
        if len({x["event_id"] for x in sorted_value}) >= 5 and (c["event_id"], c["selection"]) in first_sig:
            continue
        used_events_2.add(c["event_id"])
        legs_2.append(c)
        if len(legs_2) == 2:
            break

    if len(legs_2) >= 2 and {(l["event_id"], l["selection"]) for l in legs_2} != first_sig:
        parlays.append(
            _build_parlay_object(
                name="Parley #2 — Alto Potencial (+Valor)",
                profile="Mejor relación cuota / valor esperado en 2 partidos",
                legs=legs_2,
                bankroll_cop=bankroll_cop,
            )
        )

    return parlays
