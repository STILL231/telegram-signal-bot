from __future__ import annotations
import logging, os, time
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Update, WebAppInfo
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler
from signal_engine import analyze
from forex_engine import analyze as analyze_forex

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("binodex-signal")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
PORT = int(os.getenv("PORT", "8000"))
WEBAPP_URL = os.getenv("WEBAPP_URL", "https://nova-signal-still231.onrender.com").strip().rstrip("/")
bot_app: Application | None = None

# Free OTCharts tier is limited to five symbols. Keep the list explicit and never
# pretend this is the complete BinoDex catalogue.
ASSETS = ["EUR/USD-OTC", "GBP/USD-OTC", "USD/JPY-OTC", "AUD/NZD-OTC", "EUR/JPY-OTC"]
TIMEFRAMES = ["30s", "1m", "5m", "15m"]
LAST_REQUEST: dict[int, float] = {}
COOLDOWN_SECONDS = 8

def fmt(v):
    return "—" if v is None else f"{v:.5f}"

def terminal_text(context):
    symbol = context.user_data.get("symbol", ASSETS[0])
    interval = context.user_data.get("interval", "1m")
    return (
        "✦ <b>NEBULA SIGNAL</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🌐 Площадка: <b>BinoDex OTC</b>\n"
        f"💱 Инструмент: <b>{symbol}</b>\n"
        f"⏱ Таймфрейм: <b>{interval}</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Выбери инструмент и таймфрейм, затем запроси анализ.\n"
        "<i>Бот читает котировки и не открывает сделки.</i>"
    )

def terminal_keyboard(context):
    symbol = context.user_data.get("symbol", ASSETS[0])
    interval = context.user_data.get("interval", "1m")
    rows = [[InlineKeyboardButton("🚀 ОТКРЫТЬ MINI APP", web_app=WebAppInfo(url=WEBAPP_URL))]]
    rows.append([InlineKeyboardButton("💱 ВЫБРАТЬ АКТИВ", callback_data="assets")])
    rows.append([
        InlineKeyboardButton(("✓ " if interval == "30s" else "") + "30 SEC", callback_data="tf:30s"),
        InlineKeyboardButton(("✓ " if interval == "1m" else "") + "1 MIN", callback_data="tf:1m"),
    ])
    rows.append([
        InlineKeyboardButton(("✓ " if interval == "5m" else "") + "5 MIN", callback_data="tf:5m"),
        InlineKeyboardButton(("✓ " if interval == "15m" else "") + "15 MIN", callback_data="tf:15m"),
    ])
    rows.append([InlineKeyboardButton("⚡ ПОЛУЧИТЬ АНАЛИЗ", callback_data="signal")])
    return InlineKeyboardMarkup(rows)

def assets_keyboard():
    rows = [[InlineKeyboardButton(pair, callback_data="pair:" + pair)] for pair in ASSETS]
    rows.append([InlineKeyboardButton("⬅️ НАЗАД", callback_data="home")])
    return InlineKeyboardMarkup(rows)

def report(r):
    direction = {"BUY": "🟢 BUY · ВВЕРХ", "SELL": "🔴 SELL · ВНИЗ", "WAIT": "⚪ WAIT · НЕТ СИГНАЛА"}.get(r["signal"], r["signal"])
    return (
        "⚡ <b>BINODEX SIGNAL</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"📊 <b>{r['symbol']}</b> · BinoDex OTC\n"
        f"⏱ Таймфрейм: <b>{r['interval']}</b>\n"
        f"🎯 Направление: <b>{direction}</b>\n"
        f"📶 Условия: <b>{r['score']}/{r['score_max']}</b>\n"
        f"💰 Цена: <code>{fmt(r['price'])}</code>\n"
        f"📉 RSI: {fmt(r['rsi'])}\n"
        f"EMA 9/21: {fmt(r['ema9'])} / {fmt(r['ema21'])}\n"
        f"Режим: {r['market_regime']}\n\n"
        "🧠 <b>SMC ANALYSIS</b>\n"
        f"Структура: {r['smc_direction']}\nBOS: {r['bos']}\nCHOCH: {r['choch']}\n"
        f"💧 Ликвидность: {r['liquidity_sweep']}\n\n"
        f"Источник котировок: {r['source']}\n"
        "<i>Только аналитическая информация. Это не гарантия результата и не команда на сделку.</i>"
    )

async def show_terminal(target, context, edit=False):
    if edit:
        await target.edit_message_text(terminal_text(context), reply_markup=terminal_keyboard(context), parse_mode="HTML")
    else:
        await target.reply_text(terminal_text(context), reply_markup=terminal_keyboard(context), parse_mode="HTML")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.setdefault("symbol", ASSETS[0])
    context.user_data.setdefault("interval", "1m")
    await show_terminal(update.message, context)

async def _send_analysis(message, user_id, symbol, interval):
    now = time.monotonic()
    previous = LAST_REQUEST.get(user_id, 0)
    if now - previous < COOLDOWN_SECONDS:
        await message.reply_text("⏳ Подожди несколько секунд перед следующим запросом.")
        return
    LAST_REQUEST[user_id] = now
    await message.reply_text(f"⏳ Получаю свечи BinoDex: {symbol} · {interval}…")
    try:
        result = await analyze(symbol, interval)
        await message.reply_text(report(result), parse_mode="HTML")
    except Exception as exc:
        await message.reply_text(
            f"⚠️ Анализ не выполнен: {exc}\n"
            "Бот не подставляет случайные цены и не выдаёт выдуманные сигналы."
        )

async def otc_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    symbol = context.args[0] if context.args else ASSETS[0]
    interval = context.args[1] if len(context.args) > 1 else "1m"
    if symbol not in ASSETS or interval not in TIMEFRAMES:
        await update.message.reply_text("Формат: /otc EUR/USD-OTC 1m\nДоступные таймфреймы: 30s, 1m, 5m, 15m.")
        return
    await _send_analysis(update.message, update.effective_user.id, symbol, interval)

async def forex_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    symbol = context.args[0].upper() if context.args else "EUR/USD"
    interval = context.args[1] if len(context.args) > 1 else "1m"
    try:
        result = await analyze_forex(symbol, interval)
        await update.message.reply_text(report(result).replace("BinoDex OTC", "Forex"), parse_mode="HTML")
    except Exception as exc:
        await update.message.reply_text(f"⚠️ Forex-анализ не выполнен: {exc}")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "/start — открыть NEBULA SIGNAL Mini App\n"
        "/otc EUR/USD-OTC 1m — анализ BinoDex OTC\n"
        "/forex EUR/USD 1m — анализ Forex\n"
        "BinoDex: 30s, 1m, 5m, 15m. Forex: 1m, 5m, 15m."
    )

async def callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data or ""
    if data == "home":
        await show_terminal(q, context, edit=True)
    elif data == "assets":
        await q.edit_message_text("💱 <b>ВЫБЕРИ ИНСТРУМЕНТ BINODEX</b>", reply_markup=assets_keyboard(), parse_mode="HTML")
    elif data.startswith("pair:"):
        symbol = data.split(":", 1)[1]
        if symbol in ASSETS:
            context.user_data["symbol"] = symbol
        await show_terminal(q, context, edit=True)
    elif data.startswith("tf:"):
        interval = data.split(":", 1)[1]
        if interval in TIMEFRAMES:
            context.user_data["interval"] = interval
        await show_terminal(q, context, edit=True)
    elif data == "signal":
        symbol = context.user_data.get("symbol", ASSETS[0])
        interval = context.user_data.get("interval", "1m")
        await _send_analysis(q.message, q.from_user.id, symbol, interval)
        await show_terminal(q.message, context)

@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot_app
    if TOKEN:
        bot_app = Application.builder().token(TOKEN).build()
        bot_app.add_handler(CommandHandler("start", start))
        bot_app.add_handler(CommandHandler("help", help_command))
        bot_app.add_handler(CommandHandler("otc", otc_command))
        bot_app.add_handler(CommandHandler("forex", forex_command))
        bot_app.add_handler(CallbackQueryHandler(callback))
        await bot_app.initialize()
        # Expose the Mini App through Telegram's persistent chat menu as well
        # as the /start inline button.
        try:
            await bot_app.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="Открыть терминал",
                    web_app=WebAppInfo(url=WEBAPP_URL),
                )
            )
            log.info("Telegram Mini App chat menu button configured")
        except Exception:
            log.exception("Could not configure Telegram Mini App menu button")
        await bot_app.start()
        await bot_app.updater.start_polling(drop_pending_updates=True)
        log.info("BinoDex Telegram polling started")
    else:
        log.warning("TELEGRAM_BOT_TOKEN is not set; Telegram polling disabled")
    yield
    if bot_app:
        await bot_app.updater.stop()
        await bot_app.stop()
        await bot_app.shutdown()

app = FastAPI(title="NEBULA SIGNAL", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="web"), name="static")

@app.get("/")
async def home():
    return FileResponse("web/index.html")

@app.get("/health")
async def health():
    return {
        "status": "ok",
        "telegram_configured": bool(TOKEN),
        "binodex_data_key_configured": bool(os.getenv("OTCHARTS_API_KEY")),
        "provider": "OTCharts BinoDex read-only; third-party, not official"
    }

@app.get("/api/scan")
async def api_scan(interval: str = "1m"):
    if interval not in TIMEFRAMES:
        raise HTTPException(status_code=400, detail="Поддерживаются 30s, 1m, 5m и 15m.")
    results = []
    # Sequential requests reduce bursts against the free third-party data tier.
    for symbol in ASSETS:
        try:
            item = await analyze(symbol, interval)
            results.append({
                "symbol": symbol, "signal": item["signal"],
                "score": item["score"], "price": item["price"],
                "rsi": item["rsi"], "market_regime": item["market_regime"],
                "error": None
            })
        except Exception as exc:
            results.append({"symbol": symbol, "signal": "ERROR", "score": None,
                            "price": None, "rsi": None, "market_regime": "—",
                            "error": str(exc)})
    actionable = [x for x in results if x["signal"] in ("BUY", "SELL")]
    best = max(actionable, key=lambda x: x["score"], default=None)
    return {"market": "BINODEX OTC", "interval": interval,
            "scanned": len(results), "signals": results,
            "best_signal": best,
            "note": "Сканирование ограничено пятью инструментами доступного тарифа источника данных."}


@app.get("/api/analyze/{symbol:path}")
async def api_analyze(symbol: str, interval: str = "1m"):
    try:
        return await analyze(symbol, interval)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/forex/analyze/{symbol:path}")
async def api_forex_analyze(symbol: str, interval: str = "1m"):
    try:
        return await analyze_forex(symbol, interval)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@app.get("/api/forex/scan")
async def api_forex_scan(interval: str = "1m"):
    from forex_engine import ALLOWED_SYMBOLS
    if interval not in ("1m", "5m", "15m"):
        raise HTTPException(status_code=400, detail="Для Forex доступны 1m, 5m и 15m.")
    results = []
    for symbol in sorted(ALLOWED_SYMBOLS):
        try:
            item = await analyze_forex(symbol, interval)
            results.append({"symbol": symbol, "signal": item["signal"], "score": item["score"],
                            "price": item["price"], "rsi": item["rsi"], "market_regime": item["market_regime"],
                            "error": None})
        except Exception as exc:
            results.append({"symbol": symbol, "signal": "ERROR", "score": None, "price": None,
                            "rsi": None, "market_regime": "—", "error": str(exc)})
    actionable = [x for x in results if x["signal"] in ("BUY", "SELL")]
    best = max(actionable, key=lambda x: x["score"], default=None)
    return {"market": "FOREX", "interval": interval, "scanned": len(results),
            "signals": results, "best_signal": best}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
