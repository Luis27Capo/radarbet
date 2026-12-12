#!/usr/bin/env python3
"""
ValueBet Scanner Colombia (Costo $0)
Comandos:
  python main.py scan       -> Escanea cuotas Tier-1, guarda en SQLite, envía alertas Telegram y actualiza dashboard.
  python main.py settle     -> Consulta resultados de picks pendientes, liquida simulación, aprende y actualiza dashboard.
  python main.py dashboard  -> Regenera docs/index.html con los datos actuales de SQLite.
  python main.py demo       -> Carga datos realistas de prueba offline para verificar todo el flujo sin gastar API.
"""

import argparse
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import config
from src.dashboard_generator import generate_dashboard
from src.database import Database
from src.integrity_filter import evaluate_odds_integrity, is_valid_prematch_window
from src.learning_engine import (
    get_sport_adaptive_params,
    recompute_learning_models,
    settle_pending_with_scores,
)
from src.math_engine import (
    calculate_ev,
    calculate_kelly_fraction,
    calculate_rushbet_min_odds,
    remove_vig_power,
)
from src.notifier import (
    format_recommendation_alert,
    format_settlement_summary,
    send_telegram_message,
)
from src.odds_client import OddsAPIClient


def _extract_h2h_odds(event: Dict[str, Any], bookmaker_key: str) -> Dict[str, float]:
    for bm in event.get("bookmakers", []):
        if bm.get("key") != bookmaker_key:
            continue
        for market in bm.get("markets", []):
            if market.get("key") == config.MARKET:
                return {o["name"]: float(o["price"]) for o in market.get("outcomes", [])}
    return {}


def process_events(db: Database, events: List[Dict[str, Any]], sport_key: str, sport_title: str) -> int:
    """Analiza eventos de una competencia, guarda snapshots y genera recomendaciones +EV."""
    new_recs = 0
    bankroll = db.get_current_simulated_bankroll()
    min_ev_req, kelly_mult = get_sport_adaptive_params(db, sport_key)

    for ev in events:
        valid_window, _ = is_valid_prematch_window(ev["commence_time"])
        if not valid_window:
            continue

        sharp_key = config.SHARP_BOOKMAKER
        sharp_odds = _extract_h2h_odds(ev, sharp_key)
        if not sharp_odds:
            sharp_key = config.BACKUP_SHARP_BOOKMAKER
            sharp_odds = _extract_h2h_odds(ev, sharp_key)
        if not sharp_odds:
            continue

        fair_probs = remove_vig_power(sharp_odds)
        soft_odds = _extract_h2h_odds(ev, config.TARGET_SOFT_BOOKMAKER)

        for outcome, fair_prob in fair_probs.items():
            s_odd = sharp_odds[outcome]
            prev_prob = db.get_previous_sharp_prob(ev["id"], outcome, sharp_key)

            # Guardar snapshot sharp (sirve para detectar anomalías y calcular CLV al cierre)
            db.save_snapshot(
                event_id=ev["id"],
                sport_key=sport_key,
                home_team=ev["home_team"],
                away_team=ev["away_team"],
                commence_time=ev["commence_time"],
                bookmaker=sharp_key,
                outcome_name=outcome,
                odds=s_odd,
                fair_prob=fair_prob,
            )

            rushbet_min = calculate_rushbet_min_odds(fair_prob, target_ev=min_ev_req)
            status_watch, _ = evaluate_odds_integrity(fair_prob, prev_prob, s_odd)
            if status_watch != "BLOCKED":
                db.upsert_rushbet_watch(
                    {
                        "event_id": ev["id"],
                        "sport_key": sport_key,
                        "sport_title": sport_title,
                        "home_team": ev["home_team"],
                        "away_team": ev["away_team"],
                        "commence_time": ev["commence_time"],
                        "selection": outcome,
                        "sharp_odds": s_odd,
                        "fair_prob": fair_prob,
                        "rushbet_min_odds": rushbet_min,
                        "integrity_status": status_watch,
                    }
                )

            if outcome not in soft_odds:
                continue

            b_odd = soft_odds[outcome]
            db.save_snapshot(
                event_id=ev["id"],
                sport_key=sport_key,
                home_team=ev["home_team"],
                away_team=ev["away_team"],
                commence_time=ev["commence_time"],
                bookmaker=config.TARGET_SOFT_BOOKMAKER,
                outcome_name=outcome,
                odds=b_odd,
                fair_prob=None,
            )

            ev_val = calculate_ev(fair_prob, b_odd)
            if ev_val < min_ev_req:
                continue

            integrity_status, integrity_note = evaluate_odds_integrity(fair_prob, prev_prob, b_odd)
            if integrity_status == "BLOCKED":
                print(f"[Bloqueado] {ev['home_team']} vs {ev['away_team']} ({outcome}): {integrity_note}")
                continue

            kelly_pct = calculate_kelly_fraction(fair_prob, b_odd, kelly_mult=kelly_mult)
            if kelly_pct <= 0:
                continue

            stake_cop = round(bankroll * kelly_pct, -2)  # Redondeo a centenas de COP
            created = db.upsert_recommendation(
                {
                    "event_id": ev["id"],
                    "sport_key": sport_key,
                    "sport_title": sport_title,
                    "home_team": ev["home_team"],
                    "away_team": ev["away_team"],
                    "commence_time": ev["commence_time"],
                    "selection": outcome,
                    "bookmaker": "1xBet",
                    "recommended_odds": b_odd,
                    "sharp_odds": s_odd,
                    "fair_prob": fair_prob,
                    "fair_odds": round(1.0 / fair_prob, 3),
                    "ev_pct": round(ev_val * 100.0, 2),
                    "kelly_pct": round(kelly_pct * 100.0, 2),
                    "simulated_stake_cop": max(1000.0, stake_cop),
                    "rushbet_min_odds": rushbet_min,
                    "integrity_status": integrity_status,
                    "integrity_note": integrity_note,
                }
            )
            if created:
                new_recs += 1

    return new_recs


def run_scan(db: Database) -> None:
    client = OddsAPIClient(db)
    active_sports = client.get_active_whitelisted_sports()
    print(f"[Scan] Deportes Tier-1 activos detectados (0 créditos): {[s['key'] for s in active_sports]}")

    total_new = 0
    for sp in active_sports:
        if not client.can_spend_credits(cost=1, is_settlement=False):
            print("[Cuota] Presupuesto diario alcanzado para proteger los 500 créditos/mes.")
            break
        events, rem = client.get_odds(sp["key"])
        added = process_events(db, events, sp["key"], sp["title"])
        total_new += added
        print(f"  - {sp['title']}: {len(events)} partidos analizados, {added} nuevas alertas +EV (Créditos restantes: {rem})")

    for rec in db.get_unnotified_recommendations():
        msg = format_recommendation_alert(rec)
        send_telegram_message(msg)
        db.mark_notified(rec["id"])

    dash = generate_dashboard(db)
    print(f"[Scan] Completado. Nuevas recomendaciones: {total_new}. Dashboard actualizado: {dash}")


def run_settle(db: Database) -> None:
    pending = db.get_pending_recommendations()
    if not pending:
        print("[Settle] No hay recomendaciones pendientes por liquidar.")
        generate_dashboard(db)
        return

    now = datetime.now(timezone.utc)
    sports_to_check = set()
    for rec in pending:
        dt = datetime.fromisoformat(rec["commence_time"].replace("Z", "+00:00"))
        if (now - dt).total_seconds() >= 2.5 * 3600:
            sports_to_check.add(rec["sport_key"])

    if not sports_to_check:
        print("[Settle] Los partidos pendientes aún no han finalizado.")
        generate_dashboard(db)
        return

    client = OddsAPIClient(db)
    scores_map: Dict[str, Dict[str, Any]] = {}
    for sk in sports_to_check:
        scores = client.get_scores(sk, days_from=3)
        for ev in scores:
            scores_map[ev["id"]] = ev

    settled = settle_pending_with_scores(db, scores_map)
    if settled:
        bankroll = db.get_current_simulated_bankroll()
        send_telegram_message(format_settlement_summary(settled, bankroll))
        print(f"[Settle] Se liquidaron {len(settled)} recomendaciones. Banca simulada: ${bankroll:,.0f} COP")
    else:
        print("[Settle] Sin nuevos resultados finales todavía.")

    generate_dashboard(db)


def run_demo(db: Database) -> None:
    """Prueba integral offline: simula alertas activas, liquidación de resultados y aprendizaje."""
    now = datetime.now(timezone.utc)
    t_future_1 = (now + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_future_2 = (now + timedelta(hours=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_past_1 = (now - timedelta(hours=18)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_past_2 = (now - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    t_past_3 = (now - timedelta(hours=42)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Eventos futuros (Sección 1: Recomendaciones Activas)
    future_events = [
        (
            "soccer_uefa_champs_league",
            "UEFA Champions League",
            [
                {
                    "id": "demo_ucl_1",
                    "home_team": "Real Madrid",
                    "away_team": "Arsenal",
                    "commence_time": t_future_1,
                    "bookmakers": [
                        {
                            "key": "pinnacle",
                            "markets": [{"key": "h2h", "outcomes": [
                                {"name": "Real Madrid", "price": 1.95},
                                {"name": "Draw", "price": 3.60},
                                {"name": "Arsenal", "price": 3.95},
                            ]}],
                        },
                        {
                            "key": "onexbet",
                            "markets": [{"key": "h2h", "outcomes": [
                                {"name": "Real Madrid", "price": 2.12},
                                {"name": "Draw", "price": 3.55},
                                {"name": "Arsenal", "price": 3.80},
                            ]}],
                        },
                    ],
                }
            ],
        ),
        (
            "tennis_atp_masters",
            "ATP Masters 1000",
            [
                {
                    "id": "demo_atp_1",
                    "home_team": "Carlos Alcaraz",
                    "away_team": "Jannik Sinner",
                    "commence_time": t_future_2,
                    "bookmakers": [
                        {
                            "key": "pinnacle",
                            "markets": [{"key": "h2h", "outcomes": [
                                {"name": "Carlos Alcaraz", "price": 1.86},
                                {"name": "Jannik Sinner", "price": 2.04},
                            ]}],
                        },
                        {
                            "key": "onexbet",
                            "markets": [{"key": "h2h", "outcomes": [
                                {"name": "Carlos Alcaraz", "price": 2.02},
                                {"name": "Jannik Sinner", "price": 1.95},
                            ]}],
                        },
                    ],
                }
            ],
        ),
    ]

    for sk, title, evs in future_events:
        process_events(db, evs, sk, title)

    # 2. Eventos pasados simulados (Sección 2: ¿Qué hubiera pasado?)
    past_recs = [
        {
            "event_id": "demo_past_1", "sport_key": "soccer_spain_la_liga", "sport_title": "La Liga (España)",
            "home_team": "FC Barcelona", "away_team": "Villarreal", "commence_time": t_past_1,
            "selection": "FC Barcelona", "bookmaker": "1xBet", "recommended_odds": 1.78,
            "sharp_odds": 1.66, "fair_prob": 0.59, "fair_odds": 1.695, "ev_pct": 5.02,
            "kelly_pct": 1.61, "simulated_stake_cop": 16100.0, "rushbet_min_odds": 1.746,
            "integrity_status": "SAFE", "integrity_note": "Mercado Tier-1 estable.",
        },
        {
            "event_id": "demo_past_2", "sport_key": "mma_mixed_martial_arts", "sport_title": "UFC / MMA",
            "home_team": "Ilia Topuria", "away_team": "Max Holloway", "commence_time": t_past_2,
            "selection": "Ilia Topuria", "bookmaker": "1xBet", "recommended_odds": 1.72,
            "sharp_odds": 1.61, "fair_prob": 0.61, "fair_odds": 1.639, "ev_pct": 4.92,
            "kelly_pct": 1.70, "simulated_stake_cop": 17000.0, "rushbet_min_odds": 1.689,
            "integrity_status": "SAFE", "integrity_note": "Mercado Tier-1 estable.",
        },
        {
            "event_id": "demo_past_3", "sport_key": "baseball_mlb", "sport_title": "MLB (Béisbol)",
            "home_team": "LA Dodgers", "away_team": "NY Yankees", "commence_time": t_past_3,
            "selection": "NY Yankees", "bookmaker": "1xBet", "recommended_odds": 2.35,
            "sharp_odds": 2.18, "fair_prob": 0.445, "fair_odds": 2.247, "ev_pct": 4.58,
            "kelly_pct": 0.85, "simulated_stake_cop": 8500.0, "rushbet_min_odds": 2.315,
            "integrity_status": "SAFE", "integrity_note": "Mercado Tier-1 estable.",
        },
    ]
    for r in past_recs:
        db.upsert_recommendation(r)

    mock_scores = {
        "demo_past_1": {"id": "demo_past_1", "completed": True, "scores": [{"name": "FC Barcelona", "score": "3"}, {"name": "Villarreal", "score": "1"}]},
        "demo_past_2": {"id": "demo_past_2", "completed": True, "scores": [{"name": "Ilia Topuria", "score": "1"}, {"name": "Max Holloway", "score": "0"}]},
        "demo_past_3": {"id": "demo_past_3", "completed": True, "scores": [{"name": "LA Dodgers", "score": "5"}, {"name": "NY Yankees", "score": "2"}]},
    }
    settle_pending_with_scores(db, mock_scores)
    recompute_learning_models(db)
    dash = generate_dashboard(db)
    print(f"[Demo] Simulación completa generada con éxito. Abre {dash} en tu navegador.")


def main() -> None:
    parser = argparse.ArgumentParser(description="ValueBet Scanner Colombia ($0)")
    parser.add_argument("command", choices=["scan", "settle", "dashboard", "demo"])
    args = parser.parse_args()

    db = Database()
    try:
        if args.command == "scan":
            run_scan(db)
        elif args.command == "settle":
            run_settle(db)
        elif args.command == "dashboard":
            path = generate_dashboard(db)
            print(f"[Dashboard] Actualizado en {path}")
        elif args.command == "demo":
            run_demo(db)
    finally:
        db.close()


if __name__ == "__main__":
    main()
