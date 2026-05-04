from __future__ import annotations
import json
import os

from google import genai
from google.genai import types

_client: genai.Client | None = None


def get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    return _client


MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")


async def generate(prompt: str, temperature: float = 0.1) -> str:
    client = get_client()
    response = await client.aio.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(temperature=temperature),
    )
    return response.text


async def generate_json(prompt: str, temperature: float = 0.1) -> dict:
    client = get_client()
    response = await client.aio.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=temperature,
            response_mime_type="application/json",
        ),
    )
    text = response.text.strip()
    # Strip markdown fences if present
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    return json.loads(text)
