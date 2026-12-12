"""Configuración central v2.0: lista blanca anti-corrupción, parámetros matemáticos y zona horaria Colombia."""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
DOCS_DIR = ROOT_DIR / "docs"
DB_PATH = DATA_DIR / "valuebet.db"
DASHBOARD_PATH = DOCS_DIR / "index.html"
MANIFEST_PATH = DOCS_DIR / "manifest.json"

# Credenciales (cargadas desde .env en local o GitHub Secrets en la nube)
ODDS_API_KEY = os.getenv("ODDS_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Banca simulada inicial en COP (Paper Trading)
INITIAL_BANKROLL_COP = float(os.getenv("INITIAL_BANKROLL_COP", "1000000"))

# Zona horaria local (Colombia UTC-5)
COLOMBIA_UTC_OFFSET_HOURS = -5

# --- CONFIGURACIÓN DE THE ODDS API (PLAN GRATUITO: 500 CRÉDITOS/MES) ---
ODDS_API_BASE_URL = "https://api.the-odds-api.com/v4"
MONTHLY_CREDIT_LIMIT = 500
RESERVE_CREDITS = 25          # Reserva de seguridad para liquidar resultados (/scores)
REGION = "eu"                 # Contiene Pinnacle (sharp), Betfair Exchange y 1xBet (soft)
MARKET = "h2h"                # Solo ganador del partido (evita spot-fixing en props)
SHARP_BOOKMAKER = "pinnacle"
BACKUP_SHARP_BOOKMAKER = "betfair_ex_eu"
TARGET_SOFT_BOOKMAKER = "onexbet"

# --- LISTA BLANCA ANTI-CORRUPCIÓN (SOLO TIER 1 / ALTO FACTOR HUMANO) ---
FIXED_WHITELIST_SPORTS = {
    "baseball_mlb": "MLB (Béisbol)",
    "mma_mixed_martial_arts": "UFC / MMA",
    "soccer_uefa_champs_league": "UEFA Champions League",
    "soccer_spain_la_liga": "La Liga (España)",
}

DYNAMIC_TENNIS_PREFIXES = ("tennis_atp_", "tennis_wta_")
BLACKLIST_KEYWORDS = (
    "challenger", "itf", "futures", "u19", "u20", "u21",
    "reserve", "friendly", "amistoso", "division_2", "segunda",
    "table_tennis", "esports",
)

# --- PARÁMETROS MATEMÁTICOS Y FILTRO DE INTEGRIDAD ---
MIN_EV_DEFAULT = 0.03          # +3.0% de Valor Esperado mínimo para recomendar
RUSHBET_TARGET_EV = 0.03       # Umbral de +3.0% para calcular Cuota Mínima en RushBet
KELLY_FRACTION = 0.25          # 1/4 de Kelly (conservador, protege contra varianza)
MAX_STAKE_PCT = 0.03           # Tope máximo del 3% de la banca por apuesta simulada
MIN_ODDS = 1.30                # Evitar cuotas demasiado bajas con poco margen
MAX_ODDS = 4.50                # Evitar cuotas extremas de altísima varianza

# Ventana pre-partido (evita apuestas en vivo donde ocurre el 77% de los amaños)
MIN_HOURS_BEFORE_START = 0.5   # Al menos 30 minutos antes del inicio
MAX_HOURS_BEFORE_START = 48.0  # Máximo 48 horas antes del inicio

# Anulación automática (VOID) si un partido no tiene marcador tras 72h de su hora de inicio
AUTO_VOID_HOURS = 72.0

# Detector de movimientos sospechosos / lesiones de última hora (Steam Filter)
ANOMALY_PROB_JUMP_WARN = 0.08  # +8 puntos porcentuales de salto -> Alerta amarilla
ANOMALY_PROB_JUMP_BLOCK = 0.14 # +14 puntos porcentuales de salto -> Bloqueo automático

# Reintentos de red
HTTP_MAX_RETRIES = 3
HTTP_BACKOFF_SECONDS = 2.0
