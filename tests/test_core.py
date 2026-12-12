"""Pruebas unitarias v2.1: matemáticas, filtro anti-corrupción, guía de mercado, parleys y balance."""

import unittest
from src.analytics import build_daily_summary, build_weekly_summary
from src.integrity_filter import evaluate_odds_integrity, is_whitelisted_sport
from src.market_guide import get_exact_bet_guide
from src.math_engine import (
    calculate_confidence_stars,
    calculate_drawdown_and_streak,
    calculate_ev,
    calculate_kelly_fraction,
    calculate_rushbet_min_odds,
    remove_vig_power,
)
from src.parlay_engine import generate_daily_parlays


class TestValueBetCore(unittest.TestCase):
    def test_power_devig_sums_to_one(self):
        probs = remove_vig_power({"A": 1.90, "B": 1.95})
        self.assertAlmostEqual(sum(probs.values()), 1.0, places=5)

    def test_ev_and_rushbet_min_odds(self):
        min_odd = calculate_rushbet_min_odds(0.50, target_ev=0.03)
        self.assertAlmostEqual(min_odd, 2.06, places=2)
        self.assertGreaterEqual(calculate_ev(0.50, min_odd), 0.029)

    def test_kelly_capped(self):
        self.assertLessEqual(calculate_kelly_fraction(0.80, 3.00), 0.03)
        self.assertEqual(calculate_kelly_fraction(0.40, 2.00), 0.0)

    def test_whitelist_blocks_challenger_and_allows_atp(self):
        self.assertTrue(is_whitelisted_sport("tennis_atp_us_open", "ATP US Open"))
        self.assertFalse(is_whitelisted_sport("tennis_atp_challenger_cali", "ATP Challenger Cali"))

    def test_anomaly_steam_filter(self):
        self.assertEqual(evaluate_odds_integrity(0.52, 0.50, 2.10)[0], "SAFE")
        self.assertEqual(evaluate_odds_integrity(0.59, 0.50, 2.10)[0], "WARNING")
        self.assertEqual(evaluate_odds_integrity(0.66, 0.50, 2.10)[0], "BLOCKED")

    def test_exact_bet_guide(self):
        g_soc = get_exact_bet_guide("soccer_spain_la_liga", "Real Madrid", "Sevilla", "Real Madrid")
        self.assertIn("1X2", g_soc["onexbet_path"])
        self.assertIn("Resultado final", g_soc["rushbet_path"])
        g_mma = get_exact_bet_guide("mma_mixed_martial_arts", "Fighter A", "Fighter B", "Fighter B")
        self.assertIn("Moneyline", g_mma["rushbet_path"])

    def test_parlay_generator(self):
        wl = [
            {"event_id": "e1", "sport_key": "mma_mixed_martial_arts", "sport_title": "MMA",
             "home_team": "A", "away_team": "B", "commence_time": "2026-12-13T01:00:00Z",
             "selection": "A", "fair_prob": 0.68, "sharp_odds": 1.45, "onexbet_odds": 1.48,
             "rushbet_min_odds": 1.515, "integrity_status": "SAFE"},
            {"event_id": "e2", "sport_key": "soccer_spain_la_liga", "sport_title": "La Liga",
             "home_team": "C", "away_team": "D", "commence_time": "2026-12-13T02:00:00Z",
             "selection": "C", "fair_prob": 0.62, "sharp_odds": 1.58, "onexbet_odds": 1.62,
             "rushbet_min_odds": 1.661, "integrity_status": "SAFE"},
            {"event_id": "e3", "sport_key": "baseball_mlb", "sport_title": "MLB",
             "home_team": "E", "away_team": "F", "commence_time": "2026-12-13T03:00:00Z",
             "selection": "F", "fair_prob": 0.48, "sharp_odds": 2.02, "onexbet_odds": 2.15,
             "rushbet_min_odds": 2.146, "integrity_status": "SAFE"},
        ]
        parlays = generate_daily_parlays(wl, [], 1000000)
        self.assertGreaterEqual(len(parlays), 1)
        self.assertGreaterEqual(len(parlays[0]["legs"]), 2)

    def test_daily_and_weekly_analytics(self):
        recs = [
            {"status": "WON", "simulated_stake_cop": 20000, "profit_cop": 18000, "clv_pct": 2.5,
             "settled_at": "2026-12-12T20:00:00Z", "commence_time": "2026-12-12T18:00:00Z"},
            {"status": "LOST", "simulated_stake_cop": 15000, "profit_cop": -15000, "clv_pct": 1.1,
             "settled_at": "2026-12-12T22:00:00Z", "commence_time": "2026-12-12T20:00:00Z"},
        ]
        daily = build_daily_summary(recs)
        weekly = build_weekly_summary(recs, 1000000)
        self.assertEqual(len(daily), 1)
        self.assertEqual(daily[0]["profit_cop"], 3000)
        self.assertEqual(len(weekly), 1)
        self.assertEqual(weekly[0]["ending_bankroll_cop"], 1003000)


if __name__ == "__main__":
    unittest.main()
