# Whisper API — Reference

A REST API bridge for faster-whisper via the Wyoming protocol. Upload audio files and receive transcriptions.

**Base URL:** `http://localhost:8000`

---

## Endpoints

### `GET /`

Serves the web UI.

**Response:** `text/html`

| Status | Description |
|--------|-------------|
| 200 | Returns `static/index.html` if it exists |
| 200 | Returns fallback HTML if the file is missing |

**Example:**

```http
GET / HTTP/1.1
Host: localhost:8000
```

---

### `GET /health`

Liveness and readiness probe. Returns the server status and Wyoming server configuration.

**Response:** `application/json`

| Field | Type | Description |
|-------|------|-------------|
| `status` | `string` | Always `"ok"` |
| `wyoming_host` | `string` | Wyoming server hostname or IP |
| `wyoming_port` | `integer` | Wyoming server port |

**Status codes:**

| Status | Description |
|--------|-------------|
| 200 | Server is healthy |

**Example:**

```http
GET /health HTTP/1.1
Host: localhost:8000
```

```json
{
  "status": "ok",
  "wyoming_host": "192.168.1.150",
  "wyoming_port": 10300
}
```

---

### `GET /debug/models`

Queries the Wyoming server for available ASR models and their installation status.

**Response:** `application/json`

| Field | Type | Description |
|-------|------|-------------|
| `wyoming_host` | `string` | Wyoming server hostname or IP |
| `wyoming_port` | `integer` | Wyoming server port |
| `models` | `array` | List of available models |

Each model entry:

| Field | Type | Description |
|-------|------|-------------|
| `name` | `string` | Model identifier (e.g. `"base-int8"`) |
| `installed` | `boolean` | Whether the model is currently installed |

**Status codes:**

| Status | Description |
|--------|-------------|
| 200 | Models retrieved successfully |
| 502 | Wyoming server unreachable or returned an error |

**Example:**

```http
GET /debug/models HTTP/1.1
Host: localhost:8000
```

```json
{
  "wyoming_host": "192.168.1.150",
  "wyoming_port": 10300,
  "models": [
    {
      "name": "tiny-int8",
      "installed": true
    },
    {
      "name": "base-int8",
      "installed": true
    },
    {
      "name": "small-int8",
      "installed": false
    }
  ]
}
```

---

### `POST /transcribe`

Upload an audio file and receive a transcription. The file is converted to raw PCM (16 kHz, 16-bit, mono) via ffmpeg and streamed to the Wyoming server.

**Request:** `multipart/form-data`

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `file` | `File` | Yes | — | Audio file. Supported formats: MP3, WAV, FLAC, OGG, M4A, and most formats ffmpeg can read. Max size: 200 MB. |
| `language` | `string` | No | `""` | Language code (e.g. `"da"`, `"en"`, `"de"`). Empty string or omitted means auto-detect. |

**Response:** `application/json`

| Field | Type | Description |
|-------|------|-------------|
| `text` | `string` | Transcribed text |
| `language` | `string` or `null` | Detected or requested language code |
| `duration_seconds` | `float` | Duration of the input audio in seconds |
| `processing_time_seconds` | `float` | Wall-clock processing time in seconds |
| `speed` | `string` | Processing speed ratio (e.g. `"12.3x"`) |

**Status codes:**

| Status | Description |
|--------|-------------|
| 200 | Transcription successful |
| 413 | File too large (exceeds `MAX_FILE_SIZE`, default 200 MB) |
| 500 | ffmpeg not found on the server |
| 502 | Wyoming server unreachable, connection refused, or transcription error |
| 504 | Wyoming server did not respond within 600 seconds |

**Example:**

```http
POST /transcribe HTTP/1.1
Host: localhost:8000
Content-Type: multipart/form-data; boundary=----WebKitFormBoundary

------WebKitFormBoundary
Content-Disposition: form-data; name="file"; filename="speech.mp3"
Content-Type: audio/mpeg

<binary data>
------WebKitFormBoundary
Content-Disposition: form-data; name="language"

da
------WebKitFormBoundary--
```

```json
{
  "text": "Det her er en service-meddelelse.",
  "language": "da",
  "duration_seconds": 62.26,
  "processing_time_seconds": 5.08,
  "speed": "12.3x"
}
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `WYOMING_HOST` | `192.168.1.150` | Wyoming (faster-whisper) server hostname or IP |
| `WYOMING_PORT` | `10300` | Wyoming server TCP port |
| `MAX_FILE_SIZE` | `209715200` | Maximum upload file size in bytes (default 200 MB) |

---

## OpenAPI / Swagger

- **Swagger UI:** `http://localhost:8000/docs`
- **ReDoc:** `http://localhost:8000/redoc`
- **OpenAPI JSON:** `http://localhost:8000/openapi.json`

---

## Architecture

```
Client (HTTP)  →  Whisper API (FastAPI)  →  Wyoming TCP  →  faster-whisper
                        ↕
                   ffmpeg pipe
              (any format → 16 kHz PCM)
```

1. Client uploads audio via `POST /transcribe`
2. ffmpeg converts audio to raw PCM (16 kHz, 16-bit, mono) via streaming pipe
3. PCM chunks are streamed to the Wyoming TCP server
4. Wyoming server returns transcribed text
5. Response is returned as JSON
