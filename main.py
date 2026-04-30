import asyncio
import json
import logging
import os
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path
import tempfile
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from wyoming_client import transcribe_stream

WYOMING_HOST = os.environ.get("WYOMING_HOST", "192.168.1.150")
WYOMING_PORT = int(os.environ.get("WYOMING_PORT", "10300"))
MAX_FILE_SIZE = int(os.environ.get("MAX_FILE_SIZE", "209715200"))  # 200 MB

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: str
    wyoming_host: str
    wyoming_port: int


class ModelInfo(BaseModel):
    name: str
    installed: bool


class ModelsResponse(BaseModel):
    wyoming_host: str
    wyoming_port: int
    models: list[ModelInfo]


class TranscribeResponse(BaseModel):
    text: str
    language: Optional[str] = None
    duration_seconds: float
    processing_time_seconds: float
    speed: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting whisper-api — Wyoming target: %s:%s", WYOMING_HOST, WYOMING_PORT)
    yield


app = FastAPI(
    title="Whisper API",
    version="1.0.0",
    lifespan=lifespan,
    description="REST API bridge for faster-whisper via the Wyoming protocol. Upload audio files and receive transcriptions.",
    openapi_tags=[
        {"name": "UI", "description": "Web interface"},
        {"name": "System", "description": "Health check and diagnostics"},
        {"name": "Transcribe", "description": "Audio transcription"},
    ],
)

static_dir = Path(__file__).parent / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/", response_class=HTMLResponse, summary="Web UI", tags=["UI"])
async def index():
    """Serves the drag-and-drop web interface for uploading audio files."""
    index_file = static_dir / "index.html"
    if not index_file.exists():
        return HTMLResponse("<h1>Whisper API</h1><p>Web UI not available.</p>")
    return HTMLResponse(index_file.read_text())


@app.get("/health", response_model=HealthResponse, summary="Health check", tags=["System"])
async def health():
    """Returns server status and Wyoming server configuration."""
    return HealthResponse(status="ok", wyoming_host=WYOMING_HOST, wyoming_port=WYOMING_PORT)


@app.get("/debug/models", response_model=ModelsResponse, summary="List Wyoming models", tags=["System"])
async def debug_models():
    """Queries the Wyoming server for available ASR models and their installation status."""
    try:
        models = await query_wyoming_models()
        return ModelsResponse(wyoming_host=WYOMING_HOST, wyoming_port=WYOMING_PORT, models=models)
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


def get_audio_duration(path: str) -> float:
    result = subprocess.run(
        [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            path,
        ],
        capture_output=True, text=True, timeout=30,
    )
    data = json.loads(result.stdout)
    return float(data["format"]["duration"])


@app.post("/transcribe", response_model=TranscribeResponse, summary="Transcribe audio", tags=["Transcribe"])
async def transcribe_endpoint(
    file: UploadFile = File(...),
    language: str = Form(""),
):
    """Upload an audio file and receive a transcription.

    Supported formats: MP3, WAV, FLAC, OGG, M4A, and most formats ffmpeg can read.
    The file is converted to raw PCM (16 kHz, 16-bit, mono) and streamed to the Wyoming server.
    """
    logger.info("transcribe request: language=%r, filename=%s", language, file.filename)

    t0 = time.time()

    dst = tempfile.NamedTemporaryFile(delete=False)
    try:
        bytes_written = 0
        while True:
            chunk = await file.read(65536)
            if not chunk:
                break
            bytes_written += len(chunk)
            if bytes_written > MAX_FILE_SIZE:
                dst.close()
                os.unlink(dst.name)
                raise HTTPException(status_code=413, detail=f"File too large. Max {MAX_FILE_SIZE // 1048576} MB.")
            dst.write(chunk)
        dst.flush()
        dst.close()

        try:
            duration_seconds = await asyncio.get_event_loop().run_in_executor(
                None, get_audio_duration, dst.name
            )
        except Exception:
            duration_seconds = 0.0

        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "quiet", "-y",
            "-i", dst.name,
            "-f", "s16le",
            "-ar", "16000",
            "-ac", "1",
            "pipe:1",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="ffmpeg not found")

    requested_lang = language or None

    try:
        result = await transcribe_stream(
            host=WYOMING_HOST,
            port=WYOMING_PORT,
            pcm_stream=proc.stdout,
            language=requested_lang,
            timeout=600.0,
        )

        retcode = await proc.wait()
        if retcode != 0:
            stderr = (await proc.stderr.read()).decode(errors="replace")[:200]
            logger.warning("ffmpeg exit code %d: %s", retcode, stderr)

    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(status_code=504, detail="Wyoming server timed out")
    except ConnectionRefusedError:
        proc.kill()
        raise HTTPException(status_code=502, detail="Cannot connect to Wyoming server")
    except Exception as e:
        proc.kill()
        logger.exception("Transcription failed")
        raise HTTPException(status_code=502, detail=f"Transcription failed: {e}")
    finally:
        os.unlink(dst.name)

    total_time = time.time() - t0
    speed_ratio = round(duration_seconds / total_time, 1) if total_time > 0 else 0

    return TranscribeResponse(
        text=result.get("text", ""),
        language=result.get("language") or requested_lang,
        duration_seconds=round(duration_seconds, 2),
        processing_time_seconds=round(total_time, 2),
        speed=f"{speed_ratio}x",
    )


async def query_wyoming_models() -> list:
    from wyoming_client import _read_event, _write_event_async

    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(WYOMING_HOST, WYOMING_PORT), timeout=10
    )
    try:
        await _write_event_async(writer, "describe")
        ev = await asyncio.wait_for(_read_event(reader), timeout=10)
        if ev is None:
            raise RuntimeError("no response")
        programs = ev.get("data", {}).get("asr", []) if "data" in ev else ev.get("asr", [])
        models = []
        for prog in programs:
            for m in prog.get("models", []):
                models.append({"name": m.get("name"), "installed": m.get("installed")})
        return models
    finally:
        try:
            writer.close()
        except Exception:
            pass
