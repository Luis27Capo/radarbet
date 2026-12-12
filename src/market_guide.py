"""Mapeo exacto de mercados para evitar confusiones al elegir la opción en 1xBet y RushBet."""

from typing import Dict


def get_exact_bet_guide(
    sport_key: str,
    home_team: str,
    away_team: str,
    selection: str,
) -> Dict[str, str]:
    """
    Devuelve las instrucciones exactas del mercado y botón a pulsar en 1xBet y RushBet
    para la selección `h2h` (ganador) de cada deporte Tier-1.
    """
    sk = (sport_key or "").lower()
    sel = selection.strip()
    is_home = sel.lower() == (home_team or "").strip().lower()
    is_draw = sel.lower() in ("draw", "empate", "x")

    if sk.startswith("soccer_"):
        if is_draw:
            return {
                "market_label": "Resultado Final 90 min (1X2)",
                "onexbet_path": "Tiempo reglamentario → 1X2 → X (Empate)",
                "rushbet_path": "Tiempo reglamentario → Resultado final (1X2) → Empate",
                "rule_note": "Solo cuenta el tiempo reglamentario (90 min + reposición). No incluye prórroga ni penales.",
            }
        side_1x = f"1 ({sel})" if is_home else f"2 ({sel})"
        return {
            "market_label": "Resultado Final 90 min (1X2)",
            "onexbet_path": f"Tiempo reglamentario → 1X2 → {side_1x}",
            "rushbet_path": f"Tiempo reglamentario → Resultado final (1X2) → {sel}",
            "rule_note": "Solo tiempo reglamentario (90 min + reposición). NO elegir 'Clasifica' ni 'Empate no acción'.",
        }

    if sk.startswith("mma_") or "ufc" in sk:
        side_1x = f"W1 ({sel})" if is_home else f"W2 ({sel})"
        return {
            "market_label": "Ganador del Combate (Moneyline)",
            "onexbet_path": f"Resultado del combate → Ganador → {side_1x}",
            "rushbet_path": f"Ganador del combate (Moneyline) → {sel}",
            "rule_note": "Gana por KO, sumisión o decisión. NO elegir 'Método de victoria' ni 'Asaltos'.",
        }

    if sk.startswith("tennis_"):
        side_1x = f"W1 ({sel})" if is_home else f"W2 ({sel})"
        return {
            "market_label": "Ganador del Partido (1-2)",
            "onexbet_path": f"Partido completo → Ganador → {side_1x}",
            "rushbet_path": f"Ganador del partido → {sel}",
            "rule_note": "Partido completo. NO elegir 'Ganador del 1er set' ni 'Hándicap de juegos'.",
        }

    if sk.startswith("baseball_"):
        side_1x = f"W1 ({sel})" if is_home else f"W2 ({sel})"
        return {
            "market_label": "Ganador del Partido (Moneyline)",
            "onexbet_path": f"Partido completo (incluye entradas extra) → {side_1x}",
            "rushbet_path": f"Línea de dinero (Moneyline) → {sel}",
            "rule_note": "Incluye extra innings. NO elegir 'Run Line (-1.5)' ni 'Primeras 5 entradas (F5)'.",
        }

    return {
        "market_label": "Ganador del Evento (H2H)",
        "onexbet_path": f"Mercado principal (Ganador) → {sel}",
        "rushbet_path": f"Resultado / Ganador → {sel}",
        "rule_note": "Mercado principal pre-partido únicamente.",
    }
