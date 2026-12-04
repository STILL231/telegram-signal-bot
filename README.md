# NOVA SIGNAL

Telegram market-analysis bot with a lightweight Telegram Mini App.

## Current data support
- **Crypto:** public Binance spot candles (no API key required for public market data).
- **Forex / OTC / BinoDex:** not enabled until a reliable, permitted quote feed is configured. The app must not fabricate prices or signals.

## Features
- Telegram commands: `/start`, `/analyze BTCUSDT`, `/help`
- BUY / SELL / WAIT analysis based on EMA trend, RSI, MACD and ADX-style trend strength.
- Entry reference, ATR-based stop and target estimates when enough candle data is available.
- FastAPI backend and mobile-friendly Mini App.
- No automatic trading or order placement.

## Run locally
1. Create a Telegram bot with BotFather and set `TELEGRAM_BOT_TOKEN`.
2. Install dependencies: `pip install -r requirements.txt`
3. Run: `python main.py`
4. Open `http://localhost:8000` for the Mini App.

Optional:
- `APP_BASE_URL`: public HTTPS URL for the Mini App button.
- `PORT`: web server port (Render sets this automatically).

## Deploy on Render
Create a Python web service from this repository:
- Build command: `pip install -r requirements.txt`
- Start command: `python main.py`
- Add environment variable `TELEGRAM_BOT_TOKEN`.

## Important
Signals are technical analysis, not guaranteed outcomes. Backtest before relying on them. Never treat a WAIT result as a trade. No win-rate is claimed without measured, reproducible results.
