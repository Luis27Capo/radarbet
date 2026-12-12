# 🎯 ValueBet Scanner Colombia (100% Gratis — $0)

Escáner pasivo de apuestas de valor (+EV) diseñado para correr **gratis y automatizado en la nube** con alertas al celular vía **Telegram** y un panel móvil en **GitHub Pages** con dos secciones:
1. **Recomendaciones Activas:** Oportunidades +EV detectadas en **1xBet** (comparadas contra **Pinnacle**) y la **Cuota Mínima Rentable** para verificar manualmente en **RushBet**.
2. **¿Qué hubiera pasado? (Paper Trading + Aprendizaje):** Liquidación automática de resultados reales, curva de crecimiento de banca simulada en COP, cálculo de **CLV (Closing Line Value)** y ajuste adaptativo de umbrales por liga.

## 🛡️ Blindaje Anti-Corrupción
- **Lista blanca Tier-1:** Solo ATP/WTA de élite (excluye ITF/Challenger), MLB, UFC, UEFA Champions League y La Liga.
- **Solo pre-partido (30 min a 48 h antes):** Evita apuestas en vivo (77% de los amaños).
- **Solo mercado principal (`h2h`):** Evita *spot-fixing* (tarjetas amarillas, props de jugadores).
- **Filtro de anomalías (*Steam Filter*):** Si la probabilidad real de Pinnacle salta >8%, marca alerta amarilla; si salta >14%, bloquea la apuesta automáticamente.

## 🚀 Puesta en marcha gratis en 10 minutos (desde el celular o PC)

### Paso 1: Obtener tus llaves gratuitas
1. **The Odds API (500 créditos/mes gratis):** Regístrate en [the-odds-api.com](https://the-odds-api.com/) y copia tu `API Key`.
2. **Bot de Telegram (gratis e ilimitado):**
   - Abre Telegram, busca `@BotFather`, escribe `/newbot` y sigue los pasos para obtener tu `TELEGRAM_BOT_TOKEN`.
   - Busca `@userinfobot` en Telegram para obtener tu `TELEGRAM_CHAT_ID`.

### Paso 2: Subir a GitHub y activar automatización gratis
1. Crea un repositorio **privado** (o público si quieres GitHub Pages gratis en cuenta estándar) en [github.com](https://github.com) y sube todos estos archivos.
2. Ve a **Settings → Secrets and variables → Actions → New repository secret** y crea estos 3 secretos:
   - `ODDS_API_KEY`
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
3. Ve a **Settings → Pages → Build and deployment**, elige **Deploy from a branch**, selecciona rama `main` y carpeta `/docs`, y guarda. En 2 minutos tendrás tu enlace web móvil para añadirlo a la pantalla de inicio de tu celular.
4. Ve a la pestaña **Actions**, selecciona **ValueBet Scanner & Paper Trading Bot** y pulsa **Run workflow** para hacer tu primer escaneo inmediato.

### Paso 3: Probar en local sin gastar créditos API (Modo Demo)
```bash
pip install -r requirements.txt
python main.py demo
```
Luego abre `docs/index.html` en tu navegador para ver las dos pestañas funcionando con datos de prueba.
