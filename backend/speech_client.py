"""Speech transcription using the official OpenAI SDK."""
from openai import AsyncOpenAI


class OpenAISpeechToText:
    def __init__(self, api_key):
        self.api_key = api_key

    async def transcribe(self, **kwargs):
        if not self.api_key:
            raise RuntimeError("Add OPENAI_API_KEY to the backend variables in Railway to enable transcription")
        async with AsyncOpenAI(api_key=self.api_key, timeout=90.0, max_retries=1) as client:
            result = await client.audio.transcriptions.create(**kwargs)
        return result.model_dump() if hasattr(result, "model_dump") else result
