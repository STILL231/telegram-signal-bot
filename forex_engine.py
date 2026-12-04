"""Read-only Forex candles via Twelve Data. No orders are placed."""
import os
from datetime import datetime, timezone
import httpx
from signal_engine import ema, rsi, _structure

INTERVALS = {"1m": "1min", "5m": "5min", "15m": "15min"}
ALLOWED_SYMBOLS = {
    "EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "USD/CAD",
    "USD/CHF", "NZD/USD", "EUR/JPY", "GBP/JPY", "EUR/GBP"
}

async def _candles(symbol, interval):
    key = os.getenv("TWELVEDATA_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Не задан TWELVEDATA_API_KEY в Render → Environment.")
    if symbol not in ALLOWED_SYMBOLS:
        raise ValueError("Неизвестная Forex-пара.")
    if interval not in INTERVALS:
        raise ValueError("Для Forex через Twelve Data доступны 1m, 5m и 15m; 30s не поддерживается.")
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get(
            "https://api.twelvedata.com/time_series",
            params={"symbol": symbol, "interval": INTERVALS[interval], "outputsize": 120,
                    "format": "JSON", "apikey": key}
        )
        response.raise_for_status()
        data = response.json()
    if data.get("status") == "error" or not isinstance(data.get("values"), list):
        message = data.get("message", "Twelve Data не вернул свечи.")
        raise RuntimeError("Twelve Data: " + str(message))
    candles = []
    for row in data["values"]:
        try:
            dt = datetime.strptime(row["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            candles.append({"time": int(dt.timestamp()), "open": float(row["open"]),
                            "high": float(row["high"]), "low": float(row["low"]),
                            "close": float(row["close"])})
        except (KeyError, TypeError, ValueError):
            continue
    candles.sort(key=lambda x: x["time"])
    if len(candles) < 60:
        raise RuntimeError(f"Twelve Data вернул только {len(candles)} свечей; нужно минимум 60.")
    return candles[-120:]

async def analyze(symbol, interval="1m"):
    symbol = symbol.upper().strip()
    candles = (await _candles(symbol, interval))[:-1]
    if len(candles) < 55:
        raise RuntimeError("Недостаточно завершённых Forex-свечей.")
    closes = [c["close"] for c in candles]
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    e9, e21 = ema(closes, 9), ema(closes, 21)
    e12, e26 = ema(closes, 12), ema(closes, 26)
    macd = [a-b for a,b in zip(e12[-len(e26):], e26)]
    macd_signal = ema(macd, 9)
    rv = rsi(closes)
    tr = [max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1]))
          for i in range(1, len(candles))]
    atr = sum(tr[-14:]) / 14
    recent = closes[-15:]
    path = sum(abs(b-a) for a,b in zip(recent[:-1], recent[1:]))
    strength = abs(recent[-1]-recent[0]) / max(path, 1e-12)
    bos, choch, sweep, structure = _structure(candles)
    buy = sum([e9[-1] > e21[-1], closes[-1] > e21[-1],
               macd[-1] > (macd_signal[-1] if macd_signal else 0),
               rv is not None and 50 < rv < 68, bos == "BULLISH BOS",
               sweep == "SELL-SIDE LIQUIDITY SWEPT", choch == "BULLISH CHOCH"])
    sell = sum([e9[-1] < e21[-1], closes[-1] < e21[-1],
                macd[-1] < (macd_signal[-1] if macd_signal else 0),
                rv is not None and 32 < rv < 50, bos == "BEARISH BOS",
                sweep == "BUY-SIDE LIQUIDITY SWEPT", choch == "BEARISH CHOCH"])
    signal = "WAIT"
    if strength >= 0.25 and buy >= 4 and buy > sell: signal = "BUY"
    elif strength >= 0.25 and sell >= 4 and sell > buy: signal = "SELL"
    regime = "RANGING"
    if strength >= 0.45: regime = "TRENDING UP" if closes[-1] > closes[-15] else "TRENDING DOWN"
    price = closes[-1]
    return {
        "market": "FOREX", "symbol": symbol, "interval": interval, "price": price,
        "signal": signal, "score": max(buy, sell), "score_max": 7, "rsi": rv,
        "ema9": e9[-1], "ema21": e21[-1], "macd": macd[-1], "atr": atr,
        "market_regime": regime, "smc_direction": structure, "bos": bos,
        "choch": choch, "liquidity_sweep": sweep, "trend_strength": strength,
        "entry": price if signal != "WAIT" else None,
        "stop_loss": price-1.5*atr if signal=="BUY" else price+1.5*atr if signal=="SELL" else None,
        "take_profit": price+2*atr if signal=="BUY" else price-2*atr if signal=="SELL" else None,
        "source": "Twelve Data Forex candles (third-party, read-only)",
        "note": "Анализ завершённых свечей; не гарантирует исход и не выполняет сделки.",
        "candles": candles[-100:]
    }
