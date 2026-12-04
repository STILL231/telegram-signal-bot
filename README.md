# NOVA SIGNAL — Forex & OTC

Telegram market-analysis bot and Mini App. Binance/Crypto has been removed.

## Markets
- Forex: Twelve Data candle API (requires `TWELVEDATA_API_KEY`).
- OTC: broker-specific authorized candle endpoint (requires `OTC_CANDLES_URL`; optional `OTC_API_KEY`).

OTC data is not a single universal feed. The app deliberately refuses to invent OTC prices or candles when the broker feed is not configured.

## Telegram commands
- `/start` — menu
- `/forex EUR/USD` — Forex analysis
- `/otc EURUSD-OTC` — OTC analysis
- `/analyze otc EURUSD-OTC 1m` — explicit market, symbol and timeframe

## Analysis
EMA 9/21, RSI, MACD, market regime, simplified SMC structure (BOS/CHOCH), liquidity sweep, BUY/SELL/WAIT, ATR-based illustrative SL/TP. These are analysis estimates, not guaranteed outcomes. No orders are placed.

## Render environment
- `TELEGRAM_BOT_TOKEN`
- `APP_BASE_URL`
- `TWELVEDATA_API_KEY`
- `OTC_CANDLES_URL` (broker endpoint returning `[{open,high,low,close},...]` or `{candles:[...]}`)
- `OTC_API_KEY` (optional Bearer token)
