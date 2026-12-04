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
log = logging.getLogger("nova-signal")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
APP_BASE_URL = os.getenv("APP_BASE_URL", "").strip().rstrip("/")
PORT = int(os.getenv("PORT", "8000"))
bot_app: Application | None = None

FOREX_PAIRS = ["EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "USD/CHF", "USD/CAD", "NZD/USD", "EUR/JPY"]
OTC_PAIRS = ["EUR/USD-OTC", "GBP/USD-OTC", "USD/JPY-OTC", "AUD/NZD-OTC", "EUR/JPY-OTC", "GBP/JPY-OTC"]

def fmt(v):
    return "—" if v is None else f"{v:.5f}"

def terminal_text(context):
    market = context.user_data.get("market", "forex")
    symbol = context.user_data.get("symbol", "USD/JPY" if market == "forex" else "USD/JPY-OTC")
    interval = context.user_data.get("interval", "1m")
    market_label = "FOREX" if market == "forex" else "OTC"
    return (
        "📈 <b>NOVA SIGNAL · TRADE TERMINAL</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🌐 Рынок: <b>{market_label}</b>\n"
        f"💱 Актив: <b>{symbol}</b>\n"
        f"⏱ Экспирация: <b>{interval}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выбери рынок и актив, затем нажми «ПОЛУЧИТЬ СИГНАЛ».\n"
        "<i>Бот анализирует рынок, но не открывает сделки.</i>"
    )

def terminal_keyboard(context):
    market = context.user_data.get("market", "forex")
    interval = context.user_data.get("interval", "1m")
    rows = []
    if APP_BASE_URL.startswith("https://"):
        rows.append([InlineKeyboardButton("🚀 ОТКРЫТЬ TRADE TERMINAL", web_app=WebAppInfo(url=APP_BASE_URL))])
    rows.extend([
        [InlineKeyboardButton("🌍 FOREX" + (" ✓" if market == "forex" else ""), callback_data="market:forex"),
         InlineKeyboardButton("⚡ OTC" + (" ✓" if market == "otc" else ""), callback_data="market:otc")],
        [InlineKeyboardButton("💱 ВЫБРАТЬ АКТИВ", callback_data="assets")],
        [InlineKeyboardButton(("✓ " if interval == "1m" else "") + "1 MIN", callback_data="tf:1m"),
         InlineKeyboardButton(("✓ " if interval == "5m" else "") + "5 MIN", callback_data="tf:5m"),
         InlineKeyboardButton(("✓ " if interval == "15m" else "") + "15 MIN", callback_data="tf:15m")],
    ])
    if market == "otc":
        rows.append([InlineKeyboardButton(("✓ " if interval == "30s" else "") + "⚡ 30 SEC", callback_data="tf:30s")])
    rows.extend([
        [InlineKeyboardButton("⚡ ПОЛУЧИТЬ СИГНАЛ", callback_data="signal")],
    ])
    return InlineKeyboardMarkup(rows)

def assets_keyboard(context):
    market = context.user_data.get("market", "forex")
    pairs = FOREX_PAIRS if market == "forex" else OTC_PAIRS
    rows = [[InlineKeyboardButton(pair, callback_data="pair:" + market + ":" + pair)] for pair in pairs]
    rows.append([InlineKeyboardButton("⬅️ НАЗАД", callback_data="home")])
    return InlineKeyboardMarkup(rows)

def report(r):
    direction = {"BUY": "🟢 BUY · ВВЕРХ", "SELL": "🔴 SELL · ВНИЗ", "WAIT": "⚪ WAIT · НЕТ СИГНАЛА"}.get(r["signal"], r["signal"])
    return (
        "⚡ <b>NOVA SIGNAL</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📊 <b>{r['symbol']}</b> · {r['market']}\n"
        f"⏱ Экспирация: <b>{r['interval']}</b>\n"
        f"🎯 Направление: <b>{direction}</b>\n"
        f"📶 Сила условий: <b>{r['score']}/{r['score_max']}</b>\n"
        f"💰 Цена: <code>{fmt(r['price'])}</code>\n"
        f"📉 RSI: {fmt(r['rsi'])}\n"
        f"EMA 9/21: {fmt(r['ema9'])} / {fmt(r['ema21'])}\n"
        f"Режим: {r['market_regime']}\n\n"
        "🧠 <b>SMC ANALYSIS</b>\n"
        f"Структура: {r['smc_direction']}\nBOS: {r['bos']}\nCHOCH: {r['choch']}\n"
        f"💧 Ликвидность: {r['liquidity_sweep']}\n\n"
        f"Источник котировок: {r['source']}\n"
        "<i>Только аналитический сигнал. Не гарантия результата и не команда на автоматическую сделку.</i>"
    )

async def show_terminal(update_or_message, context, edit=False):
    text = terminal_text(context)
    keyboard = terminal_keyboard(context)
    if edit:
        await update_or_message.edit_message_text(text, reply_markup=keyboard, parse_mode="HTML")
    else:
        await update_or_message.reply_text(text, reply_markup=keyboard, parse_mode="HTML")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.setdefault("market", "forex")
    context.user_data.setdefault("symbol", "USD/JPY")
    context.user_data.setdefault("interval", "1m")
    await show_terminal(update.message, context)

async def _send_analysis(message, symbol, market, interval="1m"):
    await message.reply_text(f"⏳ Запрашиваю закрытые свечи {symbol} ({market.upper()}, {interval})…")
    try:
        result = await analyze(symbol, interval, market)
        await message.reply_text(report(result), parse_mode="HTML")
    except Exception as exc:
        await message.reply_text(f"⚠️ Не удалось получить сигнал: {exc}\nПроверь подключение источника котировок.")

async def forex_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    symbol = context.args[0] if context.args else "EUR/USD"
    interval = context.args[1] if len(context.args) > 1 else "1m"
    await _send_analysis(update.message, symbol, "forex", interval)

async def otc_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    symbol = context.args[0] if context.args else "EUR/USD-OTC"
    interval = context.args[1] if len(context.args) > 1 else "1m"
    await _send_analysis(update.message, symbol, "otc", interval)

async def analyze_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    market, symbol, interval = "forex", "EUR/USD", "1m"
    if context.args:
        if context.args[0].lower() in {"otc", "forex"}:
            market = context.args[0].lower()
            if len(context.args) > 1: symbol = context.args[1]
            if len(context.args) > 2: interval = context.args[2]
        else:
            symbol = context.args[0]
            if len(context.args) > 1: interval = context.args[1]
    await _send_analysis(update.message, symbol, market, interval)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start — открыть Trade Terminal\n"
        "/forex EUR/USD 1m — анализ Forex\n"
        "/otc EUR/USD-OTC 1m — анализ OTC\n"
        "/analyze otc EUR/USD-OTC 1m — общий анализ"
    )

async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data or ""
    if data == "home":
        await show_terminal(q, context, edit=True)
        return
    if data.startswith("market:"):
        market = data.split(":", 1)[1]
        context.user_data["market"] = market
        context.user_data["symbol"] = "USD/JPY" if market == "forex" else "USD/JPY-OTC"
        context.user_data["interval"] = "1m"
        await show_terminal(q, context, edit=True)
        return
    if data == "assets":
        await q.edit_message_text(
            "💱 <b>ВЫБЕРИ ИНСТРУМЕНТ</b>\n"
            "Рынок: " + context.user_data.get("market", "forex").upper(),
            reply_markup=assets_keyboard(context), parse_mode="HTML"
        )
        return
    if data.startswith("pair:"):
        _, market, symbol = data.split(":", 2)
        context.user_data["market"] = market
        context.user_data["symbol"] = symbol
        await show_terminal(q, context, edit=True)
        return
    if data.startswith("tf:"):
        chosen = data.split(":", 1)[1]
        if chosen == "30s" and context.user_data.get("market", "forex") != "otc":
            await q.answer("30 секунд доступны только для BinoDex OTC.", show_alert=True)
            return
        context.user_data["interval"] = chosen
        await show_terminal(q, context, edit=True)
        return
    if data == "signal":
        market = context.user_data.get("market", "forex")
        symbol = context.user_data.get("symbol", "USD/JPY")
        interval = context.user_data.get("interval", "1m")
        await q.message.reply_text(f"⏳ Анализирую {symbol} · {interval}…")
        try:
            result = await analyze(symbol, interval, market)
            await q.message.reply_text(report(result), parse_mode="HTML")
        except Exception as exc:
            await q.message.reply_text(
                f"⚠️ Источник данных пока недоступен: {exc}\n"
                "Сигнал не сформирован — бот не подставляет случайные котировки."
            )
        await show_terminal(q.message, context)
        return

@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot_app
    if TOKEN:
        bot_app = Application.builder().token(TOKEN).build()
        bot_app.add_handler(CommandHandler("start", start))
        bot_app.add_handler(CommandHandler("help", help_command))
        bot_app.add_handler(CommandHandler("forex", forex_command))
        bot_app.add_handler(CommandHandler("otc", otc_command))
        bot_app.add_handler(CommandHandler("analyze", analyze_command))
        bot_app.add_handler(CallbackQueryHandler(callback))
        await bot_app.initialize()
        await bot_app.start()
        await bot_app.updater.start_polling(drop_pending_updates=True)
        log.info("Telegram polling started")
    else:
        log.warning("TELEGRAM_BOT_TOKEN is not set; Telegram polling disabled")
    yield
    if bot_app:
        await bot_app.updater.stop()
        await bot_app.stop()
        await bot_app.shutdown()

app = FastAPI(title="NOVA SIGNAL", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="web"), name="static")

@app.get("/")
async def home():
    return FileResponse("web/index.html")

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "telegram_configured": bool(TOKEN),
        "forex_configured": bool(os.getenv("TWELVEDATA_API_KEY")),
        "otc_configured": bool(os.getenv("OTCHARTS_API_KEY")),
        "otc_provider": "OTCharts BinoDex (third-party, read-only)"
    }

@app.get("/api/analyze/{symbol:path}")
async def api_analyze(symbol: str, market: str = "forex", interval: str = "1m"):
    try:
        return await analyze(symbol, interval, market)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
