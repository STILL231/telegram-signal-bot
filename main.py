from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo, Update
from telegram.ext import Application, CommandHandler, ContextTypes

from signal_engine import analyze

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("nova-signal")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
APP_BASE_URL = os.getenv("APP_BASE_URL", "").strip().rstrip("/")
PORT = int(os.getenv("PORT", "8000"))
bot_app: Application | None = None


def fmt(value):
    return "—" if value is None else f"{value:.5f}"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [[InlineKeyboardButton("Открыть NOVA Mini App",
                web_app=WebAppInfo(url=APP_BASE_URL))]] if APP_BASE_URL.startswith("https://") else []
    keyboard += [[InlineKeyboardButton("Анализ BTCUSDT", callback_data="analyze:BTCUSDT")]]
    await update.message.reply_text(
        "NOVA SIGNAL — анализ рынка\n\n"
        "Команда: /analyze BTCUSDT\n"
        "Данные: публичные свечи Binance Spot. Торговые ордера не размещаются.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def analyze_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    symbol = context.args[0].upper() if context.args else "BTCUSDT"
    await update.message.reply_text(f"Получаю реальные свечи {symbol}…")
    try:
        result = await analyze(symbol)
        text = (
            f"{result['symbol']} · {result['interval']}\n"
            f"Сигнал: {result['signal']} ({result['score']}/{result['score_max']})\n"
            f"Цена: {fmt(result['price'])}\n"
            f"RSI: {fmt(result['rsi'])}\n"
            f"EMA 9 / 21: {fmt(result['ema9'])} / {fmt(result['ema21'])}\n"
            f"Вход: {fmt(result['entry'])}\n"
            f"Стоп: {fmt(result['stop_loss'])}\n"
            f"Цель: {fmt(result['take_profit'])}\n\n"
            f"Источник: {result['source']}\n"
            "Это техническая оценка, не гарантия результата."
        )
        await update.message.reply_text(text)
    except Exception as exc:
        await update.message.reply_text(f"Не удалось получить анализ: {exc}")


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data.startswith("analyze:"):
        context.args = [query.data.split(":", 1)[1]]
        # callback has no message command; run the same analysis path.
        try:
            result = await analyze(context.args[0])
            await query.message.reply_text(
                f"{result['symbol']} · {result['interval']}\n"
                f"{result['signal']} ({result['score']}/{result['score_max']})\n"
                f"Цена: {fmt(result['price'])} · RSI: {fmt(result['rsi'])}\n"
                f"Вход: {fmt(result['entry'])}\nСтоп: {fmt(result['stop_loss'])}\n"
                f"Цель: {fmt(result['take_profit'])}\n"
                "Источник: Binance public spot candles"
            )
        except Exception as exc:
            await query.message.reply_text(f"Ошибка анализа: {exc}")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Команды:\n/start — меню\n/analyze BTCUSDT — анализ пары\n"
        "Примеры: ETHUSDT, SOLUSDT, BTCUSDT"
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    global bot_app
    if TOKEN:
        bot_app = Application.builder().token(TOKEN).build()
        bot_app.add_handler(CommandHandler("start", start))
        bot_app.add_handler(CommandHandler("analyze", analyze_command))
        bot_app.add_handler(CommandHandler("help", help_command))
        from telegram.ext import CallbackQueryHandler
        bot_app.add_handler(CallbackQueryHandler(button_callback))
        await bot_app.initialize()
        await bot_app.start()
        await bot_app.updater.start_polling(drop_pending_updates=True)
        log.info("Telegram polling started")
    else:
        log.warning("TELEGRAM_BOT_TOKEN is not set; web app runs without Telegram polling")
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
    return {"status": "ok", "telegram_configured": bool(TOKEN)}


@app.get("/api/analyze/{symbol}")
async def api_analyze(symbol: str, interval: str = "5m"):
    try:
        return await analyze(symbol, interval)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
