"""Talks to the AI model. If one model is busy or fails, the next one is tried."""
import asyncio
import logging
import time
from dataclasses import dataclass

import httpx2

from app.config import settings

log = logging.getLogger(__name__)
_busy_until: dict[str, float] = {}
LONGEST_WAIT = 15  # seconds


class ModelsBusy(Exception):
    """No model could answer."""


@dataclass
class Answer:
    message: dict
    model: str
    tokens_in: int
    tokens_out: int


def _http() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(timeout=30)


def _wait_seconds(response: httpx2.Response) -> float:
    try:
        return float(response.headers.get("retry-after", 30))
    except ValueError:
        return 30


async def ask(messages: list[dict], tools: list[dict]) -> Answer:
    """Try every model. If all are busy but one is free soon, wait and try once more."""
    answer = await _ask_each(messages, tools)
    if answer is None:
        wait = min(_busy_until.values(), default=0) - time.monotonic()
        if 0 < wait <= LONGEST_WAIT:
            await asyncio.sleep(wait + 0.5)
            answer = await _ask_each(messages, tools)
    if answer is None:
        raise ModelsBusy
    return answer


async def _ask_each(messages: list[dict], tools: list[dict]) -> Answer | None:
    async with _http() as http:
        for model in settings.llm_models.split(","):
            if _busy_until.get(model, 0) > time.monotonic():
                continue
            body = {
                "model": model,
                "messages": messages,
                "tools": tools,
                "temperature": 0.2,
                "max_completion_tokens": 1000,
            }
            if "gpt-oss" in model:
                body["reasoning_effort"] = "low"
            try:
                response = await http.post(
                    f"{settings.llm_base_url}/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                )
            except httpx2.HTTPError as error:
                log.warning("%s: %s", model, type(error).__name__)
                continue
            if response.status_code == 429:
                _busy_until[model] = time.monotonic() + _wait_seconds(response)
            if response.status_code != 200:
                log.warning("%s: HTTP %s", model, response.status_code)
                continue
            data = response.json()
            usage = data.get("usage") or {}
            return Answer(
                message=data["choices"][0]["message"],
                model=model,
                tokens_in=usage.get("prompt_tokens", 0),
                tokens_out=usage.get("completion_tokens", 0),
            )
    return None