"""QorganAI API + раздача веб-приложения.

Запуск (из папки backend):  python -m app.main
"""
from __future__ import annotations

import json
import re
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, llm
from .lang import detect_lang
from .laws_catalog import AREAS
from .prompts import PLANNER_SYSTEM, answer_system, build_messages, draft_system, sources_block
from .rag import INDEX


@asynccontextmanager
async def lifespan(_: FastAPI):
    INDEX.load()
    yield


app = FastAPI(title="QorganAI", version="0.1.0", lifespan=lifespan)


class Message(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=8000)


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=40)
    ui_lang: str | None = None
    areas: list[str] | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    lang: str | None = None
    areas: list[str] | None = None
    k: int = Field(default=6, ge=1, le=20)


def _valid_areas(areas: list[str] | None) -> list[str] | None:
    if not areas:
        return None
    clean = [a for a in areas if a in AREAS]
    return clean or None


async def plan(history: list[dict], fallback_lang: str) -> dict:
    """LLM переформулирует вопрос в юридические поисковые запросы (рус + каз)."""
    convo = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in history[-6:])
    try:
        raw = await llm.complete(PLANNER_SYSTEM, [{"role": "user", "content": convo}], json_mode=True, max_tokens=400)
        raw = re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip()
        data = json.loads(raw)
        queries = list(dict.fromkeys(q.strip() for q in data.get("queries", []) if isinstance(q, str) and q.strip()))[:5]
        lang = data.get("lang") if data.get("lang") in ("kk", "ru", "other") else fallback_lang
        return {"lang": lang, "queries": queries, "areas": _valid_areas(data.get("areas")),
                "urgent": bool(data.get("urgent"))}
    except (llm.LLMError, json.JSONDecodeError, AttributeError, TypeError) as exc:
        print(f"[plan] не удалось: {exc}")
        return {"lang": fallback_lang, "queries": [], "areas": None, "urgent": False}


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/chat")
async def chat(req: ChatRequest):
    history = [m.model_dump() for m in req.messages]
    if history[-1]["role"] != "user":
        raise HTTPException(400, "последнее сообщение должно быть от пользователя")
    question = history[-1]["content"]

    async def gen():
        t0 = time.time()
        heuristic = detect_lang(question, req.ui_lang)
        p = await plan(history, heuristic)
        # эвристика надёжнее, если в тексте есть казахские буквы
        lang = "kk" if heuristic == "kk" else p["lang"]
        areas = _valid_areas(req.areas)  # выбор пользователя важнее догадки модели
        queries = [question, *p["queries"]]
        # облачной модели даём больше статей (большой контекст), локальной — меньше
        k = 7 if llm.providers()[0] == "gemini" else 5
        sources = await INDEX.search(queries, lang, areas=areas, k=k)
        yield sse("meta", {
            "lang": lang, "urgent": p["urgent"], "areas": areas or p["areas"],
            "queries": p["queries"], "sources": [s.to_dict() for s in sources],
        })
        used = {}
        try:
            async for piece in llm.stream_chat(
                answer_system(lang), build_messages(history, sources),
                on_provider=lambda name: used.setdefault("provider", name),
            ):
                yield sse("delta", {"text": piece})
        except llm.LLMError as exc:
            yield sse("error", {"message": str(exc)})
        yield sse("done", {"provider": used.get("provider"), "seconds": round(time.time() - t0, 1)})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/search")
async def search(req: SearchRequest):
    lang = req.lang or detect_lang(req.query)
    sources = await INDEX.search([req.query], lang, areas=_valid_areas(req.areas), k=req.k)
    return {"lang": lang, "sources": [s.to_dict() for s in sources]}


@app.get("/api/health")
async def health():
    return {"index_ready": INDEX.ready, "chunks": len(INDEX.chunks), **(await llm.status())}


@app.get("/api/areas")
async def areas():
    return AREAS


@app.get("/api/article")
async def article(ngr: str, number: str, lang: str = "ru"):
    """Полный текст статьи по номеру — для ссылок из тренажёра и конструктора документов."""
    src = INDEX.get_article(ngr, number, lang if lang in ("ru", "kk") else "ru")
    if not src:
        raise HTTPException(404, "статья не найдена")
    return src.to_dict()


class DraftRequest(BaseModel):
    doc_title: str = Field(min_length=3, max_length=300)
    lang: str = Field(default="ru", pattern="^(ru|kk)$")
    facts: str = Field(min_length=10, max_length=6000)
    areas: list[str] | None = None


@app.post("/api/draft")
async def draft(req: DraftRequest):
    """ИИ превращает рассказ пользователя в официальный текст раздела «обстоятельства».

    Личные данные (ФИО, ИИН, адрес) сюда не передаются — только описание ситуации.
    """
    sources = await INDEX.search([req.facts, req.doc_title], req.lang, areas=_valid_areas(req.areas), k=4)
    try:
        text = await llm.complete(
            draft_system(req.lang),
            [{"role": "user", "content": f"{sources_block(sources)}\n\n---\nDOCUMENT: {req.doc_title}\n"
                                         f"USER'S OWN DESCRIPTION:\n{req.facts}"}],
            max_tokens=900, fast=False,
        )
    except llm.LLMError as exc:
        raise HTTPException(503, f"ИИ недоступен: {exc}") from exc
    return {"text": text.strip(), "sources": [s.to_dict() for s in sources]}


# --------- веб-приложение (PWA) ---------
NO_CACHE = {"Cache-Control": "no-cache"}  # браузер всегда проверяет свежую версию страницы
app.mount("/static", StaticFiles(directory=config.FRONTEND_DIR), name="static")


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(config.FRONTEND_DIR / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
async def service_worker():
    return FileResponse(config.FRONTEND_DIR / "sw.js", media_type="text/javascript", headers=NO_CACHE)


@app.get("/")
async def index():
    return FileResponse(config.FRONTEND_DIR / "index.html", headers=NO_CACHE)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, reload=False)
