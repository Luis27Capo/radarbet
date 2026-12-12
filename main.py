#!/usr/bin/env python3
"""
ValueBet Scanner Colombia v2.0 (Costo $0)
Comandos:
  python main.py scan       -> Escanea cuotas Tier-1, guarda en SQLite, envía alertas/latido Telegram y actualiza dashboard.
  python main.py settle     -> Liquida resultados (incluye VOID >72h), aprende y actualiza dashboard.
  python main.py dashboard  -> Regenera docs/index.html con los datos actuales de SQLite.
  python main.py demo       -> Carga datos de prueba offline para verificar el flujo completo.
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
    calculate_confidence_stars,
    calculate_ev,
    calculate_kelly_fraction,
    calculate_rushbet_min_odds,
    remove_vig_power,
)
from src.notifier import (
    format_daily_heartbeat,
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
    new_recs = 0
    bankroll = db.get_current_simulated_bankroll()
    min_ev_req, kelly_mult = get_sport_adaptive_params(db, sport_key)
    league_state = db.get_learning_state(sport_key)
    league_clv = float(league_state["avg_clv_pct"]) if league_state else None

    for ev in events:
        valid_window, hours_until = is_valid_prematch_window(ev["commence_time"])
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
            b_odd = soft_odds.get(outcome)
            ev_val = calculate_ev(fair_prob, b_odd) if b_odd else None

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
                        "onexbet_odds": b_odd,
                        "onexbet_ev_pct": round(ev_val * 100.0, 2) if ev_val is not None else None,
                        "integrity_status": status_watch,
                    }
                )

            if b_odd is None or ev_val is None:
                continue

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

            if ev_val < min_ev_req:
                continue

            integrity_status, integrity_note = evaluate_odds_integrity(fair_prob, prev_prob, b_odd)
            if integrity_status == "BLOCKED":
                print(f"[Bloqueado] {ev['home_team']} vs {ev['away_team']} ({outcome}): {integrity_note}")
                continue

            kelly_pct = calculate_kelly_fraction(fair_prob, b_odd, kelly_mult=kelly_mult)
            if kelly_pct <= 0:
                continue

            stars = calculate_confidence_stars(ev_val, integrity_status, hours_until, league_clv)
            stake_cop = round(bankroll * kelly_pct, -2)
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
                    "confidence_stars": stars,
                }
            )
            if created:
                new_recs += 1

    return new_recs


def maybe_send_daily_heartbeat(db: Database, sent_alerts_count: int) -> None:
    """Envía un latido diario por Telegram en la última corrida del día (>=21:00 UTC) si no hubo alertas."""
    now = datetime.now(timezone.utc)
    today_str = now.strftime("%Y-%m-%d")
    if sent_alerts_count > 0:
        db.set_meta("last_heartbeat_date", today_str)
        return
    if now.hour < 21:
        return
    if db.get_meta("last_heartbeat_date") == today_str:
        return

    msg = format_daily_heartbeat(
        credits_remaining=db.get_last_known_credits_remaining(),
        bankroll_cop=db.get_current_simulated_bankroll(),
        watchlist_count=len(db.get_upcoming_rushbet_watchlist(limit=50)),
        pending_count=len(db.get_pending_recommendations()),
    )
    send_telegram_message(msg)
    db.set_meta("last_heartbeat_date", today_str)


def run_scan(db: Database) -> None:
    removed = db.cleanup_expired_watchlist()
    if removed:
        print(f"[Limpieza] Se eliminaron {removed} partidos expirados del Radar RushBet.")

    client = OddsAPIClient(db)
    active_sports = client.get_active_whitelisted_sports()
    print(f"[Scan] Deportes Tier-1 activos (0 créditos): {[s['key'] for s in active_sports]}")

    total_new = 0
    for sp in active_sports:
        if not client.can_spend_credits(cost=1, is_settlement=False):
            print("[Cuota] Presupuesto diario alcanzado para proteger los 500 créditos/mes.")
            break
        events, rem = client.get_odds(sp["key"])
        added = process_events(db, events, sp["key"], sp["title"])
        total_new += added
        print(f"  - {sp['title']}: {len(events)} partidos, {added} nuevas alertas +EV (Créditos restantes: {rem})")

    unnotified = db.get_unnotified_recommendations()
    for rec in unnotified:
        send_telegram_message(format_recommendation_alert(rec))
        db.mark_notified(rec["id"])

    maybe_send_daily_heartbeat(db, len(unnotified))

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


def main() -> None:
    parser = argparse.ArgumentParser(description="ValueBet Scanner Colombia v2.0 ($0)")
    parser.add_argument("command", choices=["scan", "settle", "dashboard"])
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
    finally:
        db.close()


if __name__ == "__main__":
    main()
