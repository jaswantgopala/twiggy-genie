"""Talks to the AI model. If one model is busy or fails, the next one is tried."""
import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass

import httpx2

from app.config import settings

log = logging.getLogger(__name__)
_busy_until: dict[str, float] = {}
LONGEST_WAIT = 15  # seconds


class ModelsBusy(Exception):
    """No model could answer."""


class BadAnswer(Exception):
    """This model failed, so the next one is tried."""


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


async def ask(messages: list[dict], tools: list[dict]) -> AsyncIterator[str | Answer]:
    """Yields the text so far each time it grows, then the finished Answer.

    Tries every model. If all are busy but one is free soon, waits and tries once more.
    If a model stops halfway, the text starts again with the next one.
    """
    for last_try in (False, True):
        for model in settings.llm_models.split(","):
            if _busy_until.get(model, 0) > time.monotonic():
                continue
            try:
                async with aclosing(_ask_one(model, messages, tools)) as parts:
                    async for part in parts:
                        yield part
                return
            except (httpx2.HTTPError, BadAnswer) as error:
                log.warning("%s: %s %s", model, type(error).__name__, error)
        wait = min(_busy_until.values(), default=0) - time.monotonic()
        if last_try or not 0 < wait <= LONGEST_WAIT:
            raise ModelsBusy
        await asyncio.sleep(wait + 0.5)


async def _ask_one(
    model: str, messages: list[dict], tools: list[dict]
) -> AsyncIterator[str | Answer]:
    body = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "temperature": 0.2,
        "max_completion_tokens": 1000,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if "gpt-oss" in model:
        body["reasoning_effort"] = "low"
    text, calls, usage, finished = "", {}, {}, False
    async with _http() as http, http.stream(
        "POST",
        f"{settings.llm_base_url}/chat/completions",
        json=body,
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
    ) as response:
        if response.status_code == 429:
            _busy_until[model] = time.monotonic() + _wait_seconds(response)
        if response.status_code != 200:
            raise BadAnswer(f"HTTP {response.status_code}")
        async for line in response.aiter_lines():
            data = line.removeprefix("data:").strip()
            if not line.startswith("data:") or data == "[DONE]":
                continue
            try:
                chunk = json.loads(data)
            except ValueError:
                raise BadAnswer("unreadable answer") from None
            if chunk.get("error"):
                raise BadAnswer("error in the answer")
            # The token counts can be in either place.
            usage = chunk.get("usage") or (chunk.get("x_groq") or {}).get("usage") or usage
            for choice in chunk.get("choices") or []:
                finished = finished or bool(choice.get("finish_reason"))
                delta = choice.get("delta") or {}
                for piece in delta.get("tool_calls") or []:
                    _add_piece(calls, piece)
                if delta.get("content"):
                    text += delta["content"]
                    yield text
    if not finished:
        raise BadAnswer("the answer was cut off")
    message = {"content": text or None}
    if calls:
        message["tool_calls"] = list(calls.values())
    yield Answer(message, model, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))


def _add_piece(calls: dict[int, dict], piece: dict) -> None:
    """A tool call can arrive whole or in pieces. The pieces of one call share an index."""
    index = piece.get("index", len(calls))
    call = calls.setdefault(
        index, {"id": f"call_{index}", "function": {"name": "", "arguments": ""}}
    )
    function = piece.get("function") or {}
    call["id"] = piece.get("id") or call["id"]
    call["function"]["name"] = function.get("name") or call["function"]["name"]
    call["function"]["arguments"] += function.get("arguments") or ""
