from __future__ import annotations
import logging, os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo, Update
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler
from signal_engine import analyze

logging.basicConfig(level=logging.INFO)
log=logging.getLogger("nova-signal")
TOKEN=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
APP_BASE_URL=os.getenv("APP_BASE_URL","").strip().rstrip("/")
PORT=int(os.getenv("PORT","8000"))
bot_app: Application|None=None

def fmt(v):
    return "—" if v is None else f"{v:.5f}"

def report(r):
    return (
      f"📊 NOVA SIGNAL · {r['market']}\n"
      f"Инструмент: {r['symbol']} · {r['interval']}\n"
      f"Направление: {r['signal']} · Сила: {r['score']}/{r['score_max']}\n"
      f"Цена: {fmt(r['price'])}\n"
      f"RSI: {fmt(r['rsi'])} · EMA 9/21: {fmt(r['ema9'])}/{fmt(r['ema21'])}\n"
      f"Режим рынка: {r['market_regime']}\n\n"
      f"🧠 SMC ANALYSIS\nСтруктура: {r['smc_direction']}\n"
      f"BOS: {r['bos']}\nCHOCH: {r['choch']}\n"
      f"💧 LIQUIDITY ANALYSIS\nСнятие ликвидности: {r['liquidity_sweep']}\n\n"
      f"Вход: {fmt(r['entry'])}\nСтоп: {fmt(r['stop_loss'])}\n"
      f"Цель: {fmt(r['take_profit'])}\nИсточник: {r['source']}\n\n"
      "Это технический анализ, не гарантия результата. Сделки бот не открывает."
    )

def menu():
    rows=[
      [InlineKeyboardButton("🌍 FOREX",callback_data="market:forex"),InlineKeyboardButton("⚡ OTC",callback_data="market:otc")],
    ]
    if APP_BASE_URL.startswith("https://"):
      rows.insert(0,[InlineKeyboardButton("Открыть NOVA Mini App",web_app=WebAppInfo(url=APP_BASE_URL))])
    return InlineKeyboardMarkup(rows)

async def start(update:Update,context:ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
      "NOVA SIGNAL — анализ Forex и OTC.\n\n"
      "Выбери рынок кнопками ниже.\n"
      "Команды:\n/forex EUR/USD — анализ Forex\n/otc EUR/USD-OTC — анализ OTC",
      reply_markup=menu())

async def _send_analysis(message,symbol,market,interval="5m"):
    await message.reply_text(f"Получаю свечи {symbol} ({market.upper()})…")
    try:
      result=await analyze(symbol,interval,market)
      await message.reply_text(report(result))
    except Exception as exc:
      await message.reply_text(f"Рынок пока недоступен: {exc}")

async def forex_command(update:Update,context:ContextTypes.DEFAULT_TYPE):
    symbol=context.args[0] if context.args else "EUR/USD"
    interval=context.args[1] if len(context.args)>1 else "5m"
    await _send_analysis(update.message,symbol,"forex",interval)

async def otc_command(update:Update,context:ContextTypes.DEFAULT_TYPE):
    symbol=context.args[0] if context.args else "EUR/USD-OTC"
    interval=context.args[1] if len(context.args)>1 else "1m"
    await _send_analysis(update.message,symbol,"otc",interval)

async def analyze_command(update:Update,context:ContextTypes.DEFAULT_TYPE):
    market="forex"; symbol="EUR/USD"; interval="5m"
    if context.args:
      if context.args[0].lower() in {"otc","forex"}:
        market=context.args[0].lower()
        if len(context.args)>1: symbol=context.args[1]
        if len(context.args)>2: interval=context.args[2]
      else:
        symbol=context.args[0]
        if len(context.args)>1: interval=context.args[1]
    await _send_analysis(update.message,symbol,market,interval)

async def callback(update:Update,context:ContextTypes.DEFAULT_TYPE):
    q=update.callback_query
    await q.answer()
    if q.data=="market:forex":
      await q.message.reply_text("🌍 FOREX\nПопулярные пары: EUR/USD, GBP/USD, USD/JPY, AUD/USD, USD/CHF.\nПример: /forex EUR/USD")
    elif q.data=="market:otc":
      await q.message.reply_text("⚡ OTC\nВыбери инструмент своего OTC-брокера.\nПример: /otc EUR/USD-OTC\nПоток котировок брокера должен быть подключён.")
      
async def help_command(update:Update,context:ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
      "/start — главное меню\n/forex EUR/USD — анализ валютной пары\n"
      "/otc EUR/USD-OTC — анализ OTC инструмента\n"
      "/analyze otc EUR/USD-OTC 1m — рынок, инструмент, таймфрейм")

@asynccontextmanager
async def lifespan(app:FastAPI):
    global bot_app
    if TOKEN:
      bot_app=Application.builder().token(TOKEN).build()
      bot_app.add_handler(CommandHandler("start",start))
      bot_app.add_handler(CommandHandler("help",help_command))
      bot_app.add_handler(CommandHandler("forex",forex_command))
      bot_app.add_handler(CommandHandler("otc",otc_command))
      bot_app.add_handler(CommandHandler("analyze",analyze_command))
      bot_app.add_handler(CallbackQueryHandler(callback))
      await bot_app.initialize(); await bot_app.start()
      await bot_app.updater.start_polling(drop_pending_updates=True)
      log.info("Telegram polling started")
    else:
      log.warning("TELEGRAM_BOT_TOKEN is not set; Telegram polling disabled")
    yield
    if bot_app:
      await bot_app.updater.stop(); await bot_app.stop(); await bot_app.shutdown()

app=FastAPI(title="NOVA SIGNAL",lifespan=lifespan)
app.mount("/static",StaticFiles(directory="web"),name="static")

@app.get("/")
async def home(): return FileResponse("web/index.html")

@app.get("/health")
async def health():
    return {"status":"ok","telegram_configured":bool(TOKEN),
      "forex_configured":bool(os.getenv("TWELVEDATA_API_KEY")),
      "otc_configured":bool(os.getenv("OTCHARTS_API_KEY")),"otc_provider":"OTCharts BinoDex (third-party, read-only)"}

@app.get("/api/analyze/{symbol:path}")
async def api_analyze(symbol:str,market:str="forex",interval:str="5m"):
    try: return await analyze(symbol,interval,market)
    except Exception as exc: raise HTTPException(status_code=400,detail=str(exc))

if __name__=="__main__":
    uvicorn.run(app,host="0.0.0.0",port=PORT)
