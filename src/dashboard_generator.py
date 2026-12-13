"""Genera la App Web Móvil Moderna v2.2 (docs/index.html + manifest.json) — 100% ligera, sin lag y con JS verificado."""

import json
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Any, Dict, List

import config
from src.analytics import build_daily_summary, build_weekly_summary
from src.database import Database
from src.market_guide import get_exact_bet_guide
from src.math_engine import calculate_drawdown_and_streak
from src.parlay_engine import generate_daily_parlays


def _format_colombia_dt(iso_utc: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
        col = dt + timedelta(hours=config.COLOMBIA_UTC_OFFSET_HOURS)
        return col.strftime("%d/%m %I:%M %p COT")
    except Exception:
        return iso_utc


def _build_bankroll_svg(settled: List[Dict[str, Any]]) -> str:
    points = [config.INITIAL_BANKROLL_COP]
    running = config.INITIAL_BANKROLL_COP
    for row in settled:
        running += float(row["profit_cop"])
        points.append(running)

    if len(points) < 2:
        return (
            '<div class="empty-chart">Aún no hay apuestas liquidadas para graficar la curva de banca. '
            'Cuando terminen los primeros partidos recomendados, verás aquí tu crecimiento en COP.</div>'
        )

    width, height, pad = 640, 210, 28
    min_v = min(points) * 0.985
    max_v = max(points) * 1.015
    span = max(1.0, max_v - min_v)

    coords = []
    for idx, val in enumerate(points):
        x = pad + (idx / (len(points) - 1)) * (width - 2 * pad)
        y = height - pad - ((val - min_v) / span) * (height - 2 * pad)
        coords.append(f"{x:.1f},{y:.1f}")

    base_y = height - pad - ((config.INITIAL_BANKROLL_COP - min_v) / span) * (height - 2 * pad)
    stroke_color = "#10b981" if points[-1] >= config.INITIAL_BANKROLL_COP else "#ef4444"
    polyline = " ".join(coords)

    return f"""
    <svg viewBox="0 0 {width} {height}" class="bankroll-svg" role="img" aria-label="Evolución de banca simulada">
      <line x1="{pad}" y1="{base_y:.1f}" x2="{width - pad}" y2="{base_y:.1f}"
            stroke="#64748b" stroke-dasharray="4 4" stroke-width="1" />
      <polyline fill="none" stroke="{stroke_color}" stroke-width="3" stroke-linecap="round"
                stroke-linejoin="round" points="{polyline}" />
      <text x="{pad}" y="16" fill="#94a3b8" font-size="11">Máx: ${max(points):,.0f} COP</text>
      <text x="{width - pad}" y="16" text-anchor="end" fill="{stroke_color}" font-size="11" font-weight="bold">
        Actual: ${points[-1]:,.0f} COP
      </text>
      <text x="{pad}" y="{height - 6}" fill="#94a3b8" font-size="11">Inicio: ${config.INITIAL_BANKROLL_COP:,.0f} COP</text>
    </svg>
    """


def _write_manifest(docs_dir: Path) -> None:
    manifest = {
        "name": "ValueBet Scanner Colombia",
        "short_name": "ValueBet CO",
        "description": "Escáner +EV Tier-1 para 1xBet y RushBet con Parleys, Balance Diario/Semanal y Aprendizaje.",
        "start_url": "./index.html",
        "display": "standalone",
        "background_color": "#0b1120",
        "theme_color": "#0b1120",
    }
    (docs_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def generate_dashboard(db: Database, output_path: Path = config.DASHBOARD_PATH) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _write_manifest(output_path.parent)

    pending = db.get_pending_recommendations()
    settled = db.get_settled_recommendations()
    all_recs = pending + settled
    watchlist = db.get_upcoming_rushbet_watchlist(limit=40)
    learning = db.get_all_learning_states()

    bankroll = db.get_current_simulated_bankroll()
    net_profit = bankroll - config.INITIAL_BANKROLL_COP
    graded = [r for r in settled if r["status"] in ("WON", "LOST")]
    total_settled = len(settled)
    wins = sum(1 for r in graded if r["status"] == "WON")
    win_rate = (wins / len(graded) * 100.0) if graded else 0.0
    total_staked = sum(float(r["simulated_stake_cop"]) for r in graded)
    roi_pct = (net_profit / total_staked * 100.0) if total_staked > 0 else 0.0
    clvs = [float(r["clv_pct"]) for r in graded if r["clv_pct"] is not None]
    avg_clv = (sum(clvs) / len(clvs)) if clvs else 0.0
    max_dd, streak = calculate_drawdown_and_streak(config.INITIAL_BANKROLL_COP, settled)

    daily_summary = build_daily_summary(all_recs)
    weekly_summary = build_weekly_summary(settled, config.INITIAL_BANKROLL_COP)
    parlays = generate_daily_parlays(watchlist, pending, bankroll)

    credits_rem = db.get_last_known_credits_remaining()
    credits_label = f"{credits_rem}/{config.MONTHLY_CREDIT_LIMIT}" if credits_rem is not None else "Demo"
    now_col = datetime.now(timezone.utc) + timedelta(hours=config.COLOMBIA_UTC_OFFSET_HOURS)
    updated_at = now_col.strftime("%d/%m/%Y %I:%M %p COT")

    all_sports = sorted({item["sport_title"] for item in (pending + watchlist)})
    filter_buttons = ['<button type="button" class="chip active" data-sport-filter="ALL">Todos</button>']
    for sp in all_sports:
        safe_sp = escape(sp, quote=True)
        filter_buttons.append(
            f'<button type="button" class="chip" data-sport-filter="{safe_sp}">{safe_sp}</button>'
        )
    filters_html = "".join(filter_buttons)

    # --- 1. Tarjetas de recomendaciones simples +EV ---
    pending_cards = []
    for r in pending:
        badge_cls = "badge-safe" if r["integrity_status"] == "SAFE" else "badge-warn"
        badge_txt = "Limpio Tier-1" if r["integrity_status"] == "SAFE" else "Revisar Noticias"
        stars_n = int(r.get("confidence_stars") or 3)
        stars_str = "★" * stars_n + "☆" * (5 - stars_n)
        hora_col = _format_colombia_dt(r["commence_time"])
        sp_attr = escape(r["sport_title"], quote=True)
        search_txt = escape(f"{r['sport_title']} {r['home_team']} {r['away_team']} {r['selection']}".lower(), quote=True)
        guide = get_exact_bet_guide(r["sport_key"], r["home_team"], r["away_team"], r["selection"])

        pending_cards.append(
            f"""
            <article class="card filterable" data-sport="{sp_attr}" data-search="{search_txt}">
              <div class="card-top">
                <span class="sport-tag">{sp_attr} · <span class="stars">{stars_str}</span></span>
                <span class="badge {badge_cls}">{badge_txt}</span>
              </div>
              <h3>{escape(r['home_team'])} vs {escape(r['away_team'])}</h3>
              <p class="meta">🕒 {hora_col} · <span class="countdown" data-time="{escape(r['commence_time'], quote=True)}"></span></p>
              <div class="pick-highlight">
                <div>
                  <small>{escape(guide['market_label'])}</small>
                  <strong>{escape(r['selection'])}</strong>
                </div>
                <div class="ev-pill">+{r['ev_pct']:.2f}% EV</div>
              </div>
              <div class="guide-box">
                <div><span class="plat-1x">1xBet</span> {escape(guide['onexbet_path'])}</div>
                <div><span class="plat-rb">RushBet</span> {escape(guide['rushbet_path'])}</div>
                <small class="guide-rule">📌 {escape(guide['rule_note'])}</small>
              </div>
              <div class="grid-metrics">
                <div><span>1xBet</span><strong>@{r['recommended_odds']:.2f}</strong></div>
                <div><span>Pinnacle</span><strong>@{r['sharp_odds']:.2f}</strong></div>
                <div><span>RushBet mín.</span><strong class="accent">≥ @{r['rushbet_min_odds']:.2f}</strong></div>
                <div><span>Stake Kelly</span><strong>${r['simulated_stake_cop']:,.0f}</strong></div>
              </div>
              <div class="rush-calc">
                <label>🇨🇴 Probar cuota real de RushBet:</label>
                <div class="rush-calc-row">
                  <input class="rush-input" type="number" step="0.01" min="1.01"
                         placeholder="Ej: {r['rushbet_min_odds']:.2f}"
                         data-mode="full" data-prob="{r['fair_prob']:.6f}" data-bankroll="{bankroll:.2f}" />
                  <span class="rush-out">Escribe la cuota de RushBet</span>
                </div>
              </div>
            </article>
            """
        )

    pending_html = (
        "".join(pending_cards)
        if pending_cards
        else '<div class="empty-state">No hay apuestas simples con +EV ≥ 3% en 1xBet en este minuto. Revisa los <b>Parleys Recomendados</b> y el <b>Radar RushBet</b> justo abajo.</div>'
    )

    # --- 2. Parleys Recomendados del Día ---
    parlay_cards = []
    for p in parlays:
        ev_cls = "ev-pill" if p["combined_ev_pct"] >= 0 else "ev-pill-neutral"
        ev_sign = "+" if p["combined_ev_pct"] >= 0 else ""
        odd_label = "Cuota 1xBet" if p.get("has_exact_onexbet") else "Cuota est."
        legs_html = []
        for idx, lg in enumerate(p["legs"], 1):
            odd_str = f"@{lg['onexbet_odds']:.2f}" if lg.get("onexbet_odds") else f"~@{lg['sharp_odds']:.2f}"
            legs_html.append(
                f"""
                <div class="parlay-leg">
                  <div class="leg-head">
                    <strong>{idx}. {escape(lg['selection'])}</strong>
                    <span class="leg-odd">{odd_str} · {lg['fair_prob']*100:.0f}%</span>
                  </div>
                  <div class="muted-xs">{escape(lg['match'])} ({escape(lg['sport_title'])}) · {_format_colombia_dt(lg['commence_time'])}</div>
                  <div class="leg-paths">
                    <span><b>1xBet:</b> {escape(lg['onexbet_path'])}</span><br>
                    <span><b>RushBet:</b> {escape(lg['rushbet_path'])}</span>
                  </div>
                </div>
                """
            )
        parlay_cards.append(
            f"""
            <article class="card parlay-card">
              <div class="card-top">
                <span class="sport-tag">🎟️ {escape(p['name'])}</span>
                <span class="{ev_cls}">EV {ev_sign}{p['combined_ev_pct']:.1f}%</span>
              </div>
              <p class="meta">{escape(p['profile'])} · {len(p['legs'])} eventos independientes</p>
              <div class="parlay-legs">{"".join(legs_html)}</div>
              <div class="grid-metrics">
                <div><span>{odd_label}</span><strong>@{p['combined_onexbet_odds']:.2f}</strong></div>
                <div><span>RushBet mín.</span><strong class="accent">≥ @{p['rushbet_min_combined_odds']:.2f}</strong></div>
                <div><span>Prob. combinada</span><strong>{p['combined_prob_pct']:.1f}%</strong></div>
                <div><span>Stake sugerido</span><strong>${p['suggested_stake_cop']:,.0f}</strong></div>
              </div>
            </article>
            """
        )
    parlays_html = (
        "".join(parlay_cards)
        if parlay_cards
        else '<div class="empty-state">Se necesitan al menos 2 partidos próximos limpios en el radar para armar los parleys del día.</div>'
    )

    # --- 3. Radar RushBet ---
    rushbet_rows = []
    for w in watchlist:
        sp_attr = escape(w["sport_title"], quote=True)
        search_txt = escape(f"{w['sport_title']} {w['home_team']} {w['away_team']} {w['selection']}".lower(), quote=True)
        hora_col = _format_colombia_dt(w["commence_time"])
        ox_str = f"@{w['onexbet_odds']:.2f}" if w.get("onexbet_odds") else "—"
        guide = get_exact_bet_guide(w["sport_key"], w["home_team"], w["away_team"], w["selection"])
        rushbet_rows.append(
            f"""
            <tr class="filterable" data-sport="{sp_attr}" data-search="{search_txt}">
              <td>
                <strong>{escape(w['selection'])}</strong><br>
                <small>{escape(w['home_team'])} vs {escape(w['away_team'])}</small><br>
                <small class="muted-xs">{sp_attr} · {hora_col} (<span class="countdown" data-time="{escape(w['commence_time'], quote=True)}"></span>)</small>
                <div class="path-mini">🇨🇴 {escape(guide['rushbet_path'])}</div>
              </td>
              <td>{w['fair_prob']*100:.1f}%<br><small class="muted-xs">1xBet: {ox_str}</small></td>
              <td class="accent"><strong>≥ @{w['rushbet_min_odds']:.2f}</strong></td>
              <td>
                <input class="mini-input rush-input" type="number" step="0.01" min="1.01" placeholder="Cuota"
                       data-mode="mini" data-prob="{w['fair_prob']:.6f}" data-bankroll="{bankroll:.2f}" />
                <div class="mini-out"></div>
              </td>
            </tr>
            """
        )
    rushbet_html = "".join(rushbet_rows) or '<tr><td colspan="4">Sin partidos próximos en lista blanca.</td></tr>'

    # --- 4. Balance Diario ---
    daily_cards = []
    for d in daily_summary[:14]:
        p_cls = "status-won" if d["profit_cop"] >= 0 else "status-lost"
        p_sign = "+" if d["profit_cop"] >= 0 else ""
        daily_cards.append(
            f"""
            <article class="card">
              <div class="card-top">
                <span class="sport-tag">📅 {escape(d['date'])}</span>
                <span class="{p_cls}"><strong>{p_sign}${d['profit_cop']:,.0f} COP</strong></span>
              </div>
              <div class="grid-metrics">
                <div><span>Picks</span><strong>{d['total']} ({d['pending']} pend.)</strong></div>
                <div><span>Balance</span><strong>{d['wins']}G - {d['losses']}P</strong></div>
                <div><span>ROI Día</span><strong>{d['roi_pct']:+.1f}%</strong></div>
                <div><span>CLV Día</span><strong>{d['avg_clv_pct']:+.2f}%</strong></div>
              </div>
              <p class="insight-text">💡 {escape(d['lesson'])}</p>
            </article>
            """
        )
    daily_html = (
        "".join(daily_cards)
        if daily_cards
        else '<div class="empty-state">Todavía no hay balance diario registrado. En cuanto el bot recomiende y liquide picks, aquí verás el resumen de cada día y su aprendizaje.</div>'
    )

    # --- 5. Balance Semanal Histórico ---
    weekly_rows = []
    for wk in weekly_summary:
        p_cls = "status-won" if wk["profit_cop"] >= 0 else "status-lost"
        p_sign = "+" if wk["profit_cop"] >= 0 else ""
        weekly_rows.append(
            f"""
            <tr>
              <td><strong>{escape(wk['week'])}</strong><br><small>{wk['wins']}G - {wk['losses']}P ({wk['win_rate']:.0f}%)</small></td>
              <td class="{p_cls}"><strong>{p_sign}${wk['profit_cop']:,.0f}</strong><br><small>ROI {wk['roi_pct']:+.1f}%</small></td>
              <td>{wk['avg_clv_pct']:+.2f}%</td>
              <td><strong>${wk['ending_bankroll_cop']:,.0f}</strong></td>
            </tr>
            """
        )
    weekly_html = (
        "".join(weekly_rows)
        if weekly_rows
        else '<tr><td colspan="4">Aún no hay semanas liquidadas. Aquí se acumulará el crecimiento histórico semana a semana.</td></tr>'
    )

    # --- 6. Historial completo & Aprendizaje ---
    history_rows = []
    export_data = []
    for s in reversed(settled):
        if s["status"] == "WON":
            st_cls, st_lbl = "status-won", "GANADA"
        elif s["status"] == "VOID":
            st_cls, st_lbl = "status-void", "ANULADA"
        else:
            st_cls, st_lbl = "status-lost", "PERDIDA"
        p_sign = "+" if s["profit_cop"] >= 0 else ""
        clv_val = f"{s['clv_pct']:+.2f}%" if s["clv_pct"] is not None else "—"
        history_rows.append(
            f"""
            <tr>
              <td>
                <strong>{escape(s['selection'])}</strong><br>
                <small>{escape(s['sport_title'])} · {escape(s.get('result_score') or '')}</small>
              </td>
              <td>@{s['recommended_odds']:.2f}<br><small>EV +{s['ev_pct']:.1f}%</small></td>
              <td><span class="pill {st_cls}">{st_lbl}</span></td>
              <td class="{st_cls}"><strong>{p_sign}${s['profit_cop']:,.0f}</strong></td>
              <td>{clv_val}</td>
            </tr>
            """
        )
        export_data.append(
            {
                "fecha": s.get("settled_at") or s.get("commence_time"),
                "deporte": s["sport_title"],
                "partido": f"{s['home_team']} vs {s['away_team']}",
                "seleccion": s["selection"],
                "cuota": s["recommended_odds"],
                "ev_pct": s["ev_pct"],
                "stake_cop": s["simulated_stake_cop"],
                "estado": s["status"],
                "ganancia_cop": s["profit_cop"],
                "clv_pct": s["clv_pct"],
            }
        )
    history_html = "".join(history_rows) or '<tr><td colspan="5">Todavía no hay apuestas liquidadas.</td></tr>'

    learning_cards = []
    for l in learning:
        learning_cards.append(
            f"""
            <article class="card">
              <div class="card-top">
                <span class="sport-tag">{escape(l['sport_title'])}</span>
                <span class="meta">{l['wins']}G - {l['losses']}P ({l['total_bets']} picks)</span>
              </div>
              <div class="grid-metrics">
                <div><span>ROI</span><strong>{l['roi_pct']:+.1f}%</strong></div>
                <div><span>CLV prom.</span><strong>{l['avg_clv_pct']:+.2f}%</strong></div>
                <div><span>Brier</span><strong>{l['brier_score']:.3f}</strong></div>
                <div><span>EV mín. actual</span><strong>{l['adaptive_min_ev']*100:.1f}%</strong></div>
              </div>
              <p class="insight-text">🧠 {escape(l['insight'])}</p>
            </article>
            """
        )
    learning_html = "".join(learning_cards) or '<div class="empty-state">El motor de aprendizaje comenzará a calibrar parámetros por liga cuando se liquiden los primeros resultados.</div>'

    svg_chart = _build_bankroll_svg(settled)
    export_json = json.dumps(export_data, ensure_ascii=False).replace("</", "<\\/")

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="theme-color" content="#0b1120" />
  <link rel="manifest" href="./manifest.json" />
  <title>ValueBet Scanner Colombia v2.2</title>
  <style>
    :root {{
      --bg: #0b1120;
      --surface: #131c2e;
      --surface-2: #1c2840;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-2: #818cf8;
      --green: #10b981;
      --red: #ef4444;
      --amber: #f59e0b;
      --border: #24324a;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
      padding-bottom: 56px;
      touch-action: manipulation;
    }}
    header {{
      background: #0f172a;
      border-bottom: 1px solid var(--border);
      padding: 15px 16px;
    }}
    .header-row {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; }}
    header h1 {{ font-size: 1.16rem; }}
    .ver-pill {{
      font-size: 0.7rem;
      background: #172554;
      color: var(--accent);
      border: 1px solid #1d4ed8;
      padding: 3px 9px;
      border-radius: 999px;
      font-weight: 700;
    }}
    header p {{ font-size: 0.76rem; color: var(--muted); margin-top: 4px; }}
    .container {{ max-width: 880px; margin: 0 auto; padding: 14px; }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 9px;
      margin-bottom: 14px;
    }}
    @media (min-width: 640px) {{ .kpi-grid {{ grid-template-columns: repeat(3, 1fr); }} }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 11px 12px;
    }}
    .kpi span {{ display: block; font-size: 0.72rem; color: var(--muted); }}
    .kpi strong {{ font-size: 1.02rem; margin-top: 2px; display: block; }}
    .tabs {{
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 6px;
      margin-bottom: 14px;
      position: sticky;
      top: 0;
      background: var(--bg);
      padding: 8px 0;
      z-index: 25;
      border-bottom: 1px solid var(--border);
    }}
    .tab-btn {{
      padding: 10px 6px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      font-weight: 600;
      font-size: 0.8rem;
      cursor: pointer;
    }}
    .tab-btn.active {{
      background: var(--accent);
      color: #0b1120;
      border-color: var(--accent);
    }}
    .toolbar {{ display: flex; flex-direction: column; gap: 8px; margin-bottom: 12px; }}
    .search-box {{
      width: 100%;
      padding: 10px 12px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      font-size: 0.88rem;
    }}
    .chips {{ display: flex; gap: 6px; overflow-x: auto; padding-bottom: 4px; }}
    .chip {{
      white-space: nowrap;
      padding: 7px 12px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      font-size: 0.76rem;
      cursor: pointer;
    }}
    .chip.active {{ background: #16304b; color: var(--accent); border-color: var(--accent); font-weight: 600; }}
    .section {{ display: none; }}
    .section.active {{ display: block; }}
    .section-head {{ display: flex; justify-content: space-between; align-items: center; margin: 16px 0 10px; }}
    h2 {{ font-size: 0.96rem; color: #e2e8f0; margin: 16px 0 10px; }}
    .section-head h2 {{ margin: 0; }}
    .btn-csv {{
      background: var(--surface-2);
      color: var(--accent);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 11px;
      font-size: 0.76rem;
      font-weight: 600;
      cursor: pointer;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px;
      margin-bottom: 12px;
    }}
    .parlay-card {{ border-color: #4f46e5; background: #141d35; }}
    .parlay-legs {{ display: flex; flex-direction: column; gap: 8px; margin: 10px 0; }}
    .parlay-leg {{
      background: #0d1424;
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 9px 11px;
    }}
    .leg-head {{ display: flex; justify-content: space-between; align-items: center; font-size: 0.88rem; }}
    .leg-odd {{ color: var(--accent); font-weight: 700; font-size: 0.8rem; }}
    .leg-paths {{ font-size: 0.74rem; color: #cbd5e1; margin-top: 5px; line-height: 1.4; }}
    .card-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }}
    .sport-tag {{ font-size: 0.76rem; color: var(--accent); font-weight: 600; }}
    .stars {{ color: var(--amber); letter-spacing: 1px; }}
    .badge {{ font-size: 0.7rem; padding: 3px 8px; border-radius: 999px; font-weight: 600; }}
    .badge-safe {{ background: #0f2e26; color: var(--green); }}
    .badge-warn {{ background: #33260f; color: var(--amber); }}
    .card h3 {{ font-size: 0.98rem; margin-bottom: 2px; }}
    .meta {{ font-size: 0.76rem; color: var(--muted); }}
    .muted-xs {{ font-size: 0.72rem; color: var(--muted); }}
    .pick-highlight {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      background: var(--surface-2);
      border-radius: 10px;
      padding: 10px 12px;
      margin: 10px 0;
    }}
    .pick-highlight small {{ display: block; font-size: 0.72rem; color: var(--muted); }}
    .ev-pill {{ background: #0f2e26; color: var(--green); font-weight: 700; padding: 4px 9px; border-radius: 8px; font-size: 0.82rem; }}
    .ev-pill-neutral {{ background: #243045; color: #cbd5e1; font-weight: 700; padding: 4px 9px; border-radius: 8px; font-size: 0.8rem; }}
    .guide-box {{
      background: #0d1424;
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 9px 11px;
      margin-bottom: 10px;
      font-size: 0.76rem;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }}
    .plat-1x, .plat-rb {{
      display: inline-block;
      font-size: 0.68rem;
      font-weight: 700;
      padding: 1px 6px;
      border-radius: 5px;
      margin-right: 4px;
    }}
    .plat-1x {{ background: #16304b; color: var(--accent); }}
    .plat-rb {{ background: #33260f; color: var(--amber); }}
    .guide-rule {{ color: var(--muted); font-size: 0.71rem; margin-top: 2px; }}
    .path-mini {{ font-size: 0.7rem; color: #cbd5e1; margin-top: 4px; }}
    .grid-metrics {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 8px;
      margin-top: 8px;
    }}
    @media (min-width: 520px) {{ .grid-metrics {{ grid-template-columns: repeat(4, 1fr); }} }}
    .grid-metrics div {{ background: #0d1424; border-radius: 8px; padding: 8px; }}
    .grid-metrics span {{ display: block; font-size: 0.7rem; color: var(--muted); }}
    .grid-metrics strong {{ font-size: 0.88rem; }}
    .rush-calc {{ margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--border); }}
    .rush-calc label {{ display: block; font-size: 0.74rem; color: var(--muted); margin-bottom: 6px; }}
    .rush-calc-row {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
    .rush-calc input, .mini-input {{
      width: 92px;
      padding: 6px 8px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--text);
      font-size: 0.84rem;
    }}
    .mini-input {{ width: 74px; padding: 5px 6px; font-size: 0.8rem; }}
    .rush-out, .mini-out {{ font-size: 0.74rem; color: var(--muted); margin-top: 3px; }}
    .accent {{ color: var(--accent); }}
    .insight-text {{ font-size: 0.8rem; color: #cbd5e1; margin-top: 9px; }}
    .table-wrap {{
      overflow-x: auto;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.81rem; }}
    th, td {{ padding: 10px 8px; text-align: left; border-bottom: 1px solid var(--border); vertical-align: top; }}
    th {{ color: var(--muted); font-size: 0.7rem; text-transform: uppercase; }}
    tr:last-child td {{ border-bottom: none; }}
    .pill {{ padding: 3px 8px; border-radius: 999px; font-size: 0.7rem; font-weight: 700; }}
    .status-won {{ color: var(--green); }}
    .status-lost {{ color: var(--red); }}
    .status-void {{ color: var(--muted); }}
    .pill.status-won {{ background: #0f2e26; }}
    .pill.status-lost {{ background: #361519; }}
    .pill.status-void {{ background: #243045; }}
    .bankroll-svg {{ width: 100%; height: auto; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 8px; }}
    .empty-state, .empty-chart {{
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 12px;
      padding: 16px;
      text-align: center;
      color: var(--muted);
      font-size: 0.85rem;
    }}
  </style>
</head>
<body>
  <header>
    <div class="container">
      <div class="header-row">
        <h1>🎯 ValueBet Scanner CO</h1>
        <span class="ver-pill">v2.2 · Tier-1</span>
      </div>
      <p>Actualizado: {updated_at} · Créditos API: {escape(credits_label)} · 1xBet + RushBet</p>
    </div>
  </header>

  <main class="container">
    <section class="kpi-grid">
      <div class="kpi">
        <span>Banca Simulada</span>
        <strong>${bankroll:,.0f} COP</strong>
      </div>
      <div class="kpi">
        <span>Beneficio / ROI</span>
        <strong class="{'status-won' if net_profit >= 0 else 'status-lost'}">{'+' if net_profit >= 0 else ''}${net_profit:,.0f} ({roi_pct:+.1f}%)</strong>
      </div>
      <div class="kpi">
        <span>Acierto ({wins}/{len(graded)})</span>
        <strong>{win_rate:.1f}%</strong>
      </div>
      <div class="kpi">
        <span>CLV Promedio</span>
        <strong class="{'status-won' if avg_clv >= 0 else 'status-lost'}">{avg_clv:+.2f}%</strong>
      </div>
      <div class="kpi">
        <span>Max Drawdown</span>
        <strong>-{max_dd:.1f}%</strong>
      </div>
      <div class="kpi">
        <span>Racha Actual</span>
        <strong>{escape(streak)}</strong>
      </div>
    </section>

    <nav class="tabs" id="tabNav">
      <button type="button" class="tab-btn active" data-tab="hoy">🎯 Hoy ({len(pending)})</button>
      <button type="button" class="tab-btn" data-tab="balance">📅 Balance</button>
      <button type="button" class="tab-btn" data-tab="sim">📊 Historial ({total_settled})</button>
    </nav>

    <div id="tab-hoy" class="section active">
      <div class="toolbar">
        <input class="search-box" type="search" id="searchInput" placeholder="Buscar equipo, peleador o liga..." />
        <div class="chips" id="sportChips">{filters_html}</div>
      </div>

      <h2>🎯 Simples +EV (Guía exacta 1xBet y RushBet)</h2>
      {pending_html}

      <h2>🎟️ Parleys Recomendados del Día ({len(parlays)})</h2>
      {parlays_html}

      <h2>🇨🇴 Radar RushBet — Opción exacta + Calculadora instantánea</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Selección y Ruta Exacta</th><th>Prob. Real</th><th>Mín. +3%</th><th>Probar Cuota</th></tr>
          </thead>
          <tbody>{rushbet_html}</tbody>
        </table>
      </div>
    </div>

    <div id="tab-balance" class="section">
      <h2>📅 Balance Diario — Resultados y Aprendizaje del Día</h2>
      {daily_html}

      <h2>📆 Crecimiento Histórico por Semana</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Semana</th><th>Ganancia / ROI</th><th>CLV</th><th>Banca Final</th></tr>
          </thead>
          <tbody>{weekly_html}</tbody>
        </table>
      </div>
    </div>

    <div id="tab-sim" class="section">
      <h2>Curva de Crecimiento (Paper Trading)</h2>
      {svg_chart}

      <h2>🧠 Aprendizaje Adaptativo por Competencia</h2>
      {learning_html}

      <div class="section-head">
        <h2>Historial Completo</h2>
        <button type="button" class="btn-csv" id="btnExportCsv">⬇️ Exportar CSV</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Selección / Resultado</th><th>Cuota</th><th>Estado</th><th>P&amp;L (COP)</th><th>CLV</th></tr>
          </thead>
          <tbody>{history_html}</tbody>
        </table>
      </div>
    </div>
  </main>

  <script>
    (function () {{
      var EXPORT_DATA = {export_json};
      var activeSport = 'ALL';

      function showTab(tabId) {{
        var sections = document.querySelectorAll('.section');
        for (var i = 0; i < sections.length; i++) {{
          sections[i].classList.remove('active');
        }}
        var buttons = document.querySelectorAll('.tab-btn');
        for (var j = 0; j < buttons.length; j++) {{
          var isMatch = buttons[j].getAttribute('data-tab') === tabId;
          buttons[j].classList.toggle('active', isMatch);
        }}
        var target = document.getElementById('tab-' + tabId);
        if (target) {{
          target.classList.add('active');
        }}
      }}

      function applyFilters() {{
        var searchEl = document.getElementById('searchInput');
        var q = searchEl ? searchEl.value.toLowerCase().trim() : '';
        var items = document.querySelectorAll('.filterable');
        for (var i = 0; i < items.length; i++) {{
          var el = items[i];
          var sp = el.getAttribute('data-sport') || '';
          var txt = el.getAttribute('data-search') || '';
          var matchSport = (activeSport === 'ALL') || (sp === activeSport);
          var matchText = !q || txt.indexOf(q) !== -1;
          el.style.display = (matchSport && matchText) ? '' : 'none';
        }}
      }}

      function calcKellyCOP(prob, odd, bankroll) {{
        var b = odd - 1;
        if (b <= 0) return 0;
        var fullK = ((b * prob) - (1 - prob)) / b;
        if (fullK <= 0) return 0;
        var frac = Math.min(fullK * 0.25, 0.03);
        return Math.round((bankroll * frac) / 100) * 100;
      }}

      function handleRushInput(input) {{
        var odd = parseFloat(input.value);
        var prob = parseFloat(input.getAttribute('data-prob'));
        var bankroll = parseFloat(input.getAttribute('data-bankroll'));
        var mode = input.getAttribute('data-mode');
        var out = input.parentElement.querySelector(mode === 'full' ? '.rush-out' : '.mini-out');
        if (!out) return;

        if (!odd || odd <= 1.0) {{
          out.textContent = mode === 'full' ? 'Escribe la cuota de RushBet' : '';
          out.style.color = '#94a3b8';
          return;
        }}
        var ev = ((prob * odd) - 1) * 100;
        if (ev >= 3.0) {{
          var stake = calcKellyCOP(prob, odd, bankroll);
          out.textContent = mode === 'full'
            ? ('✅ +' + ev.toFixed(2) + '% EV · Jugar ~$' + stake.toLocaleString('es-CO') + ' COP')
            : ('✅ +' + ev.toFixed(1) + '% · $' + stake.toLocaleString('es-CO'));
          out.style.color = '#10b981';
        }} else if (ev > 0) {{
          out.textContent = mode === 'full'
            ? ('🟡 +' + ev.toFixed(2) + '% EV (margen bajo, <3%)')
            : ('🟡 +' + ev.toFixed(1) + '%');
          out.style.color = '#f59e0b';
        }} else {{
          out.textContent = mode === 'full'
            ? ('❌ ' + ev.toFixed(2) + '% EV (No apostar)')
            : ('❌ ' + ev.toFixed(1) + '%');
          out.style.color = '#ef4444';
        }}
      }}

      function updateCountdowns() {{
        var now = Date.now();
        var nodes = document.querySelectorAll('.countdown');
        for (var i = 0; i < nodes.length; i++) {{
          var ts = Date.parse(nodes[i].getAttribute('data-time'));
          if (isNaN(ts)) continue;
          var diffMin = Math.round((ts - now) / 60000);
          if (diffMin <= 0) {{
            nodes[i].textContent = 'Iniciado';
            continue;
          }}
          var h = Math.floor(diffMin / 60);
          var m = diffMin % 60;
          nodes[i].textContent = h > 0 ? ('en ' + h + 'h ' + m + 'm') : ('en ' + m + 'm');
        }}
      }}

      function exportCSV() {{
        if (!EXPORT_DATA.length) {{
          alert('Aún no hay historial liquidado para exportar.');
          return;
        }}
        var headers = Object.keys(EXPORT_DATA[0]);
        var rows = [headers.join(',')];
        for (var i = 0; i < EXPORT_DATA.length; i++) {{
          var obj = EXPORT_DATA[i];
          var cols = [];
          for (var j = 0; j < headers.length; j++) {{
            var val = obj[headers[j]];
            var safe = String(val === null || val === undefined ? '' : val).replace(/"/g, '""');
            cols.push('"' + safe + '"');
          }}
          rows.push(cols.join(','));
        }}
        var newline = String.fromCharCode(10);
        var blob = new Blob([rows.join(newline)], {{ type: 'text/csv;charset=utf-8;' }});
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a');
        a.href = url;
        a.download = 'valuebet_historial_colombia.csv';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
      }}

      // Delegación limpia de eventos (cero errores de comillas y respuesta instantánea en móvil)
      var tabNav = document.getElementById('tabNav');
      if (tabNav) {{
        tabNav.addEventListener('click', function (e) {{
          var btn = e.target.closest('.tab-btn');
          if (btn) showTab(btn.getAttribute('data-tab'));
        }});
      }}

      var chips = document.getElementById('sportChips');
      if (chips) {{
        chips.addEventListener('click', function (e) {{
          var chip = e.target.closest('.chip');
          if (!chip) return;
          activeSport = chip.getAttribute('data-sport-filter') || 'ALL';
          var all = chips.querySelectorAll('.chip');
          for (var i = 0; i < all.length; i++) all[i].classList.remove('active');
          chip.classList.add('active');
          applyFilters();
        }});
      }}

      var searchInput = document.getElementById('searchInput');
      if (searchInput) {{
        searchInput.addEventListener('input', applyFilters);
      }}

      document.addEventListener('input', function (e) {{
        if (e.target && e.target.classList && e.target.classList.contains('rush-input')) {{
          handleRushInput(e.target);
        }}
      }});

      var csvBtn = document.getElementById('btnExportCsv');
      if (csvBtn) {{
        csvBtn.addEventListener('click', exportCSV);
      }}

      updateCountdowns();
      setInterval(updateCountdowns, 60000);
    }})();
  </script>
</body>
</html>
"""
    output_path.write_text(html, encoding="utf-8")
    return output_path
