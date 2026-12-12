"""Motor v2.0 de liquidación automática (incluye VOID >72h) y aprendizaje adaptativo."""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import config
from src.database import Database
from src.math_engine import calculate_brier_score, calculate_clv


def determine_winner_from_score(score_event: Dict[str, Any]) -> Optional[str]:
    if not score_event.get("completed", False):
        return None
    scores = score_event.get("scores") or []
    if len(scores) < 2:
        return None
    try:
        parsed = [(s["name"], float(s["score"])) for s in scores]
    except (KeyError, ValueError, TypeError):
        return None

    if parsed[0][1] > parsed[1][1]:
        return parsed[0][0]
    if parsed[1][1] > parsed[0][1]:
        return parsed[1][0]
    return "Draw"


def format_score_string(score_event: Dict[str, Any]) -> str:
    scores = score_event.get("scores") or []
    if len(scores) < 2:
        return "Finalizado"
    return f"{scores[0]['name']} {scores[0]['score']} - {scores[1]['score']} {scores[1]['name']}"


def settle_pending_with_scores(db: Database, scores_by_event_id: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    pending = db.get_pending_recommendations()
    newly_settled = []
    now = datetime.now(timezone.utc)

    for rec in pending:
        ev_score = scores_by_event_id.get(rec["event_id"])
        winner = determine_winner_from_score(ev_score) if ev_score else None

        if winner is None:
            # Si pasaron >72h sin marcador oficial (partido suspendido/aplazado), anular (VOID)
            kickoff = datetime.fromisoformat(rec["commence_time"].replace("Z", "+00:00"))
            hours_elapsed = (now - kickoff).total_seconds() / 3600.0
            if hours_elapsed >= config.AUTO_VOID_HOURS:
                db.settle_recommendation(
                    rec_id=rec["id"],
                    status="VOID",
                    result_score="Aplazado / Sin resultado (>72h)",
                    profit_cop=0.0,
                    closing_sharp_odds=rec["sharp_odds"],
                    closing_fair_prob=rec["fair_prob"],
                    clv_pct=0.0,
                )
                rec_copy = dict(rec)
                rec_copy.update({"status": "VOID", "result_score": "Anulada (>72h)", "profit_cop": 0.0, "clv_pct": 0.0})
                newly_settled.append(rec_copy)
            continue

        score_text = format_score_string(ev_score)
        stake = float(rec["simulated_stake_cop"])
        odds = float(rec["recommended_odds"])

        if rec["selection"] == winner:
            status = "WON"
            profit_cop = round(stake * (odds - 1.0), 2)
        else:
            status = "LOST"
            profit_cop = round(-stake, 2)

        closing = db.get_latest_sharp_snapshot(rec["event_id"], rec["selection"])
        closing_odds = float(closing["odds"]) if closing else float(rec["sharp_odds"])
        closing_prob = float(closing["fair_prob"]) if closing else float(rec["fair_prob"])
        clv_pct = round(calculate_clv(odds, closing_prob) * 100.0, 2)

        db.settle_recommendation(
            rec_id=rec["id"],
            status=status,
            result_score=score_text,
            profit_cop=profit_cop,
            closing_sharp_odds=closing_odds,
            closing_fair_prob=closing_prob,
            clv_pct=clv_pct,
        )
        rec_copy = dict(rec)
        rec_copy.update(
            {
                "status": status,
                "result_score": score_text,
                "profit_cop": profit_cop,
                "clv_pct": clv_pct,
            }
        )
        newly_settled.append(rec_copy)

    if newly_settled:
        recompute_learning_models(db)

    return newly_settled


def recompute_learning_models(db: Database) -> List[Dict[str, Any]]:
    settled = [b for b in db.get_settled_recommendations() if b["status"] in ("WON", "LOST")]
    by_sport: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in settled:
        by_sport[row["sport_key"]].append(row)

    updated_states = []
    for sport_key, bets in by_sport.items():
        sport_title = bets[-1]["sport_title"]
        total = len(bets)
        wins = sum(1 for b in bets if b["status"] == "WON")
        losses = sum(1 for b in bets if b["status"] == "LOST")
        total_staked = sum(float(b["simulated_stake_cop"]) for b in bets)
        total_profit = sum(float(b["profit_cop"]) for b in bets)
        roi_pct = round((total_profit / total_staked) * 100.0, 2) if total_staked > 0 else 0.0

        clvs = [float(b["clv_pct"]) for b in bets if b["clv_pct"] is not None]
        avg_clv = round(sum(clvs) / len(clvs), 2) if clvs else 0.0

        brier_pairs = [(float(b["fair_prob"]), 1.0 if b["status"] == "WON" else 0.0) for b in bets]
        brier = round(calculate_brier_score(brier_pairs), 4)

        adaptive_min_ev = config.MIN_EV_DEFAULT
        adaptive_kelly_mult = 1.0

        if total < 10:
            insight = (
                f"Muestra inicial ({total} picks). Manteniendo reglas base "
                f"(EV ≥ {adaptive_min_ev*100:.1f}%, 1/4 Kelly) hasta reunir al menos 10 resultados."
            )
        elif avg_clv >= 1.5 and roi_pct >= 0:
            adaptive_min_ev = 0.025
            adaptive_kelly_mult = 1.15
            insight = (
                f"Ventaja confirmada: CLV promedio +{avg_clv:.2f}% y ROI +{roi_pct:.1f}%. "
                f"El sistema flexibiliza EV a ≥2.5% y aumenta ligeramente el tamaño de apuesta."
            )
        elif avg_clv >= 1.0 and roi_pct < 0:
            adaptive_min_ev = 0.03
            adaptive_kelly_mult = 0.90
            insight = (
                f"Varianza de corto plazo: ROI negativo ({roi_pct:.1f}%), pero CLV positivo (+{avg_clv:.2f}%). "
                f"Las cuotas tomadas fueron buenas; se reduce Kelly a 0.9x por precaución."
            )
        elif avg_clv < 0:
            adaptive_min_ev = 0.05
            adaptive_kelly_mult = 0.50
            insight = (
                f"Alerta de calibración: CLV negativo ({avg_clv:.2f}%). El mercado cierra en contra; "
                f"el bot endurece el filtro a EV ≥ 5.0% y recorta Kelly a la mitad."
            )
        else:
            adaptive_min_ev = 0.035
            adaptive_kelly_mult = 0.85
            insight = (
                f"Desempeño neutro (CLV {avg_clv:+.2f}%, ROI {roi_pct:+.1f}%). "
                f"Se sube ligeramente la exigencia a EV ≥ 3.5% para filtrar ruido."
            )

        state = {
            "sport_key": sport_key,
            "sport_title": sport_title,
            "total_bets": total,
            "wins": wins,
            "losses": losses,
            "roi_pct": roi_pct,
            "avg_clv_pct": avg_clv,
            "brier_score": brier,
            "adaptive_min_ev": adaptive_min_ev,
            "adaptive_kelly_mult": adaptive_kelly_mult,
            "insight": insight,
        }
        db.upsert_learning_state(state)
        updated_states.append(state)

    return updated_states


def get_sport_adaptive_params(db: Database, sport_key: str) -> Tuple[float, float]:
    state = db.get_learning_state(sport_key)
    if not state:
        return config.MIN_EV_DEFAULT, 1.0
    return float(state["adaptive_min_ev"]), float(state["adaptive_kelly_mult"])
