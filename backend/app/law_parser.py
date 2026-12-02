"""Разбор HTML кодекса с adilet.zan.kz на статьи."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

ART_RU = re.compile(r"^Статья\s+(\d+(?:-\d+)*)\.?(?:\s+(.*))?$")
ART_KK = re.compile(r"^(\d+(?:-\d+)*)-бап\.?(?:\s+(.*))?$")
CHAPTER = re.compile(
    r"^(Глава|ГЛАВА|Раздел|РАЗДЕЛ|Параграф|\d+(?:-\d+)*-(?:тарау|ТАРАУ|бөлім|БӨЛІМ|параграф))\b",
)
NOISE_PREFIXES = (
    # «Примечание.»/«Ескертпе.» к статьям УК — содержательные, их не трогаем
    "Сноска", "Ескерту", "Примечание РЦПИ", "Примечание ИЗПИ", "РҚАО-ның ескертпесі", "ПРЕСС-РЕЛИЗ",
    "Қазақстан Республикасының Президенті", "Президент Республики Казахстан",
)
EXCLUDED = re.compile(r"^(Исключена|Исключен|алып тасталды|Алып тасталды)", re.IGNORECASE)


@dataclass
class Article:
    number: str
    title: str
    chapter: str
    anchor: str | None
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines).strip()


def _clean(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def html_to_blocks(html: str) -> list[tuple[str, str | None]]:
    """Возвращает список (строка текста, якорь zNNN) в порядке документа."""
    soup = BeautifulSoup(html, "html.parser")
    for el in soup.select("span.note, font[color]"):
        el.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    blocks: list[tuple[str, str | None]] = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "div"]):
        if el.find(["p", "h3", "div"]):  # берём только «листовые» блоки
            continue
        anchor_el = el.find("a", attrs={"name": True})
        anchor = anchor_el["name"] if anchor_el else el.get("id")
        for line in el.get_text().split("\n"):
            line = _clean(line)
            if line:
                blocks.append((line, anchor))
    return blocks


def parse_articles(html: str, lang: str) -> list[Article]:
    art_re = ART_RU if lang == "ru" else ART_KK
    articles: list[Article] = []
    chapter = ""
    current: Article | None = None
    for line, anchor in html_to_blocks(html):
        if line.startswith(NOISE_PREFIXES):
            continue
        m = art_re.match(line)
        if m:
            current = Article(number=m.group(1), title=_clean(m.group(2) or ""), chapter=chapter, anchor=anchor)
            articles.append(current)
            continue
        if CHAPTER.match(line):
            chapter = line
            continue
        if current is not None:
            current.lines.append(line)
    # убираем исключённые/пустые статьи
    result = []
    for a in articles:
        body = a.text
        if not body and not a.title:
            continue
        if EXCLUDED.match(a.title) or (len(body) < 40 and EXCLUDED.match(body or "x")):
            continue
        result.append(a)
    return result


def split_long(text: str, limit: int = 1800) -> list[str]:
    """Режет длинную статью на куски по абзацам, не больше limit символов."""
    if len(text) <= limit:
        return [text]
    parts, buf = [], ""
    for para in text.split("\n"):
        if len(buf) + len(para) + 1 > limit and buf:
            parts.append(buf.strip())
            buf = ""
        while len(para) > limit:  # очень длинный абзац
            parts.append(para[:limit])
            para = para[limit:]
        buf += para + "\n"
    if buf.strip():
        parts.append(buf.strip())
    return parts
