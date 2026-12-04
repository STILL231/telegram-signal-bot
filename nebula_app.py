from __future__ import annotations
import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from signal_engine import analyze, ALLOWED_SYMBOLS, INTERVALS

BASE = Path(__file__).resolve().parent
PUBLIC = BASE / "public"
app = FastAPI(title="NEBULA TRADER", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["Content-Type"])

class AnalysisRequest(BaseModel):
    symbol: str = "EUR/USD-OTC"
    interval: str = "1m"

@app.get("/")
async def home():
    return FileResponse(PUBLIC / "index.html")

@app.get("/api/health")
async def health():
    return {"ok": True, "service": "NEBULA TRADER", "provider_configured": bool(os.getenv("OTCHARTS_API_KEY", "").strip())}

@app.get("/api/assets")
async def assets():
    return {"market": "BinoDex OTC", "symbols": sorted(ALLOWED_SYMBOLS), "intervals": list(INTERVALS)}

@app.post("/api/analyze")
async def run_analysis(payload: AnalysisRequest):
    symbol, interval = payload.symbol.upper().strip(), payload.interval
    if symbol not in ALLOWED_SYMBOLS or interval not in INTERVALS:
        raise HTTPException(status_code=400, detail="Неподдерживаемый инструмент или таймфрейм.")
    try:
        return await analyze(symbol, interval)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception:
        raise HTTPException(status_code=502, detail="Ошибка получения котировок. Сигнал не сформирован.")

@app.post("/api/scan")
async def scan(payload: AnalysisRequest):
    if payload.interval not in INTERVALS:
        raise HTTPException(status_code=400, detail="Неподдерживаемый таймфрейм.")
    results = []
    for symbol in sorted(ALLOWED_SYMBOLS):
        try:
            results.append(await analyze(symbol, payload.interval))
        except Exception as exc:
            results.append({"symbol": symbol, "signal": "WAIT", "error": str(exc)})
    actionable = [r for r in results if r.get("signal") in ("BUY", "SELL")]
    actionable.sort(key=lambda r: (r.get("score", 0), r.get("trend_strength", 0)), reverse=True)
    return {"interval": payload.interval, "results": results, "best": actionable[0] if actionable else None}

@app.get("/health")
async def health_legacy():
    return {"ok": True, "service": "NEBULA TRADER"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("nebula_app:app", host="0.0.0.0", port=int(os.getenv("PORT", "10000")))
