"""Скачивает актуальные тексты кодексов РК с adilet.zan.kz (рус + каз).

Запуск:  python -m scripts.fetch_laws   (из папки backend)
Результат: data/laws/<ngr>_<lang>.json
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.laws_catalog import LAWS  # noqa: E402

API = "https://adilet.zan.kz/api/documents"
OUT = Path(__file__).resolve().parents[2] / "data" / "laws"
LANGS = ("rus", "kaz")
HEADERS = {"User-Agent": "QorganAI-student-project/0.1 (legal-literacy research)"}


def fetch(client: httpx.Client, ngr: str, lang: str) -> dict:
    meta = client.get(f"{API}/by-ngr/{ngr}", params={"language": lang})
    meta.raise_for_status()
    doc = meta.json()["document"]
    if not doc.get("text_content") and doc.get("id"):
        full = client.get(f"{API}/{doc['id']}")
        full.raise_for_status()
        doc = full.json()["document"]
    return doc


def main(force: bool = False) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers=HEADERS, timeout=120, follow_redirects=True) as client:
        for law in LAWS:
            for lang in LANGS:
                path = OUT / f"{law['ngr']}_{lang}.json"
                if path.exists() and not force:
                    print(f"skip  {path.name}")
                    continue
                try:
                    doc = fetch(client, law["ngr"], lang)
                except httpx.HTTPError as exc:
                    print(f"FAIL  {law['ngr']} {lang}: {exc}")
                    continue
                text = doc.get("text_content") or ""
                if not text:
                    print(f"EMPTY {law['ngr']} {lang}")
                    continue
                record = {
                    "ngr": law["ngr"],
                    "lang": "ru" if lang == "rus" else "kk",
                    "title": doc.get("title_ru") if lang == "rus" else doc.get("title_kz"),
                    "title_ru": doc.get("title_ru"),
                    "title_kz": doc.get("title_kz"),
                    "is_actual": doc.get("is_actual"),
                    "updated_at": doc.get("updated_at"),
                    "url": f"https://adilet.zan.kz/{lang}/docs/{law['ngr']}",
                    "html": text,
                }
                path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
                print(f"ok    {path.name}  {len(text) // 1024} KB  {record['title_ru']}")
                time.sleep(1.0)  # бережём сервер adilet


if __name__ == "__main__":
    main(force="--force" in sys.argv)
