import os
import json
import queue
import threading
import uvicorn
from dotenv import load_dotenv
from fastapi.responses import StreamingResponse

load_dotenv()
from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import sys
from pathlib import Path
ML_DIR = Path(__file__).resolve().parent
if str(ML_DIR) not in sys.path:
    sys.path.insert(0, str(ML_DIR))

from predict import analyze, clip_readiness, load_clip

app = FastAPI(title="VeriLens ML Service", description="Multimodal Misinformation Verification with CLIP")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class AnalyzeRequest(BaseModel):
    image_url: str
    claim: Optional[str] = ""
    language: Optional[str] = "auto"
    type: Optional[str] = "image-text"

@app.on_event("startup")
def startup():
    # On a provisioned worker, load once at boot rather than during a user request.
    # The free instance must keep ENABLE_CLIP unset because it cannot hold CLIP.
    if os.getenv("ENABLE_CLIP", "").lower() in {"1", "true", "yes"}:
        load_clip()

@app.get("/health")
def health():
    return {"status": "ok", "service": "verilens-ml", "visual_alignment": clip_readiness()}

@app.get("/readiness")
def readiness():
    """Expose capability readiness; /health alone is only a process liveness check."""
    clip = clip_readiness()
    status = "ready" if (not clip["enabled"] or clip["ready"]) else "degraded"
    return {"status": status, "text_pdf": True, "visual_alignment": clip}

@app.post("/analyze")
def analyze_endpoint(payload: AnalyzeRequest, x_api_key: Optional[str] = Header(None)):
    expected_key = os.getenv("ML_API_KEY")
    if expected_key and x_api_key != expected_key:
        raise HTTPException(status_code=401, detail="Invalid API key")

    try:
        result = analyze(
            image_url=payload.image_url,
            claim=payload.claim,
            language=payload.language or "auto",
            input_type=payload.type or "image-text"
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/analyze/stream")
def analyze_stream_endpoint(payload: AnalyzeRequest, x_api_key: Optional[str] = Header(None)):
    """Same as /analyze, but streams progress events as JSON lines, ending with a 'result' or 'error' line."""
    expected_key = os.getenv("ML_API_KEY")
    if expected_key and x_api_key != expected_key:
        raise HTTPException(status_code=401, detail="Invalid API key")

    events: "queue.Queue" = queue.Queue()

    def run():
        try:
            result = analyze(
                image_url=payload.image_url,
                claim=payload.claim,
                language=payload.language or "auto",
                input_type=payload.type or "image-text",
                on_event=events.put,
            )
            events.put({"event": "result", "result": result})
        except Exception as e:
            events.put({"event": "error", "message": str(e)})
        finally:
            events.put(None)

    threading.Thread(target=run, daemon=True).start()

    def lines():
        while True:
            item = events.get()
            if item is None:
                return
            yield json.dumps(item, ensure_ascii=True) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
