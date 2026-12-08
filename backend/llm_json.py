"""Collect streamed structured output; partial JSON is never acted upon."""
import asyncio
import json
from emergentintegrations.llm.chat import TextDelta, StreamDone


async def read_json(chat, message, timeout=65):
    async def collect():
        chunks = []
        async for event in chat.stream_message(message):
            if isinstance(event, TextDelta):
                chunks.append(event.content)
            elif isinstance(event, StreamDone):
                break
        raw = "".join(chunks)
        value = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
        if not isinstance(value, dict):
            raise ValueError("Expected JSON object")
        return value
    return await asyncio.wait_for(collect(), timeout)