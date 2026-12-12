"""Capa de persistencia en SQLite v2.0 con migración automática segura."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import config


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Database:
    def __init__(self, db_path: Path = config.DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()
        self._migrate_schema()

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS odds_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL,
                sport_key TEXT NOT NULL,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                commence_time TEXT NOT NULL,
                bookmaker TEXT NOT NULL,
                outcome_name TEXT NOT NULL,
                odds REAL NOT NULL,
                fair_prob REAL,
                captured_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_snap_event_book
                ON odds_snapshots(event_id, bookmaker, outcome_name, captured_at);

            CREATE TABLE IF NOT EXISTS recommendations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL,
                sport_key TEXT NOT NULL,
                sport_title TEXT NOT NULL,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                commence_time TEXT NOT NULL,
                selection TEXT NOT NULL,
                bookmaker TEXT NOT NULL,
                recommended_odds REAL NOT NULL,
                sharp_odds REAL NOT NULL,
                fair_prob REAL NOT NULL,
                fair_odds REAL NOT NULL,
                ev_pct REAL NOT NULL,
                kelly_pct REAL NOT NULL,
                simulated_stake_cop REAL NOT NULL,
                rushbet_min_odds REAL NOT NULL,
                integrity_status TEXT NOT NULL,
                integrity_note TEXT,
                confidence_stars INTEGER DEFAULT 3,
                closing_sharp_odds REAL,
                closing_fair_prob REAL,
                clv_pct REAL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                result_score TEXT,
                profit_cop REAL DEFAULT 0.0,
                created_at TEXT NOT NULL,
                settled_at TEXT,
                notified INTEGER NOT NULL DEFAULT 0,
                UNIQUE(event_id, selection, bookmaker)
            );

            CREATE TABLE IF NOT EXISTS rushbet_watchlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT NOT NULL,
                sport_key TEXT NOT NULL,
                sport_title TEXT NOT NULL,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                commence_time TEXT NOT NULL,
                selection TEXT NOT NULL,
                sharp_odds REAL NOT NULL,
                fair_prob REAL NOT NULL,
                rushbet_min_odds REAL NOT NULL,
                onexbet_odds REAL,
                onexbet_ev_pct REAL,
                integrity_status TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(event_id, selection)
            );

            CREATE TABLE IF NOT EXISTS learning_state (
                sport_key TEXT PRIMARY KEY,
                sport_title TEXT NOT NULL,
                total_bets INTEGER NOT NULL DEFAULT 0,
                wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0,
                roi_pct REAL NOT NULL DEFAULT 0.0,
                avg_clv_pct REAL NOT NULL DEFAULT 0.0,
                brier_score REAL NOT NULL DEFAULT 0.25,
                adaptive_min_ev REAL NOT NULL DEFAULT 0.03,
                adaptive_kelly_mult REAL NOT NULL DEFAULT 1.0,
                insight TEXT NOT NULL DEFAULT 'Recopilando muestra inicial.',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS api_usage_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                endpoint TEXT NOT NULL,
                sport_key TEXT,
                credits_used INTEGER NOT NULL,
                credits_remaining INTEGER,
                called_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def _migrate_schema(self) -> None:
        """Agrega columnas nuevas de la v2.0 sin perder datos previos de v1.0."""
        migrations = [
            ("recommendations", "confidence_stars", "INTEGER DEFAULT 3"),
            ("rushbet_watchlist", "onexbet_odds", "REAL"),
            ("rushbet_watchlist", "onexbet_ev_pct", "REAL"),
        ]
        for table, col, col_def in migrations:
            cols = {
                row["name"]
                for row in self.conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            if col not in cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # --- Bot metadata (heartbeat tracking) ---
    def get_meta(self, key: str) -> Optional[str]:
        row = self.conn.execute("SELECT value FROM bot_meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            """
            INSERT INTO bot_meta (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, utc_now_iso()),
        )
        self.conn.commit()

    # --- Snapshots & Quota ---
    def save_snapshot(
        self,
        event_id: str,
        sport_key: str,
        home_team: str,
        away_team: str,
        commence_time: str,
        bookmaker: str,
        outcome_name: str,
        odds: float,
        fair_prob: Optional[float],
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO odds_snapshots (
                event_id, sport_key, home_team, away_team, commence_time,
                bookmaker, outcome_name, odds, fair_prob, captured_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id, sport_key, home_team, away_team, commence_time,
                bookmaker, outcome_name, odds, fair_prob, utc_now_iso(),
            ),
        )
        self.conn.commit()

    def get_previous_sharp_prob(
        self, event_id: str, outcome_name: str, bookmaker: str = config.SHARP_BOOKMAKER
    ) -> Optional[float]:
        row = self.conn.execute(
            """
            SELECT fair_prob FROM odds_snapshots
            WHERE event_id = ? AND outcome_name = ? AND bookmaker = ? AND fair_prob IS NOT NULL
            ORDER BY captured_at DESC LIMIT 1
            """,
            (event_id, outcome_name, bookmaker),
        ).fetchone()
        return float(row["fair_prob"]) if row else None

    def get_latest_sharp_snapshot(
        self, event_id: str, outcome_name: str
    ) -> Optional[Dict[str, Any]]:
        row = self.conn.execute(
            """
            SELECT odds, fair_prob, captured_at FROM odds_snapshots
            WHERE event_id = ? AND outcome_name = ?
              AND bookmaker IN (?, ?) AND fair_prob IS NOT NULL
            ORDER BY captured_at DESC LIMIT 1
            """,
            (event_id, outcome_name, config.SHARP_BOOKMAKER, config.BACKUP_SHARP_BOOKMAKER),
        ).fetchone()
        return dict(row) if row else None

    def log_api_usage(
        self, endpoint: str, sport_key: str, credits_used: int, credits_remaining: Optional[int]
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO api_usage_log (endpoint, sport_key, credits_used, credits_remaining, called_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (endpoint, sport_key, credits_used, credits_remaining, utc_now_iso()),
        )
        self.conn.commit()

    def get_last_known_credits_remaining(self) -> Optional[int]:
        row = self.conn.execute(
            """
            SELECT credits_remaining FROM api_usage_log
            WHERE credits_remaining IS NOT NULL
            ORDER BY called_at DESC LIMIT 1
            """
        ).fetchone()
        return int(row["credits_remaining"]) if row else None

    def get_credits_used_today(self) -> int:
        today_prefix = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        row = self.conn.execute(
            "SELECT COALESCE(SUM(credits_used), 0) AS total FROM api_usage_log WHERE called_at LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()
        return int(row["total"]) if row else 0

    # --- Recommendations & Watchlist ---
    def upsert_recommendation(self, rec: Dict[str, Any]) -> bool:
        existing = self.conn.execute(
            "SELECT id FROM recommendations WHERE event_id = ? AND selection = ? AND bookmaker = ?",
            (rec["event_id"], rec["selection"], rec["bookmaker"]),
        ).fetchone()
        if existing:
            return False

        self.conn.execute(
            """
            INSERT INTO recommendations (
                event_id, sport_key, sport_title, home_team, away_team, commence_time,
                selection, bookmaker, recommended_odds, sharp_odds, fair_prob, fair_odds,
                ev_pct, kelly_pct, simulated_stake_cop, rushbet_min_odds,
                integrity_status, integrity_note, confidence_stars, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec["event_id"], rec["sport_key"], rec["sport_title"],
                rec["home_team"], rec["away_team"], rec["commence_time"],
                rec["selection"], rec["bookmaker"], rec["recommended_odds"],
                rec["sharp_odds"], rec["fair_prob"], rec["fair_odds"],
                rec["ev_pct"], rec["kelly_pct"], rec["simulated_stake_cop"],
                rec["rushbet_min_odds"], rec["integrity_status"],
                rec.get("integrity_note", ""), int(rec.get("confidence_stars", 3)),
                utc_now_iso(),
            ),
        )
        self.conn.commit()
        return True

    def upsert_rushbet_watch(self, item: Dict[str, Any]) -> None:
        self.conn.execute(
            """
            INSERT INTO rushbet_watchlist (
                event_id, sport_key, sport_title, home_team, away_team, commence_time,
                selection, sharp_odds, fair_prob, rushbet_min_odds,
                onexbet_odds, onexbet_ev_pct, integrity_status, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(event_id, selection) DO UPDATE SET
                sharp_odds = excluded.sharp_odds,
                fair_prob = excluded.fair_prob,
                rushbet_min_odds = excluded.rushbet_min_odds,
                onexbet_odds = excluded.onexbet_odds,
                onexbet_ev_pct = excluded.onexbet_ev_pct,
                integrity_status = excluded.integrity_status,
                updated_at = excluded.updated_at
            """,
            (
                item["event_id"], item["sport_key"], item["sport_title"],
                item["home_team"], item["away_team"], item["commence_time"],
                item["selection"], item["sharp_odds"], item["fair_prob"],
                item["rushbet_min_odds"], item.get("onexbet_odds"),
                item.get("onexbet_ev_pct"), item["integrity_status"], utc_now_iso(),
            ),
        )
        self.conn.commit()

    def cleanup_expired_watchlist(self) -> int:
        now = utc_now_iso()
        cur = self.conn.execute("DELETE FROM rushbet_watchlist WHERE commence_time < ?", (now,))
        self.conn.commit()
        return cur.rowcount

    def mark_notified(self, rec_id: int) -> None:
        self.conn.execute("UPDATE recommendations SET notified = 1 WHERE id = ?", (rec_id,))
        self.conn.commit()

    def get_unnotified_recommendations(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM recommendations WHERE notified = 0 AND status = 'PENDING' ORDER BY ev_pct DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def get_pending_recommendations(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM recommendations WHERE status = 'PENDING' ORDER BY commence_time ASC"
        ).fetchall()
        return [dict(r) for r in rows]

    def get_settled_recommendations(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM recommendations WHERE status IN ('WON', 'LOST', 'VOID') ORDER BY settled_at ASC, id ASC"
        ).fetchall()
        return [dict(r) for r in rows]

    def get_upcoming_rushbet_watchlist(self, limit: int = 35) -> List[Dict[str, Any]]:
        now = utc_now_iso()
        rows = self.conn.execute(
            """
            SELECT * FROM rushbet_watchlist
            WHERE commence_time >= ?
            ORDER BY commence_time ASC, fair_prob DESC
            LIMIT ?
            """,
            (now, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def settle_recommendation(
        self,
        rec_id: int,
        status: str,
        result_score: str,
        profit_cop: float,
        closing_sharp_odds: Optional[float],
        closing_fair_prob: Optional[float],
        clv_pct: Optional[float],
    ) -> None:
        self.conn.execute(
            """
            UPDATE recommendations
            SET status = ?, result_score = ?, profit_cop = ?,
                closing_sharp_odds = ?, closing_fair_prob = ?, clv_pct = ?,
                settled_at = ?
            WHERE id = ?
            """,
            (
                status, result_score, profit_cop,
                closing_sharp_odds, closing_fair_prob, clv_pct,
                utc_now_iso(), rec_id,
            ),
        )
        self.conn.commit()

    # --- Learning State ---
    def get_learning_state(self, sport_key: str) -> Optional[Dict[str, Any]]:
        row = self.conn.execute(
            "SELECT * FROM learning_state WHERE sport_key = ?", (sport_key,)
        ).fetchone()
        return dict(row) if row else None

    def get_all_learning_states(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM learning_state ORDER BY total_bets DESC, roi_pct DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def upsert_learning_state(self, state: Dict[str, Any]) -> None:
        self.conn.execute(
            """
            INSERT INTO learning_state (
                sport_key, sport_title, total_bets, wins, losses, roi_pct,
                avg_clv_pct, brier_score, adaptive_min_ev, adaptive_kelly_mult,
                insight, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sport_key) DO UPDATE SET
                sport_title = excluded.sport_title,
                total_bets = excluded.total_bets,
                wins = excluded.wins,
                losses = excluded.losses,
                roi_pct = excluded.roi_pct,
                avg_clv_pct = excluded.avg_clv_pct,
                brier_score = excluded.brier_score,
                adaptive_min_ev = excluded.adaptive_min_ev,
                adaptive_kelly_mult = excluded.adaptive_kelly_mult,
                insight = excluded.insight,
                updated_at = excluded.updated_at
            """,
            (
                state["sport_key"], state["sport_title"], state["total_bets"],
                state["wins"], state["losses"], state["roi_pct"],
                state["avg_clv_pct"], state["brier_score"],
                state["adaptive_min_ev"], state["adaptive_kelly_mult"],
                state["insight"], utc_now_iso(),
            ),
        )
        self.conn.commit()

    def get_current_simulated_bankroll(self) -> float:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(profit_cop), 0.0) AS net FROM recommendations WHERE status IN ('WON', 'LOST', 'VOID')"
        ).fetchone()
        net = float(row["net"]) if row else 0.0
        return max(10000.0, config.INITIAL_BANKROLL_COP + net)
