"""Read-only BinoDex OTC candle adapter and technical analysis. No fabricated data."""
import os
import httpx

INTERVALS = {"30s": 30, "1m": 60, "5m": 300, "15m": 900}
ALLOWED_SYMBOLS = {
    "EUR/USD-OTC", "GBP/USD-OTC", "USD/JPY-OTC",
    "AUD/NZD-OTC", "EUR/JPY-OTC"
}

def ema(values, period):
    if len(values) < period:
        return []
    alpha = 2 / (period + 1)
    out = [sum(values[:period]) / period]
    for value in values[period:]:
        out.append(alpha * value + (1 - alpha) * out[-1])
    return out

def rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [b - a for a, b in zip(values[:-1], values[1:])]
    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    return 100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss)

async def _candles(symbol, interval):
    key = os.getenv("OTCHARTS_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "Не задан OTCHARTS_API_KEY. BinoDex не выдаёт официальный API-ключ; "
            "для чтения свечей нужен бесплатный ключ OTCharts в Render → Environment."
        )
    if symbol not in ALLOWED_SYMBOLS:
        raise ValueError("Этот инструмент не входит в текущий список из пяти доступных активов.")
    if interval not in INTERVALS:
        raise ValueError("Поддерживаются только 30s, 1m, 5m и 15m.")
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            "https://otcharts.com/v1/candles",
            params={"venue": "binodex", "symbol": symbol, "tf": INTERVALS[interval], "limit": 120},
            headers={"Authorization": "Bearer " + key},
        )
        if response.status_code in (401, 402, 403, 429):
            try:
                payload = response.json()
                provider_error = payload.get("error") or payload.get("message") or payload.get("detail")
            except (ValueError, TypeError):
                provider_error = None
            if response.status_code == 401:
                raise RuntimeError("OTCharts не принял ключ. Проверь OTCHARTS_API_KEY и подтверждение email в аккаунте OTCharts.")
            if response.status_code == 402:
                detail = f" Ответ OTCharts: {provider_error}" if provider_error else ""
                raise RuntimeError("OTCharts вернул 402: тариф или доступ API для этого аккаунта не активен. Это не ошибка Telegram или Render. Проверь раздел API plans в аккаунте OTCharts или напиши support@otcharts.com." + detail)
            if response.status_code == 403:
                detail = f" Ответ OTCharts: {provider_error}" if provider_error else ""
                raise RuntimeError("OTCharts запретил доступ к этому рынку или инструменту по текущему тарифу." + detail)
            detail = f" Ответ OTCharts: {provider_error}" if provider_error else ""
            raise RuntimeError("Лимит запросов OTCharts исчерпан; сигнал не сформирован." + detail)
        response.raise_for_status()
        data = response.json()
    rows = data.get("candles") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("Источник вернул неожиданный формат свечей.")
    candles = []
    for row in rows:
        try:
            candles.append({
                "time": int(row["time"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
            })
        except (KeyError, TypeError, ValueError):
            continue
    candles.sort(key=lambda candle: candle["time"])
    if len(candles) < 60:
        raise RuntimeError(f"Источник вернул только {len(candles)} свечей; нужно минимум 60.")
    return candles[-120:]

def _structure(candles):
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    closes = [c["close"] for c in candles]
    recent_high = max(highs[-21:-1])
    recent_low = min(lows[-21:-1])
    last = closes[-1]
    if last > recent_high:
        bos, trend = "BULLISH BOS", "BULLISH"
    elif last < recent_low:
        bos, trend = "BEARISH BOS", "BEARISH"
    else:
        bos, trend = "NO BOS", "NEUTRAL"
    sweep = "NONE"
    if highs[-1] > recent_high and last < recent_high:
        sweep = "BUY-SIDE LIQUIDITY SWEPT"
    elif lows[-1] < recent_low and last > recent_low:
        sweep = "SELL-SIDE LIQUIDITY SWEPT"
    if closes[-1] > closes[-5] and closes[-5] < closes[-9]:
        choch = "BULLISH CHOCH"
    elif closes[-1] < closes[-5] and closes[-5] > closes[-9]:
        choch = "BEARISH CHOCH"
    else:
        choch = "NONE"
    return bos, choch, sweep, trend

async def analyze(symbol, interval="1m"):
    symbol = symbol.upper().strip()
    if len(symbol) > 24 or symbol not in ALLOWED_SYMBOLS:
        raise ValueError("Неизвестный инструмент BinoDex OTC.")
    candles = await _candles(symbol, interval)
    # Last candle may still be forming; exclude it from the decision.
    candles = candles[:-1]
    if len(candles) < 55:
        raise RuntimeError("Недостаточно завершённых свечей для анализа.")
    closes = [c["close"] for c in candles]
    highs = [c["high"] for c in candles]
    lows = [c["low"] for c in candles]
    e9, e21 = ema(closes, 9), ema(closes, 21)
    e12, e26 = ema(closes, 12), ema(closes, 26)
    macd = [a - b for a, b in zip(e12[-len(e26):], e26)]
    macd_signal = ema(macd, 9)
    rv = rsi(closes)
    true_ranges = []
    for i in range(1, len(candles)):
        true_ranges.append(max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1])
        ))
    atr = sum(true_ranges[-14:]) / 14
    recent = closes[-15:]
    path = sum(abs(b - a) for a, b in zip(recent[:-1], recent[1:]))
    trend_strength = abs(recent[-1] - recent[0]) / max(path, 1e-12)
    bos, choch, sweep, structure = _structure(candles)
    buy = sum([
        e9[-1] > e21[-1], closes[-1] > e21[-1],
        macd[-1] > (macd_signal[-1] if macd_signal else 0),
        rv is not None and 50 < rv < 68, bos == "BULLISH BOS",
        sweep == "SELL-SIDE LIQUIDITY SWEPT", choch == "BULLISH CHOCH"
    ])
    sell = sum([
        e9[-1] < e21[-1], closes[-1] < e21[-1],
        macd[-1] < (macd_signal[-1] if macd_signal else 0),
        rv is not None and 32 < rv < 50, bos == "BEARISH BOS",
        sweep == "BUY-SIDE LIQUIDITY SWEPT", choch == "BEARISH CHOCH"
    ])
    signal = "WAIT"
    if trend_strength >= 0.25 and buy >= 4 and buy > sell:
        signal = "BUY"
    elif trend_strength >= 0.25 and sell >= 4 and sell > buy:
        signal = "SELL"
    regime = "RANGING"
    if trend_strength >= 0.45:
        regime = "TRENDING UP" if closes[-1] > closes[-15] else "TRENDING DOWN"
    if atr / max(closes[-1], 1e-12) > 0.008:
        regime = "HIGH VOLATILITY"
    price = closes[-1]
    return {
        "market": "BINODEX OTC", "symbol": symbol, "interval": interval,
        "price": price, "signal": signal, "score": max(buy, sell), "score_max": 7,
        "rsi": rv, "ema9": e9[-1], "ema21": e21[-1], "macd": macd[-1],
        "atr": atr, "market_regime": regime, "smc_direction": structure,
        "bos": bos, "choch": choch, "liquidity_sweep": sweep,
        "trend_strength": trend_strength,
        "entry": price if signal != "WAIT" else None,
        "stop_loss": price - 1.5 * atr if signal == "BUY" else price + 1.5 * atr if signal == "SELL" else None,
        "take_profit": price + 2 * atr if signal == "BUY" else price - 2 * atr if signal == "SELL" else None,
        "source": "OTCharts BinoDex market data (third-party, read-only)",
        "note": "Аналитическая оценка по закрытым свечам; не гарантирует исход и не выполняет сделки.",
        "candles": candles[-100:],
    }
