from __future__ import annotations
import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from signal_engine import analyze, ALLOWED_SYMBOLS, INTERVALS

app = FastAPI(title="NEBULA TRADER API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://nebula-trader.onrender.com"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

class AnalysisRequest(BaseModel):
    symbol: str
    interval: str = "1m"

@app.get("/api/health")
async def health():
    return {"ok": True, "service": "NEBULA TRADER", "provider_configured": bool(os.getenv("OTCHARTS_API_KEY", "").strip())}

@app.get("/api/assets")
async def assets():
    return {"market": "BinoDex OTC", "symbols": sorted(ALLOWED_SYMBOLS), "intervals": list(INTERVALS)}

@app.post("/api/analyze")
async def run_analysis(payload: AnalysisRequest):
    try:
        return await analyze(payload.symbol, payload.interval)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise HTTPException(status_code=502, detail="Ошибка получения котировок. Сигнал не сформирован.")

@app.post("/api/scan")
async def scan(payload: AnalysisRequest):
    results = []
    for symbol in sorted(ALLOWED_SYMBOLS):
        try:
            results.append(await analyze(symbol, payload.interval))
        except Exception as exc:
            results.append({"symbol": symbol, "signal": "WAIT", "error": str(exc)})
    actionable = [r for r in results if r.get("signal") in ("BUY", "SELL")]
    actionable.sort(key=lambda r: r.get("score", 0), reverse=True)
    return {"interval": payload.interval, "results": results, "best": actionable[0] if actionable else None}

public_dir = Path(__file__).parent / "public"
app.mount("/", StaticFiles(directory=public_dir, html=True), name="site")
