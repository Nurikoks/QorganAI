from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
LAWS_DIR = DATA_DIR / "laws"
INDEX_DIR = DATA_DIR / "index"
FRONTEND_DIR = ROOT / "frontend"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
# цепочка моделей: если первая перегружена (503/429) — сразу пробуем следующую
GEMINI_MODELS = [m.strip() for m in os.getenv(
    "GEMINI_MODELS", "gemini-3.8-flash,gemini-3-flash-preview,gemini-3.7-flash,gemini-3.5-flash-lite"
).split(",") if m.strip()]
# быстрая модель для служебного шага (переформулировка запроса)
GEMINI_FAST_MODEL = os.getenv("GEMINI_FAST_MODEL", "gemini-3.5-flash-lite").strip()

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma4:e4b-it-qat").strip()
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3").strip()

# auto = Gemini, если есть ключ, иначе/при ошибке — локальная модель Ollama
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").strip().lower()

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
