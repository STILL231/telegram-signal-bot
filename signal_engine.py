"""Read-only technical analysis using public Binance Spot candles."""
import httpx

BINANCE_URL = "https://api.binance.com/api/v3/klines"

def ema(values, period):
    if len(values) < period:
        return []
    alpha = 2 / (period + 1)
    result = [sum(values[:period]) / period]
    for value in values[period:]:
        result.append(alpha * value + (1 - alpha) * result[-1])
    return result

def rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [b-a for a,b in zip(values[:-1], values[1:])]
    gains = [max(x,0) for x in changes]
    losses = [max(-x,0) for x in changes]
    avg_gain = sum(gains[:period])/period
    avg_loss = sum(losses[:period])/period
    for i in range(period, len(changes)):
        avg_gain = (avg_gain*(period-1)+gains[i])/period
        avg_loss = (avg_loss*(period-1)+losses[i])/period
    return 100.0 if avg_loss == 0 else 100 - 100/(1+avg_gain/avg_loss)

async def analyze(symbol, interval="5m"):
    symbol = symbol.upper().strip()
    if not symbol.isalnum() or not 6 <= len(symbol) <= 20:
        raise ValueError("Укажи символ Binance, например BTCUSDT.")
    if interval not in {"1m","5m","15m","1h","4h","1d"}:
        raise ValueError("Неподдерживаемый интервал.")
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.get(BINANCE_URL, params={"symbol":symbol,"interval":interval,"limit":120})
        response.raise_for_status()
        raw = response.json()
    if not isinstance(raw,list) or len(raw)<60:
        raise ValueError("Недостаточно свечей для анализа.")
    candles=raw[:-1]  # exclude unfinished candle
    closes=[float(c[4]) for c in candles]
    highs=[float(c[2]) for c in candles]
    lows=[float(c[3]) for c in candles]
    fast,slow=ema(closes,9),ema(closes,21)
    rsi_value=rsi(closes)
    ef,es=ema(closes,12),ema(closes,26)
    macd=[a-b for a,b in zip(ef[-len(es):],es)]
    sig=ema(macd,9)
    macd_now=macd[-1]
    macd_sig=sig[-1] if sig else 0.0
    tr=[]
    for i in range(1,len(candles)):
        tr.append(max(highs[i]-lows[i],abs(highs[i]-closes[i-1]),abs(lows[i]-closes[i-1])))
    atr=sum(tr[-14:])/14
    recent=closes[-15:]
    path=sum(abs(b-a) for a,b in zip(recent[:-1],recent[1:]))
    strength=abs(recent[-1]-recent[0])/max(path,1e-12)
    buy=sum([fast[-1]>slow[-1],closes[-1]>slow[-1],macd_now>macd_sig,rsi_value is not None and 50<rsi_value<68,closes[-1]>closes[-2]])
    sell=sum([fast[-1]<slow[-1],closes[-1]<slow[-1],macd_now<macd_sig,rsi_value is not None and 32<rsi_value<50,closes[-1]<closes[-2]])
    signal="WAIT"
    if strength>=0.28 and buy>=4 and buy>sell: signal="BUY"
    elif strength>=0.28 and sell>=4 and sell>buy: signal="SELL"
    price=closes[-1]
    return {"symbol":symbol,"interval":interval,"price":price,"rsi":rsi_value,
      "ema9":fast[-1],"ema21":slow[-1],"macd":macd_now,"macd_signal":macd_sig,
      "trend_strength_proxy":strength,"atr":atr,"signal":signal,
      "score":max(buy,sell),"score_max":5,"entry":price if signal!="WAIT" else None,
      "stop_loss":price-1.5*atr if signal=="BUY" else price+1.5*atr if signal=="SELL" else None,
      "take_profit":price+2*atr if signal=="BUY" else price-2*atr if signal=="SELL" else None,
      "source":"Binance public spot candles",
      "note":"Техническая оценка, не гарантия результата. Индикатор силы тренда — упрощённый proxy, не ADX."}
