"""LLM-провайдеры: Gemini API (бесплатный ключ) и локальная модель через Ollama.

Режим auto: пробуем Gemini, при любой ошибке до первого токена — переключаемся на Ollama.
"""
from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator

import httpx

from . import config

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class LLMError(RuntimeError):
    pass


def providers() -> list[str]:
    if config.LLM_PROVIDER == "gemini":
        return ["gemini"]
    if config.LLM_PROVIDER == "ollama":
        return ["ollama"]
    return (["gemini"] if config.GEMINI_API_KEY else []) + ["ollama"]


# ---------------- Gemini ----------------
def _gemini_body(system: str, messages: list[dict], json_mode: bool, max_tokens: int) -> dict:
    contents = [
        {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
        for m in messages
    ]
    # запас на «размышления» у моделей с thinking
    gen = {"temperature": 0.2 if json_mode else 0.3, "maxOutputTokens": max_tokens + 2048}
    if json_mode:
        gen["responseMimeType"] = "application/json"
    return {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": gen}


# модели, которые недавно вернули 429/503/таймаут, пропускаем на минуту
_COOLDOWN: dict[str, float] = {}
COOLDOWN_SEC = 60


def _gemini_models(fast: bool = False) -> list[str]:
    models = ([config.GEMINI_FAST_MODEL] if fast else []) + config.GEMINI_MODELS
    models = list(dict.fromkeys(m for m in models if m))
    now = time.monotonic()
    ready = [m for m in models if _COOLDOWN.get(m, 0) <= now]
    return ready or models  # если все «остывают» — всё равно пробуем


def _cool(model: str) -> None:
    _COOLDOWN[model] = time.monotonic() + COOLDOWN_SEC


async def _gemini_stream(system: str, messages: list[dict], max_tokens: int) -> AsyncIterator[str]:
    if not config.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY не задан")
    headers = {"x-goog-api-key": config.GEMINI_API_KEY}
    body = _gemini_body(system, messages, False, max_tokens)
    errors = []
    for model in _gemini_models():
        started = False
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(25, connect=8)) as client:
                async with client.stream(
                    "POST", f"{GEMINI_BASE}/{model}:streamGenerateContent", params={"alt": "sse"},
                    headers=headers, json=body,
                ) as resp:
                    if resp.status_code != 200:
                        text = (await resp.aread()).decode("utf-8", "replace")[:200]
                        raise LLMError(f"HTTP {resp.status_code}: {text}")
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = json.loads(line[5:].strip() or "{}")
                        for cand in data.get("candidates", []):
                            for part in cand.get("content", {}).get("parts", []):
                                if part.get("text") and not part.get("thought"):
                                    started = True
                                    yield part["text"]
            if started:
                return
            errors.append(f"{model}: пустой ответ")
        except (LLMError, httpx.HTTPError, json.JSONDecodeError) as exc:
            if started:
                raise LLMError(f"Gemini {model}: ответ прервался ({type(exc).__name__})") from exc
            print(f"[llm] gemini {model} недоступна: {type(exc).__name__}: {str(exc)[:120]}")
            errors.append(f"{model}: {type(exc).__name__}")
            _cool(model)
    raise LLMError("Gemini: " + "; ".join(errors))


async def _gemini_complete(system: str, messages: list[dict], json_mode: bool, max_tokens: int,
                           fast: bool = True) -> str:
    if not config.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY не задан")
    body = _gemini_body(system, messages, json_mode, max_tokens)
    errors = []
    for model in _gemini_models(fast=fast):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=8)) as client:
                resp = await client.post(
                    f"{GEMINI_BASE}/{model}:generateContent",
                    headers={"x-goog-api-key": config.GEMINI_API_KEY}, json=body,
                )
            if resp.status_code != 200:
                raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            if text.strip():
                return text
            errors.append(f"{model}: пустой ответ")
        except (LLMError, httpx.HTTPError, KeyError, IndexError) as exc:
            print(f"[llm] gemini {model} complete: {type(exc).__name__}: {str(exc)[:120]}")
            errors.append(f"{model}: {type(exc).__name__}")
            _cool(model)
    raise LLMError("Gemini: " + "; ".join(errors))


# ---------------- Ollama ----------------
def _ollama_body(system: str, messages: list[dict], stream: bool, json_mode: bool, max_tokens: int) -> dict:
    body = {
        "model": config.OLLAMA_MODEL,
        "messages": [{"role": "system", "content": system}, *messages],
        "stream": stream,
        "think": False,
        "keep_alive": "30m",
        "options": {"temperature": 0.2 if json_mode else 0.3, "num_ctx": 8192, "num_predict": max_tokens,
                    "repeat_penalty": 1.15, "repeat_last_n": 256},
    }
    if json_mode:
        body["format"] = "json"
    return body


async def _ollama_stream(system: str, messages: list[dict], max_tokens: int) -> AsyncIterator[str]:
    async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=5)) as client:
        async with client.stream(
            "POST", f"{config.OLLAMA_URL}/api/chat", json=_ollama_body(system, messages, True, False, max_tokens)
        ) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", "replace")[:300]
                raise LLMError(f"Ollama HTTP {resp.status_code}: {body}")
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                data = json.loads(line)
                if data.get("error"):
                    raise LLMError(f"Ollama: {data['error']}")
                text = data.get("message", {}).get("content")
                if text:
                    yield text


async def _ollama_complete(system: str, messages: list[dict], json_mode: bool, max_tokens: int) -> str:
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5)) as client:
        resp = await client.post(
            f"{config.OLLAMA_URL}/api/chat", json=_ollama_body(system, messages, False, json_mode, max_tokens)
        )
    if resp.status_code != 200:
        raise LLMError(f"Ollama HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json().get("message", {}).get("content", "")


# ---------------- общий интерфейс ----------------
async def stream_chat(
    system: str, messages: list[dict], max_tokens: int = 2048, on_provider=None
) -> AsyncIterator[str]:
    errors = []
    for name in providers():
        gen = _gemini_stream(system, messages, max_tokens) if name == "gemini" else _ollama_stream(
            system, messages, max_tokens
        )
        started = False
        try:
            async for piece in gen:
                if not started:
                    started = True
                    if on_provider:
                        on_provider(name)
                yield piece
            if started:
                return
            errors.append(f"{name}: пустой ответ")
        except (LLMError, httpx.HTTPError, json.JSONDecodeError) as exc:
            if started:  # ответ уже частично отдан — не переключаемся, сообщаем об обрыве
                raise LLMError(f"{name}: ответ прервался ({exc})") from exc
            print(f"[llm] {name} недоступен: {type(exc).__name__}: {exc}")
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    raise LLMError("; ".join(errors) or "нет доступных LLM")


async def complete(system: str, messages: list[dict], json_mode: bool = False, max_tokens: int = 512,
                   fast: bool = True) -> str:
    errors = []
    for name in providers():
        try:
            if name == "gemini":
                return await _gemini_complete(system, messages, json_mode, max_tokens, fast)
            return await _ollama_complete(system, messages, json_mode, max_tokens)
        except (LLMError, httpx.HTTPError, KeyError, IndexError) as exc:
            print(f"[llm] {name} complete не удался: {type(exc).__name__}: {exc}")
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    raise LLMError("; ".join(errors))


async def status() -> dict:
    info = {"provider_mode": config.LLM_PROVIDER, "gemini": {"configured": bool(config.GEMINI_API_KEY),
                                                              "models": config.GEMINI_MODELS}}
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            tags = (await client.get(f"{config.OLLAMA_URL}/api/tags")).json()
        names = [m["name"] for m in tags.get("models", [])]
        info["ollama"] = {
            "running": True,
            "chat_model": config.OLLAMA_MODEL,
            "chat_model_ready": any(n.split(":")[0] == config.OLLAMA_MODEL.split(":")[0] and
                                    (":" not in config.OLLAMA_MODEL or n == config.OLLAMA_MODEL) for n in names),
            "embed_model_ready": any(n.split(":")[0] == config.EMBED_MODEL.split(":")[0] for n in names),
        }
    except (httpx.HTTPError, ValueError):
        info["ollama"] = {"running": False}
    return info
