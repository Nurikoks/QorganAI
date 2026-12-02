"""Простое определение языка вопроса: kk / ru / other."""
from __future__ import annotations

import re

KK_LETTERS = set("әғқңөұүһіӘҒҚҢӨҰҮҺІ")
# частые казахские слова, которые пишут без спец-букв (с телефона)
KK_WORDS = {
    "мен", "сен", "ол", "биз", "сиз", "сіз", "бар", "жок", "жоқ", "калай", "қалай", "керек", "бойынша",
    "туралы", "жане", "және", "деп", "емес", "кайда", "қайда", "кім", "ким", "ушин", "үшін", "маган",
    "маған", "менин", "менің", "бала", "балам", "куйеуим", "күйеуім", "айелим", "әйелім", "жумыс", "жұмыс",
    "жалакы", "жалақы", "акша", "ақша", "уй", "үй", "бере", "береді", "алады", "болады",
    "болса", "кейин", "кейін", "дейін", "дейин", "ма", "ме", "ба", "бе", "па", "пе", "ғой", "гой", "еді", "еди",
    "канша", "қанша", "бир", "бір", "балага", "балаға", "толейди", "төлейді", "толемей", "истеймин", "істеймін", "кетти", "кетті", "тастап", "алмай", "бермей", "жатыр", "отыр", "азамат", "заң", "зан", "құқық", "кукык",
}
WORD = re.compile(r"[A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі]+")


def detect_lang(text: str, hint: str | None = None) -> str:
    if any(ch in KK_LETTERS for ch in text):
        return "kk"
    words = [w.lower() for w in WORD.findall(text)]
    if not words:
        return hint or "ru"
    cyr = sum(1 for w in words if re.search(r"[А-Яа-яЁё]", w))
    if cyr < len(words) / 2:
        return "other"
    kk_hits = sum(1 for w in words if w in KK_WORDS)
    if kk_hits >= 2 or (kk_hits == 1 and len(words) <= 4):
        return "kk"
    return "ru"


LANG_NAMES = {"kk": "Kazakh (қазақ тілі, Cyrillic)", "ru": "Russian (русский)", "other": "the same language as the user"}
