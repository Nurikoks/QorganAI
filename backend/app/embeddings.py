"""Эмбеддинги через локальную модель bge-m3 в Ollama (мультиязычная, понимает каз/рус)."""
from __future__ import annotations

import httpx
import numpy as np

from . import config


def embed(texts: list[str], client: httpx.Client | None = None) -> np.ndarray:
    """Возвращает L2-нормализованную матрицу float32 [len(texts), dim]."""
    own = client is None
    client = client or httpx.Client(timeout=300)
    try:
        resp = client.post(
            f"{config.OLLAMA_URL}/api/embed",
            json={"model": config.EMBED_MODEL, "input": texts, "truncate": True},
        )
        resp.raise_for_status()
        vecs = np.asarray(resp.json()["embeddings"], dtype=np.float32)
    finally:
        if own:
            client.close()
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms


async def aembed(texts: list[str]) -> np.ndarray:
    """Эмбеддинги запросов во время работы: на CPU (num_gpu=0), чтобы не выталкивать LLM из видеопамяти."""
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(
            f"{config.OLLAMA_URL}/api/embed",
            json={"model": config.EMBED_MODEL, "input": texts, "truncate": True,
                  "keep_alive": "60m", "options": {"num_gpu": 0}},
        )
        resp.raise_for_status()
        vecs = np.asarray(resp.json()["embeddings"], dtype=np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vecs / norms
