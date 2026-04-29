# Whisper RestAPI

A REST API bridge for [faster-whisper](https://github.com/guillaumekln/faster-whisper/) running the [Wyoming protocol](https://github.com/rhasspy/wyoming). Upload any audio file and get a transcript back — with a simple web UI included.

## Features

- HTTP REST API — `POST /transcribe` with any audio format
- Web UI — drag-and-drop upload, language selection, instant results
- Multi-language — per-request language selection (Danish, English, German, French, etc.)
- Large file support — streams audio through ffmpeg pipe, no memory limit for PCM
- Dockerized — single container with ffmpeg included
- Low memory — audio piped directly to Wyoming server without full PCM buffering

## Quick Start

```bash
docker run -d --name whisper-api -p 8000:8000 \
  -e WYOMING_HOST=192.168.1.150 \
  -e WYOMING_PORT=10300 \
  ghcr.io/macsatcom/whisper-restapi:latest
```

Open [http://localhost:8000](http://localhost:8000) for the web UI.

## Docker Compose

```yaml
services:
  whisper-api:
    image: ghcr.io/macsatcom/whisper-restapi:latest
    ports:
      - "8000:8000"
    environment:
      - WYOMING_HOST=faster-whisper
      - WYOMING_PORT=10300

  faster-whisper:
    image: dustynv/wyoming-whisper:latest-r36.2.0
    runtime: nvidia
    network_mode: host
    environment:
      - WHISPER_MODEL=small-int8
      - WHISPER_LANGUAGE=da
    volumes:
      - whisper-models:/data/models/faster-whisper

volumes:
  whisper-models:
```

## API Reference

### `POST /transcribe`

Upload an audio file and receive transcription.

**Request:** `multipart/form-data`

| Field | Type | Description |
|-------|------|-------------|
| `file` | `File` | Audio file (MP3, WAV, FLAC, OGG, M4A, etc.) |
| `language` | `string` | Language code (e.g. `da`, `en`, `de`). Optional — auto-detect if omitted. |

**Response:**

```json
{
  "text": "Det her er en service-meddelelse...",
  "language": "da",
  "duration_seconds": 62.26,
  "processing_time_seconds": 5.08,
  "speed": "12.3x"
}
```

**Status codes:**
- `200` — Success
- `400` — Invalid or corrupted audio
- `413` — File too large (max 200 MB)
- `502` — Wyoming server unreachable or error
- `504` — Wyoming server timeout

### `GET /health`

```json
{"status":"ok","wyoming_host":"192.168.1.150","wyoming_port":10300}
```

### `GET /debug/models`

Returns models installed on the Wyoming server.

## Web UI

The web UI at `/` provides:
- Drag-and-drop file upload
- Language dropdown (auto-detect, Danish, English, etc.)
- Transcript display with duration, processing time, and speed

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `WYOMING_HOST` | `192.168.1.150` | Wyoming server host |
| `WYOMING_PORT` | `10300` | Wyoming server port |
| `MAX_FILE_SIZE` | `209715200` | Max upload size in bytes (200 MB) |

## Model Selection

On the Wyoming whisper server side, set these environment variables:

| Variable | Example | Description |
|----------|---------|-------------|
| `WHISPER_MODEL` | `small-int8` | Model size: `tiny-int8`, `base-int8`, `small-int8`, `medium-int8`, `large-v3` |
| `WHISPER_LANGUAGE` | `da` | Default language for auto-detect fallback |

## Architecture

```
Client (HTTP)  →  Whisper RestAPI (FastAPI)  →  Wyoming TCP  →  faster-whisper
                        ↕                              (dustynv/wyoming-whisper)
                   ffmpeg pipe
              (any format → 16kHz PCM)
```

1. Client uploads audio file via HTTP
2. ffmpeg converts to raw PCM (16kHz, 16-bit, mono) via streaming pipe
3. PCM chunks are streamed to the Wyoming TCP server
4. Wyoming server returns transcript text
5. Response is returned as JSON

## Development

```bash
docker build -t whisper-restapi .
docker run --rm -p 8000:8000 \
  -e WYOMING_HOST=192.168.1.150 \
  -e WYOMING_PORT=10300 \
  whisper-restapi
```

## License

MIT
