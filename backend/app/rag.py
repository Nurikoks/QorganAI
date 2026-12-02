"""Гибридный поиск по статьям кодексов: векторы bge-m3 + BM25, слияние через RRF.

Статьи в рус. и каз. версиях имеют одинаковые номера, поэтому ищем по обоим языкам,
а пользователю отдаём текст статьи на его языке.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from . import config
from .embeddings import aembed

TOKEN = re.compile(r"[0-9A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]+")
STOP = {
    "и", "в", "во", "на", "с", "со", "по", "к", "о", "об", "от", "до", "за", "из", "или", "не", "что", "как",
    "это", "для", "при", "а", "но", "же", "ли", "то", "его", "ее", "их", "он", "она", "они", "я", "мы",
    "және", "мен", "бен", "пен", "да", "де", "та", "те", "немесе", "үшін", "бойынша", "туралы", "осы", "сол",
}


def tokenize(text: str) -> list[str]:
    out = []
    for tok in TOKEN.findall(text.lower()):
        if tok in STOP or len(tok) < 2:
            continue
        out.append(tok[:6] if len(tok) > 6 else tok)  # грубый «стемминг» для рус/каз морфологии
    return out


@dataclass
class Source:
    ngr: str
    area: str
    code: str
    code_title: str
    article: str
    title: str
    url: str
    lang: str
    text: str
    score: float

    def label(self) -> str:
        return f"{self.code}, Статья {self.article}" if self.lang == "ru" else f"{self.code}, {self.article}-бап"

    def to_dict(self) -> dict:
        return {**self.__dict__, "label": self.label()}


class LawIndex:
    def __init__(self) -> None:
        self.chunks: list[dict] = []
        self.emb: np.ndarray | None = None
        self.ready = False

    # ---------- загрузка ----------
    def load(self) -> None:
        path = config.INDEX_DIR / "chunks.jsonl"
        emb_path = config.INDEX_DIR / "embeddings.npy"
        if not path.exists() or not emb_path.exists():
            print("[rag] индекс не найден — запустите scripts.build_index")
            return
        self.chunks = [json.loads(line) for line in path.open(encoding="utf-8")]
        self.emb = np.load(emb_path).astype(np.float32)
        if len(self.chunks) != self.emb.shape[0]:
            print("[rag] размеры chunks и embeddings не совпадают — пересоберите индекс")
            return
        self._build_bm25()
        self.by_article: dict[tuple[str, str, str], list[int]] = defaultdict(list)
        for c in self.chunks:
            self.by_article[(c["ngr"], c["article"], c["lang"])].append(c["id"])
        self.areas = np.array([c["area"] for c in self.chunks])
        self.ready = True
        print(f"[rag] загружено {len(self.chunks)} фрагментов статей")

    def _build_bm25(self) -> None:
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lengths = []
        for c in self.chunks:
            toks = tokenize(f"{c['header']} {c['text']}")
            lengths.append(len(toks))
            for term, tf in Counter(toks).items():
                self.postings[term].append((c["id"], tf))
        self.doc_len = np.asarray(lengths, dtype=np.float32)
        self.avgdl = float(self.doc_len.mean()) if lengths else 1.0
        n = len(self.chunks)
        self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}

    def _bm25(self, query: str, k1: float = 1.4, b: float = 0.75) -> np.ndarray:
        scores = np.zeros(len(self.chunks), dtype=np.float32)
        for term in set(tokenize(query)):
            posting = self.postings.get(term)
            if not posting:
                continue
            idf = self.idf[term]
            ids = np.fromiter((p[0] for p in posting), dtype=np.int64, count=len(posting))
            tf = np.fromiter((p[1] for p in posting), dtype=np.float32, count=len(posting))
            dl = self.doc_len[ids]
            scores[ids] += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / self.avgdl))
        return scores

    # ---------- поиск ----------
    async def search(
        self, queries: list[str], lang: str, areas: list[str] | None = None, k: int = 6
    ) -> list[Source]:
        if not self.ready or not queries:
            return []
        lang = lang if lang in ("ru", "kk") else "ru"
        qvecs = await aembed(queries)
        dense = (self.emb @ qvecs.T).max(axis=1)
        sparse = np.zeros(len(self.chunks), dtype=np.float32)
        for q in queries:
            sparse += self._bm25(q)

        mask = np.ones(len(self.chunks), dtype=bool)
        if areas:
            mask = np.isin(self.areas, list(areas) + ["constitution"])
        dense = np.where(mask, dense, -1.0)
        sparse = np.where(mask, sparse, 0.0)

        # Reciprocal Rank Fusion
        rrf: dict[int, float] = defaultdict(float)
        for weight, arr in ((1.0, dense), (0.8, sparse)):
            top = np.argsort(-arr)[:120]
            for rank, idx in enumerate(top):
                if arr[idx] <= 0:
                    break
                rrf[int(idx)] += weight / (60 + rank)

        # группируем по статье (одна статья = рус + каз версии)
        best: dict[tuple[str, str], float] = {}
        for idx, score in rrf.items():
            c = self.chunks[idx]
            key = (c["ngr"], c["article"])
            best[key] = max(best.get(key, 0.0), score)
        ranked = sorted(best.items(), key=lambda kv: -kv[1])[:k]
        return [self._make_source(ngr, art, lang, score, dense) for (ngr, art), score in ranked]

    def get_article(self, ngr: str, article: str, lang: str) -> Source | None:
        ids = self.by_article.get((ngr, article, lang)) if self.ready else None
        if not ids:
            return None
        parts = [self.chunks[i] for i in ids]
        head = parts[0]
        return Source(
            ngr=ngr, area=head["area"], code=head["code"], code_title=head["code_title"], article=article,
            title=head["title"], url=head["url"], lang=lang, text="\n".join(p["text"] for p in parts), score=1.0,
        )

    def _make_source(self, ngr: str, article: str, lang: str, score: float, dense: np.ndarray) -> Source:
        ids = self.by_article.get((ngr, article, lang)) or self.by_article.get(
            (ngr, article, "ru" if lang == "kk" else "kk")
        )
        parts = [self.chunks[i] for i in ids]
        full = "\n".join(p["text"] for p in parts)
        if len(full) > 2600:  # длинная статья — берём самые релевантные куски
            top = sorted(ids, key=lambda i: -dense[i])[:2]
            full = "\n…\n".join(self.chunks[i]["text"] for i in sorted(top))
        head = parts[0]
        return Source(
            ngr=ngr, area=head["area"], code=head["code"], code_title=head["code_title"], article=article,
            title=head["title"], url=head["url"], lang=head["lang"], text=full, score=round(score, 4),
        )


INDEX = LawIndex()
