"""Market analysis adapters: Forex via Twelve Data; OTC via a user-configured broker feed.
No fabricated candles: missing provider configuration raises a clear error.
"""
import os
import httpx

TWELVEDATA_URL = "https://api.twelvedata.com/time_series"

def ema(values, period):
    if len(values) < period: return []
    alpha=2/(period+1); out=[sum(values[:period])/period]
    for v in values[period:]: out.append(alpha*v+(1-alpha)*out[-1])
    return out

def rsi(values, period=14):
    if len(values)<=period: return None
    d=[b-a for a,b in zip(values[:-1],values[1:])]
    g=[max(x,0) for x in d]; l=[max(-x,0) for x in d]
    ag=sum(g[:period])/period; al=sum(l[:period])/period
    for i in range(period,len(d)):
        ag=(ag*(period-1)+g[i])/period; al=(al*(period-1)+l[i])/period
    return 100.0 if al==0 else 100-100/(1+ag/al)

INTERVALS={"30s":None,"1m":"1min","5m":"5min","15m":"15min","30m":"30min","1h":"1h","4h":"4h","1d":"1day"}

async def _forex_candles(symbol, interval):
    if interval == "30s":
        raise RuntimeError("Таймфрейм 30 секунд доступен для BinoDex OTC; источник Twelve Data для Forex не предоставляет 30-секундные свечи.")
    key=os.getenv("TWELVEDATA_API_KEY","").strip()
    if not key:
        raise RuntimeError("Forex feed is not configured. Add TWELVEDATA_API_KEY in Render Environment.")
    pair=symbol.replace("_","/").replace("-","/").upper()
    if "/" not in pair and len(pair)==6: pair=pair[:3]+"/"+pair[3:]
    if "/" not in pair: raise ValueError("Forex pair format: EUR/USD or EURUSD.")
    async with httpx.AsyncClient(timeout=15) as client:
        response=await client.get(TWELVEDATA_URL,params={"symbol":pair,"interval":INTERVALS[interval],"outputsize":120,"apikey":key})
        response.raise_for_status(); data=response.json()
    if "values" not in data:
        raise RuntimeError(data.get("message","Forex provider returned no candle data."))
    return [{"time":int(__import__("datetime").datetime.fromisoformat(x["datetime"].replace("Z","+00:00")).timestamp()),"open":float(x["open"]),"high":float(x["high"]),"low":float(x["low"]),"close":float(x["close"])} for x in reversed(data["values"])]

async def _otc_candles(symbol, interval):
    # OTCharts is a third-party, read-only BinoDex market-data feed, not an official BinoDex API.
    key=os.getenv("OTCHARTS_API_KEY","").strip()
    if not key:
        raise RuntimeError("BinoDex OTC feed needs an OTCharts API key. Create a read-only key at otcharts.com, then add OTCHARTS_API_KEY in Render Environment.")
    tf_seconds={"30s":30,"1m":60,"5m":300,"15m":900,"30m":1800,"1h":3600,"4h":14400,"1d":86400}[interval]
    headers={"Authorization":"Bearer "+key}
    async with httpx.AsyncClient(timeout=20) as client:
        response=await client.get("https://otcharts.com/v1/candles",params={
            "venue":"binodex","symbol":symbol,"tf":tf_seconds,"limit":120
        },headers=headers)
        response.raise_for_status(); data=response.json()
    rows=data.get("candles") if isinstance(data,dict) else None
    if not isinstance(rows,list):
        raise RuntimeError("OTCharts returned an unexpected candle response.")
    candles=[]
    for row in rows:
        try: candles.append({"time":int(row["time"]),**{k:float(row[k]) for k in ("open","high","low","close")}})
        except (KeyError,TypeError,ValueError): continue
    if len(candles)<60: raise RuntimeError(f"BinoDex feed returned only {len(candles)} valid candles; at least 60 are needed.")
    return candles[-120:]

def _structure(candles):
    highs=[c["high"] for c in candles]; lows=[c["low"] for c in candles]; closes=[c["close"] for c in candles]
    recent_high=max(highs[-21:-1]); recent_low=min(lows[-21:-1]); last=closes[-1]; prev=closes[-2]
    if last>recent_high: bos="BULLISH BOS"; trend="BULLISH"
    elif last<recent_low: bos="BEARISH BOS"; trend="BEARISH"
    else: bos="NO BOS"; trend="NEUTRAL"
    sweep="NONE"
    if highs[-1]>recent_high and last<recent_high: sweep="BUY-SIDE LIQUIDITY SWEPT"
    elif lows[-1]<recent_low and last>recent_low: sweep="SELL-SIDE LIQUIDITY SWEPT"
    if closes[-1]>closes[-5] and closes[-5]<closes[-9]: choch="BULLISH CHOCH"
    elif closes[-1]<closes[-5] and closes[-5]>closes[-9]: choch="BEARISH CHOCH"
    else: choch="NONE"
    return bos,choch,sweep,trend

async def analyze(symbol, interval="5m", market="forex"):
    market=market.lower().strip()
    if market not in {"forex","otc"}: raise ValueError("Market must be forex or otc.")
    if interval not in INTERVALS: raise ValueError("Unsupported timeframe.")
    symbol=symbol.upper().strip()
    if not symbol or len(symbol)>20: raise ValueError("Invalid instrument symbol.")
    candles=await (_forex_candles(symbol,interval) if market=="forex" else _otc_candles(symbol,interval))
    # Drop the latest candle because it may still be forming.
    candles=candles[:-1]
    if len(candles)<55: raise RuntimeError("Not enough completed candles for analysis.")
    closes=[c["close"] for c in candles]; highs=[c["high"] for c in candles]; lows=[c["low"] for c in candles]
    e9=ema(closes,9); e21=ema(closes,21); e12=ema(closes,12); e26=ema(closes,26)
    macd=[a-b for a,b in zip(e12[-len(e26):],e26)]; ms=ema(macd,9)
    rv=rsi(closes); tr=[]
    for i in range(1,len(candles)):
        tr.append(max(highs[i]-lows[i],abs(highs[i]-closes[i-1]),abs(lows[i]-closes[i-1])))
    atr=sum(tr[-14:])/14; recent=closes[-15:]
    path=sum(abs(b-a) for a,b in zip(recent[:-1],recent[1:]))
    trend_strength=abs(recent[-1]-recent[0])/max(path,1e-12)
    bos,choch,sweep,structure=_structure(candles)
    buy=sum([e9[-1]>e21[-1],closes[-1]>e21[-1],macd[-1]>(ms[-1] if ms else 0),rv is not None and 50<rv<68,bos=="BULLISH BOS",sweep=="SELL-SIDE LIQUIDITY SWEPT",choch=="BULLISH CHOCH"])
    sell=sum([e9[-1]<e21[-1],closes[-1]<e21[-1],macd[-1]<(ms[-1] if ms else 0),rv is not None and 32<rv<50,bos=="BEARISH BOS",sweep=="BUY-SIDE LIQUIDITY SWEPT",choch=="BEARISH CHOCH"])
    signal="WAIT"
    if trend_strength>=0.25 and buy>=4 and buy>sell: signal="BUY"
    elif trend_strength>=0.25 and sell>=4 and sell>buy: signal="SELL"
    regime="RANGING"
    if trend_strength>=0.45: regime="TRENDING UP" if closes[-1]>closes[-15] else "TRENDING DOWN"
    if atr/max(closes[-1],1e-12)>0.008: regime="HIGH VOLATILITY"
    price=closes[-1]
    return {"market":market.upper(),"symbol":symbol,"interval":interval,"price":price,"signal":signal,
      "score":max(buy,sell),"score_max":7,"rsi":rv,"ema9":e9[-1],"ema21":e21[-1],
      "macd":macd[-1],"atr":atr,"market_regime":regime,"smc_direction":structure,
      "bos":bos,"choch":choch,"liquidity_sweep":sweep,"trend_strength":trend_strength,
      "entry":price if signal!="WAIT" else None,
      "stop_loss":price-1.5*atr if signal=="BUY" else price+1.5*atr if signal=="SELL" else None,
      "take_profit":price+2*atr if signal=="BUY" else price-2*atr if signal=="SELL" else None,
      "source":"Twelve Data Forex" if market=="forex" else "OTCharts BinoDex feed (third-party, read-only)",
      "note":"Technical analysis only; not a guarantee or trade execution.",
      "candles":candles[-100:]}
