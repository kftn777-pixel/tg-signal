"""Standalone text and vision client using the official OpenAI SDK."""
import os
from dataclasses import dataclass, field
from openai import AsyncOpenAI


@dataclass
class ImageContent:
    image_base64: str


@dataclass
class UserMessage:
    text: str
    file_contents: list = field(default_factory=list)


class LlmChat:
    def __init__(self, api_key, session_id, system_message):
        self.api_key = api_key
        self.system_message = system_message
        self.model = "gpt-4.1-mini"

    def with_model(self, provider, model):
        if provider != "openai":
            raise ValueError("Only the configured OpenAI provider is supported")
        self.model = os.environ.get("OPENAI_MODEL") or model
        return self

    async def send_message(self, message):
        if not self.api_key:
            raise RuntimeError("Add OPENAI_API_KEY to the backend variables in Railway to enable AI")
        content = [{"type": "text", "text": message.text}]
        for image in message.file_contents:
            data = image.image_base64
            mime = "image/jpeg" if data.startswith("/9j/") else "image/gif" if data.startswith("R0lGOD") else "image/webp" if data.startswith("UklGR") else "image/png"
            url = data if data.startswith("data:image/") else f"data:{mime};base64,{data}"
            content.append({"type": "image_url", "image_url": {"url": url}})
        async with AsyncOpenAI(api_key=self.api_key, timeout=45.0, max_retries=1) as client:
            result = await client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": self.system_message}, {"role": "user", "content": content}],
                max_completion_tokens=4096,
            )
        return result.choices[0].message.content or ""
