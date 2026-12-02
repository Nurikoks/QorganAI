"""Сравнение локальных моделей на одних и тех же вопросах (полный конвейер: план -> поиск -> ответ).

Запуск (из папки backend):
    python -m scripts.compare_models gemini gemma4:e4b-it-qat qwen3:8b
Результат: data/compare_<время>.md
"""
from __future__ import annotations

import asyncio
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config, llm  # noqa: E402
from app.lang import detect_lang  # noqa: E402
from app.main import plan  # noqa: E402
from app.prompts import answer_system, build_messages  # noqa: E402
from app.rag import INDEX  # noqa: E402

QUESTIONS = [
    "Бывший муж не платит алименты на двоих детей, что делать?",
    "Какой штраф за превышение скорости на 30 км/ч и можно ли заплатить меньше?",
    "Меня задержала полиция, какие у меня права?",
    "Жұмыс беруші екі ай жалақы бермей жатыр, не істеуім керек?",
    "Куйеуим балага алимент толемей жур, не истеймин?",
    "Интернетте алаяқтар картамдағы ақшамды алып кетті. Қайда жүгінемін?",
]


async def run_one(question: str) -> tuple[str, list[str], float, float]:
    history = [{"role": "user", "content": question}]
    t0 = time.time()
    p = await plan(history, detect_lang(question))
    lang = "kk" if detect_lang(question) == "kk" else p["lang"]
    k = 7 if llm.providers()[0] == "gemini" else 5
    sources = await INDEX.search([question, *p["queries"]], lang, k=k)
    t_first = None
    out = []
    async for piece in llm.stream_chat(answer_system(lang), build_messages(history, sources), max_tokens=1200):
        if t_first is None:
            t_first = time.time() - t0
        out.append(piece)
    return "".join(out), [s.label() for s in sources], t_first or 0.0, time.time() - t0


async def main(models: list[str]) -> None:
    INDEX.load()
    results: dict[tuple[str, str], tuple] = {}
    for model in models:  # модель во внешнем цикле — чтобы Ollama не перезагружала модели на каждом вопросе
        # "gemini" = облачная цепочка Gemini, иначе имя локальной модели Ollama
        config.LLM_PROVIDER = "gemini" if model == "gemini" else "ollama"
        if model != "gemini":
            config.OLLAMA_MODEL = model
        await llm.complete("Reply with OK.", [{"role": "user", "content": "ping"}], max_tokens=5)  # прогрев
        for q in QUESTIONS:
            try:
                results[(q, model)] = await run_one(q)
            except llm.LLMError as exc:
                results[(q, model)] = (f"ОШИБКА: {exc}", [], 0.0, 0.0)
            _, _, first, total = results[(q, model)]
            print(f"{model:22s} first={first:5.1f}s total={total:5.1f}s  {q[:50]}")

    lines = [f"# Сравнение моделей — {datetime.now():%Y-%m-%d %H:%M}\n"]
    for q in QUESTIONS:
        lines.append(f"\n## {q}\n")
        for model in models:
            answer, labels, first, total = results[(q, model)]
            lines.append(f"\n### {model} — первый токен {first:.1f} с, всего {total:.1f} с\n")
            lines.append(f"_Источники: {' | '.join(labels)}_\n\n{answer}\n")
    out = config.DATA_DIR / f"compare_{datetime.now():%Y%m%d_%H%M}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nСохранено: {out}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:] or [config.OLLAMA_MODEL]))
