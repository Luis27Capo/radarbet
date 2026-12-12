"""Cliente para The Odds API v4 con Gestor Inteligente de Cuota (500 créditos/mes gratis)."""

import calendar
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
import requests

import config
from src.database import Database
from src.integrity_filter import is_whitelisted_sport


class OddsAPIClient:
    def __init__(self, db: Database, api_key: str = config.ODDS_API_KEY):
        self.db = db
        self.api_key = api_key
        self.session = requests.Session()

    def _check_key(self) -> None:
        if not self.api_key:
            raise ValueError(
                "Falta ODDS_API_KEY. Regístrate gratis en https://the-odds-api.com/ y agrégala en .env o GitHub Secrets."
            )

    def daily_credit_budget(self) -> int:
        """Calcula cuántos créditos podemos gastar hoy para no agotar los 500/mes."""
        now = datetime.now(timezone.utc)
        days_in_month = calendar.monthrange(now.year, now.month)[1]
        days_left = max(1, days_in_month - now.day + 1)

        remaining = self.db.get_last_known_credits_remaining()
        if remaining is None:
            remaining = config.MONTHLY_CREDIT_LIMIT

        usable = max(0, remaining - config.RESERVE_CREDITS)
        return max(1, usable // days_left)

    def can_spend_credits(self, cost: int = 1, is_settlement: bool = False) -> bool:
        remaining = self.db.get_last_known_credits_remaining()
        if remaining is not None and remaining <= (2 if is_settlement else config.RESERVE_CREDITS):
            return False
        if is_settlement:
            return True
        used_today = self.db.get_credits_used_today()
        return (used_today + cost) <= self.daily_credit_budget()

    def get_active_whitelisted_sports(self) -> List[Dict[str, Any]]:
        """
        Consulta /v4/sports (0 CRÉDITOS) y devuelve solo competencias Tier-1 activas hoy.
        """
        self._check_key()
        url = f"{config.ODDS_API_BASE_URL}/sports"
        resp = self.session.get(url, params={"apiKey": self.api_key}, timeout=20)
        resp.raise_for_status()
        sports = resp.json()

        active = []
        for sp in sports:
            if not sp.get("active", False):
                continue
            if sp.get("has_outrights", False):
                continue
            if is_whitelisted_sport(sp["key"], sp.get("title", "")):
                active.append(sp)
        return active

    def get_odds(self, sport_key: str) -> Tuple[List[Dict[str, Any]], int]:
        """Obtiene cuotas pre-partido (1 crédito por deporte)."""
        self._check_key()
        if not self.can_spend_credits(cost=1, is_settlement=False):
            return [], self.db.get_last_known_credits_remaining() or 0

        url = f"{config.ODDS_API_BASE_URL}/sports/{sport_key}/odds"
        params = {
            "apiKey": self.api_key,
            "regions": config.REGION,
            "markets": config.MARKET,
            "oddsFormat": "decimal",
            "bookmakers": f"{config.SHARP_BOOKMAKER},{config.BACKUP_SHARP_BOOKMAKER},{config.TARGET_SOFT_BOOKMAKER}",
        }
        resp = self.session.get(url, params=params, timeout=25)
        resp.raise_for_status()
        remaining = resp.headers.get("x-requests-remaining")
        rem_int = int(remaining) if remaining and remaining.isdigit() else None
        self.db.log_api_usage("odds", sport_key, 1, rem_int)
        return resp.json(), (rem_int if rem_int is not None else 0)

    def get_scores(self, sport_key: str, days_from: int = 3) -> List[Dict[str, Any]]:
        """Obtiene resultados finales para liquidar apuestas simuladas (2 créditos con daysFrom)."""
        self._check_key()
        if not self.can_spend_credits(cost=2, is_settlement=True):
            return []

        url = f"{config.ODDS_API_BASE_URL}/sports/{sport_key}/scores"
        params = {
            "apiKey": self.api_key,
            "daysFrom": days_from,
        }
        resp = self.session.get(url, params=params, timeout=25)
        resp.raise_for_status()
        remaining = resp.headers.get("x-requests-remaining")
        rem_int = int(remaining) if remaining and remaining.isdigit() else None
        self.db.log_api_usage("scores", sport_key, 2, rem_int)
        return resp.json()
