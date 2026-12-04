# NOVA SIGNAL — Forex & BinoDex OTC

Telegram market-analysis bot and Mini App. Binance/Crypto has been removed.

## Markets
- Forex: Twelve Data candle API (requires `TWELVEDATA_API_KEY`).
- BinoDex OTC: OTCharts read-only market-data API (requires `OTCHARTS_API_KEY`). OTCharts is independent and is not an official BinoDex API or partner. It reads candles only and cannot place trades.

## Telegram commands
- `/start` — menu
- `/forex EUR/USD` — Forex analysis
- `/otc EUR/USD-OTC` — BinoDex OTC analysis
- `/analyze otc EUR/USD-OTC 1m` — explicit market, symbol and timeframe

## Analysis
EMA 9/21, RSI, MACD, market regime, simplified SMC structure (BOS/CHOCH), liquidity sweep, BUY/SELL/WAIT, ATR-based illustrative SL/TP. These are estimates, not guaranteed outcomes. No orders are placed.

## Render environment
- `TELEGRAM_BOT_TOKEN`
- `APP_BASE_URL`
- `TWELVEDATA_API_KEY`
- `OTCHARTS_API_KEY` — create a read-only API key at OTCharts; do not share your BinoDex password or session token.
