"""Genera una aplicación web móvil (docs/index.html) lista para GitHub Pages ($0)."""

from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any, Dict, List

import config
from src.database import Database


def _build_bankroll_svg(settled: List[Dict[str, Any]]) -> str:
    """Genera una gráfica SVG limpia de la evolución de la banca simulada."""
    points = [config.INITIAL_BANKROLL_COP]
    running = config.INITIAL_BANKROLL_COP
    for row in settled:
        running += float(row["profit_cop"])
        points.append(running)

    if len(points) < 2:
        return (
            '<div class="empty-chart">Aún no hay apuestas liquidadas para graficar la curva de banca.</div>'
        )

    width, height, pad = 640, 210, 28
    min_v = min(points) * 0.98
    max_v = max(points) * 1.02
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


def generate_dashboard(db: Database, output_path: Path = config.DASHBOARD_PATH) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    pending = db.get_pending_recommendations()
    settled = db.get_settled_recommendations()
    watchlist = db.get_upcoming_rushbet_watchlist(limit=15)
    learning = db.get_all_learning_states()

    bankroll = db.get_current_simulated_bankroll()
    net_profit = bankroll - config.INITIAL_BANKROLL_COP
    total_settled = len(settled)
    wins = sum(1 for r in settled if r["status"] == "WON")
    win_rate = (wins / total_settled * 100.0) if total_settled else 0.0
    total_staked = sum(float(r["simulated_stake_cop"]) for r in settled)
    roi_pct = (net_profit / total_staked * 100.0) if total_staked > 0 else 0.0
    clvs = [float(r["clv_pct"]) for r in settled if r["clv_pct"] is not None]
    avg_clv = (sum(clvs) / len(clvs)) if clvs else 0.0
    credits_rem = db.get_last_known_credits_remaining()
    credits_label = f"{credits_rem} / {config.MONTHLY_CREDIT_LIMIT}" if credits_rem is not None else "Modo local / Demo"
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # Tarjetas de recomendaciones activas
    pending_cards = []
    for r in pending:
        badge_cls = "badge-safe" if r["integrity_status"] == "SAFE" else "badge-warn"
        badge_txt = "Limpio Tier-1" if r["integrity_status"] == "SAFE" else "Revisar Noticias"
        pending_cards.append(
            f"""
            <article class="card">
              <div class="card-top">
                <span class="sport-tag">{escape(r['sport_title'])}</span>
                <span class="badge {badge_cls}">{badge_txt}</span>
              </div>
              <h3>{escape(r['home_team'])} vs {escape(r['away_team'])}</h3>
              <p class="meta">Inicio: {escape(r['commence_time'])}</p>
              <div class="pick-highlight">
                <div>
                  <small>Selección recomendada</small>
                  <strong>{escape(r['selection'])}</strong>
                </div>
                <div class="ev-pill">+{r['ev_pct']:.2f}% EV</div>
              </div>
              <div class="grid-metrics">
                <div><span>1xBet</span><strong>@{r['recommended_odds']:.2f}</strong></div>
                <div><span>Pinnacle</span><strong>@{r['sharp_odds']:.2f}</strong></div>
                <div><span>RushBet mín.</span><strong class="accent">≥ @{r['rushbet_min_odds']:.2f}</strong></div>
                <div><span>Stake Kelly</span><strong>${r['simulated_stake_cop']:,.0f}</strong></div>
              </div>
              <p class="note">{escape(r.get('integrity_note') or '')}</p>
            </article>
            """
        )

    pending_html = (
        "".join(pending_cards)
        if pending_cards
        else '<div class="empty-state">No hay recomendaciones activas con +EV en este momento. El escáner te avisará por Telegram en cuanto detecte valor real.</div>'
    )

    # Tabla RushBet Watchlist
    rushbet_rows = []
    for w in watchlist:
        rushbet_rows.append(
            f"""
            <tr>
              <td><strong>{escape(w['selection'])}</strong><br><small>{escape(w['home_team'])} vs {escape(w['away_team'])}</small></td>
              <td>{escape(w['sport_title'])}</td>
              <td>{w['fair_prob']*100:.1f}%</td>
              <td class="accent"><strong>≥ @{w['rushbet_min_odds']:.2f}</strong></td>
            </tr>
            """
        )
    rushbet_html = "".join(rushbet_rows) or '<tr><td colspan="4">Sin partidos próximos en lista blanca.</td></tr>'

    # Filas de historial ("¿Qué hubiera pasado?")
    history_rows = []
    for s in reversed(settled):
        st_cls = "status-won" if s["status"] == "WON" else "status-lost"
        st_lbl = "GANADA" if s["status"] == "WON" else "PERDIDA"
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
    history_html = "".join(history_rows) or '<tr><td colspan="5">Todavía no hay apuestas liquidadas.</td></tr>'

    # Tarjetas de aprendizaje adaptativo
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
    learning_html = "".join(learning_cards) or '<div class="empty-state">El motor de aprendizaje comenzará a calibrar parámetros cuando se liquiden los primeros resultados.</div>'

    svg_chart = _build_bankroll_svg(settled)

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ValueBet Scanner Colombia — Panel Móvil</title>
  <style>
    :root {{
      --bg: #0f172a;
      --surface: #1e293b;
      --surface-2: #273449;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --green: #10b981;
      --red: #ef4444;
      --amber: #f59e0b;
      --border: #334155;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
      padding-bottom: 40px;
    }}
    header {{
      background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
      border-bottom: 1px solid var(--border);
      padding: 18px 16px;
    }}
    header h1 {{ font-size: 1.25rem; margin-bottom: 4px; }}
    header p {{ font-size: 0.82rem; color: var(--muted); }}
    .container {{ max-width: 820px; margin: 0 auto; padding: 14px; }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 10px;
      margin-bottom: 16px;
    }}
    @media (min-width: 640px) {{ .kpi-grid {{ grid-template-columns: repeat(4, 1fr); }} }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px;
    }}
    .kpi span {{ display: block; font-size: 0.74rem; color: var(--muted); }}
    .kpi strong {{ font-size: 1.1rem; }}
    .tabs {{
      display: flex;
      gap: 8px;
      margin-bottom: 16px;
      position: sticky;
      top: 0;
      background: var(--bg);
      padding: 8px 0;
      z-index: 10;
    }}
    .tab-btn {{
      flex: 1;
      padding: 11px 10px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      font-weight: 600;
      font-size: 0.88rem;
      cursor: pointer;
    }}
    .tab-btn.active {{
      background: var(--accent);
      color: #0f172a;
      border-color: var(--accent);
    }}
    .section {{ display: none; }}
    .section.active {{ display: block; }}
    h2 {{ font-size: 1.02rem; margin: 16px 0 10px; color: #e2e8f0; }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px;
      margin-bottom: 12px;
    }}
    .card-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }}
    .sport-tag {{ font-size: 0.75rem; color: var(--accent); font-weight: 600; }}
    .badge {{ font-size: 0.72rem; padding: 3px 8px; border-radius: 999px; font-weight: 600; }}
    .badge-safe {{ background: rgba(16,185,129,0.16); color: var(--green); }}
    .badge-warn {{ background: rgba(245,158,11,0.18); color: var(--amber); }}
    .card h3 {{ font-size: 1rem; margin-bottom: 2px; }}
    .meta {{ font-size: 0.78rem; color: var(--muted); }}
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
    .ev-pill {{
      background: rgba(16,185,129,0.2);
      color: var(--green);
      font-weight: 700;
      padding: 5px 10px;
      border-radius: 8px;
      font-size: 0.9rem;
    }}
    .grid-metrics {{
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 8px;
      margin-top: 8px;
    }}
    @media (min-width: 520px) {{ .grid-metrics {{ grid-template-columns: repeat(4, 1fr); }} }}
    .grid-metrics div {{
      background: rgba(15,23,42,0.55);
      border-radius: 8px;
      padding: 8px;
    }}
    .grid-metrics span {{ display: block; font-size: 0.72rem; color: var(--muted); }}
    .grid-metrics strong {{ font-size: 0.92rem; }}
    .accent {{ color: var(--accent); }}
    .note, .insight-text {{ font-size: 0.8rem; color: var(--muted); margin-top: 10px; }}
    .insight-text {{ color: #cbd5e1; }}
    .table-wrap {{
      overflow-x: auto;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 0.84rem; }}
    th, td {{ padding: 10px; text-align: left; border-bottom: 1px solid var(--border); }}
    th {{ color: var(--muted); font-size: 0.75rem; text-transform: uppercase; }}
    tr:last-child td {{ border-bottom: none; }}
    .pill {{ padding: 3px 8px; border-radius: 999px; font-size: 0.72rem; font-weight: 700; }}
    .status-won {{ color: var(--green); }}
    .status-lost {{ color: var(--red); }}
    .pill.status-won {{ background: rgba(16,185,129,0.16); }}
    .pill.status-lost {{ background: rgba(239,68,68,0.16); }}
    .bankroll-svg {{ width: 100%; height: auto; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 8px; }}
    .empty-state, .empty-chart {{
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 12px;
      padding: 18px;
      text-align: center;
      color: var(--muted);
      font-size: 0.88rem;
    }}
  </style>
</head>
<body>
  <header>
    <div class="container">
      <h1>🎯 ValueBet Scanner Colombia</h1>
      <p>Actualizado: {updated_at} · Créditos API: {escape(credits_label)} · Solo Tier-1 Pre-Partido</p>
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
        <span>Acierto ({wins}/{total_settled})</span>
        <strong>{win_rate:.1f}%</strong>
      </div>
      <div class="kpi">
        <span>CLV Promedio</span>
        <strong class="{'status-won' if avg_clv >= 0 else 'status-lost'}">{avg_clv:+.2f}%</strong>
      </div>
    </section>

    <nav class="tabs">
      <button class="tab-btn active" onclick="showTab('recs', this)">1. Recomendaciones ({len(pending)})</button>
      <button class="tab-btn" onclick="showTab('sim', this)">2. ¿Qué hubiera pasado? ({total_settled})</button>
    </nav>

    <div id="tab-recs" class="section active">
      <h2>Oportunidades +EV Detectadas (1xBet + Cuota Mínima RushBet)</h2>
      {pending_html}

      <h2>🇨🇴 Radar RushBet — Cuota Mínima Rentable (+3% EV)</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Selección / Partido</th><th>Competencia</th><th>Prob. Real</th><th>RushBet Mín.</th></tr>
          </thead>
          <tbody>{rushbet_html}</tbody>
        </table>
      </div>
    </div>

    <div id="tab-sim" class="section">
      <h2>Curva de Crecimiento (Paper Trading)</h2>
      {svg_chart}

      <h2>🧠 Aprendizaje Adaptativo por Competencia</h2>
      {learning_html}

      <h2>Historial de Aciertos y Desaciertos</h2>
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
    function showTab(id, btn) {{
      document.querySelectorAll('.section').forEach(s => s.classList.remove('active'));
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.getElementById('tab-' + id).classList.add('active');
      btn.classList.add('active');
    }}
  </script>
</body>
</html>
"""
    output_path.write_text(html, encoding="utf-8")
    return output_path
