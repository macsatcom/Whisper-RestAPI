import asyncio
import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)


async def _read_event(reader: asyncio.StreamReader) -> Optional[dict]:
    try:
        line = await reader.readline()
        if not line:
            return None
        event_dict = json.loads(line)
        data_length = event_dict.get("data_length", 0)
        if data_length > 0:
            data_bytes = await reader.readexactly(data_length)
            data_dict = event_dict.get("data", {})
            data_dict.update(json.loads(data_bytes))
            event_dict["data"] = data_dict
        payload_length = event_dict.get("payload_length", 0)
        payload = None
        if payload_length > 0:
            payload = await reader.readexactly(payload_length)
        return {"type": event_dict["type"], "data": event_dict.get("data", {}), "payload": payload}
    except (asyncio.IncompleteReadError, json.JSONDecodeError, ValueError) as e:
        logger.error("Failed to read Wyoming event: %s", e)
        return None


async def _write_event_async(
    writer: asyncio.StreamWriter,
    event_type: str,
    data: Optional[dict] = None,
    payload: Optional[bytes] = None,
):
    header: dict = {"type": event_type}
    data_bytes: Optional[bytes] = None
    if data:
        data_bytes = json.dumps(data, ensure_ascii=False).encode("utf-8")
        header["data_length"] = len(data_bytes)
    if payload:
        header["payload_length"] = len(payload)
    writer.write(json.dumps(header, ensure_ascii=False).encode("utf-8") + b"\n")
    if data_bytes:
        writer.write(data_bytes)
    if payload:
        writer.write(payload)
    await writer.drain()


async def transcribe_stream(
    host: str,
    port: int,
    pcm_stream: asyncio.StreamReader,
    rate: int = 16000,
    width: int = 2,
    channels: int = 1,
    language: Optional[str] = None,
    chunk_size: int = 2048,
    timeout: float = 300.0,
) -> dict:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port), timeout=timeout
    )

    try:
        transcribe_data: dict = {}
        if language:
            transcribe_data["language"] = language

        await _write_event_async(writer, "transcribe", data=transcribe_data)

        await _write_event_async(
            writer,
            "audio-start",
            data={"rate": rate, "width": width, "channels": channels},
        )

        while True:
            chunk = await asyncio.wait_for(pcm_stream.read(chunk_size), timeout=timeout)
            if not chunk:
                break
            await _write_event_async(
                writer,
                "audio-chunk",
                data={"rate": rate, "width": width, "channels": channels},
                payload=chunk,
            )

        await _write_event_async(writer, "audio-stop")

        result = await asyncio.wait_for(_read_event(reader), timeout=timeout)
        if result is None:
            raise RuntimeError("Wyoming server closed connection without response")

        response_data: dict = {"text": "", "language": None}
        if "text" in result.get("data", {}):
            response_data["text"] = result["data"]["text"]
        if "language" in result.get("data", {}):
            response_data["language"] = result["data"]["language"]

        return response_data
    finally:
        try:
            writer.close()
        except Exception:
            pass
