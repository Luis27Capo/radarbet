"""Resúmenes históricos diarios y semanales en hora de Colombia (COT) para medir crecimiento y aprendizaje."""

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List

import config


def _to_colombia_dt(iso_utc: str) -> datetime:
    dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
    return dt + timedelta(hours=config.COLOMBIA_UTC_OFFSET_HOURS)


def build_daily_summary(
    all_recs: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Agrupa recomendaciones y resultados por día (hora Colombia) con nota de aprendizaje diario."""
    by_day: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in all_recs:
        ref_ts = r.get("settled_at") or r.get("commence_time") or r.get("created_at")
        if not ref_ts:
            continue
        day_key = _to_colombia_dt(ref_ts).strftime("%Y-%m-%d")
        by_day[day_key].append(r)

    rows = []
    for day in sorted(by_day.keys(), reverse=True):
        items = by_day[day]
        wins = sum(1 for x in items if x["status"] == "WON")
        losses = sum(1 for x in items if x["status"] == "LOST")
        pending = sum(1 for x in items if x["status"] == "PENDING")
        graded = [x for x in items if x["status"] in ("WON", "LOST")]
        staked = sum(float(x["simulated_stake_cop"]) for x in graded)
        profit = sum(float(x["profit_cop"]) for x in graded)
        roi = round((profit / staked) * 100.0, 1) if staked > 0 else 0.0
        clvs = [float(x["clv_pct"]) for x in graded if x.get("clv_pct") is not None]
        avg_clv = round(sum(clvs) / len(clvs), 2) if clvs else 0.0

        if not graded:
            lesson = f"{pending} pick(s) en seguimiento hoy; esperando cierre oficial para evaluar CLV."
        elif profit > 0 and avg_clv >= 0:
            lesson = f"Día sólido: +{roi:.1f}% ROI respaldado por CLV positivo ({avg_clv:+.2f}%)."
        elif profit <= 0 and avg_clv > 0:
            lesson = f"Varianza normal: resultado negativo, pero vencimos el cierre (CLV {avg_clv:+.2f}%)."
        elif profit > 0 and avg_clv < 0:
            lesson = f"Ganancia con suerte de corto plazo (CLV {avg_clv:+.2f}%); mantener filtro estricto."
        else:
            lesson = f"Día de ajuste: revisar timing y ligas (CLV {avg_clv:+.2f}%, ROI {roi:+.1f}%)."

        rows.append(
            {
                "date": day,
                "total": len(items),
                "wins": wins,
                "losses": losses,
                "pending": pending,
                "profit_cop": round(profit, 0),
                "roi_pct": roi,
                "avg_clv_pct": avg_clv,
                "lesson": lesson,
            }
        )
    return rows


def build_weekly_summary(
    settled_recs: List[Dict[str, Any]],
    initial_bankroll: float = config.INITIAL_BANKROLL_COP,
) -> List[Dict[str, Any]]:
    """Agrupa resultados liquidados por semana ISO con evolución histórica de banca."""
    by_week: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in settled_recs:
        if r["status"] not in ("WON", "LOST"):
            continue
        ref_ts = r.get("settled_at") or r.get("commence_time")
        if not ref_ts:
            continue
        dt = _to_colombia_dt(ref_ts)
        iso_year, iso_week, _ = dt.isocalendar()
        week_key = f"{iso_year}-S{iso_week:02d}"
        by_week[week_key].append(r)

    running_bankroll = initial_bankroll
    weeks = []
    for wk in sorted(by_week.keys()):
        items = by_week[wk]
        wins = sum(1 for x in items if x["status"] == "WON")
        losses = sum(1 for x in items if x["status"] == "LOST")
        total = wins + losses
        staked = sum(float(x["simulated_stake_cop"]) for x in items)
        profit = sum(float(x["profit_cop"]) for x in items)
        roi = round((profit / staked) * 100.0, 1) if staked > 0 else 0.0
        win_rate = round((wins / total) * 100.0, 1) if total > 0 else 0.0
        clvs = [float(x["clv_pct"]) for x in items if x.get("clv_pct") is not None]
        avg_clv = round(sum(clvs) / len(clvs), 2) if clvs else 0.0
        running_bankroll += profit

        weeks.append(
            {
                "week": wk,
                "total": total,
                "wins": wins,
                "losses": losses,
                "win_rate": win_rate,
                "profit_cop": round(profit, 0),
                "roi_pct": roi,
                "avg_clv_pct": avg_clv,
                "ending_bankroll_cop": round(running_bankroll, 0),
            }
        )
    return list(reversed(weeks))
