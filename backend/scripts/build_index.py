"""Строит поисковый индекс: статьи кодексов -> чанки -> эмбеддинги bge-m3.

Запуск (из папки backend):
    python -m scripts.build_index            # разбор + эмбеддинги
    python -m scripts.build_index --parse    # только разбор, без эмбеддингов (проверка)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config  # noqa: E402
from app.embeddings import embed  # noqa: E402
from app.law_parser import parse_articles, split_long  # noqa: E402
from app.laws_catalog import BY_NGR  # noqa: E402

BATCH = 32


def build_chunks() -> list[dict]:
    chunks: list[dict] = []
    for path in sorted(config.LAWS_DIR.glob("*.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        law = BY_NGR.get(rec["ngr"])
        if not law:
            continue
        lang = rec["lang"]
        short = law["short_ru"] if lang == "ru" else law["short_kk"]
        articles = parse_articles(rec["html"], lang)
        print(f"{path.name:28s} {len(articles):5d} статей  {short}")
        for art in articles:
            label = f"Статья {art.number}" if lang == "ru" else f"{art.number}-бап"
            header = f"{short}, {label}. {art.title}".strip()
            pieces = split_long(art.text)
            for i, piece in enumerate(pieces):
                chunks.append({
                    "id": len(chunks),
                    "ngr": rec["ngr"],
                    "area": law["area"],
                    "lang": lang,
                    "code": short,
                    "code_title": rec["title"],
                    "article": art.number,
                    "title": art.title,
                    "chapter": art.chapter,
                    "part": i,
                    "parts": len(pieces),
                    "url": rec["url"] + (f"#{art.anchor}" if art.anchor else ""),
                    "header": header,
                    "text": piece,
                })
    return chunks


def main() -> None:
    config.INDEX_DIR.mkdir(parents=True, exist_ok=True)
    chunks = build_chunks()
    print(f"Всего чанков: {len(chunks)}")
    with (config.INDEX_DIR / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    if "--parse" in sys.argv:
        return

    vecs: list[np.ndarray] = []
    started = time.time()
    with httpx.Client(timeout=600) as client:
        for start in range(0, len(chunks), BATCH):
            batch = chunks[start:start + BATCH]
            vecs.append(embed([f"{c['header']}\n{c['text']}" for c in batch], client))
            done = start + len(batch)
            if done % (BATCH * 20) == 0 or done == len(chunks):
                rate = done / max(time.time() - started, 1e-6)
                print(f"  эмбеддинги {done}/{len(chunks)}  ({rate:.0f}/с)")
    matrix = np.vstack(vecs).astype(np.float16)
    np.save(config.INDEX_DIR / "embeddings.npy", matrix)
    (config.INDEX_DIR / "meta.json").write_text(
        json.dumps({"embed_model": config.EMBED_MODEL, "count": len(chunks), "dim": int(matrix.shape[1])}),
        encoding="utf-8",
    )
    print(f"Готово: {matrix.shape} за {time.time() - started:.0f} с")


if __name__ == "__main__":
    main()
