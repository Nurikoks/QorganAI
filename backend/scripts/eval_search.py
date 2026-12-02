"""Проверка качества поиска: попадает ли нужная статья в топ-k.

Запуск (из папки backend):  python -m scripts.eval_search
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.lang import detect_lang  # noqa: E402
from app.rag import INDEX  # noqa: E402

# (вопрос, ожидаемый кодекс ngr, ожидаемая статья)
CASES = [
    ("Какой размер алиментов на одного ребенка?", "K1100000518", "139"),
    ("Бір балаға алимент мөлшері қанша?", "K1100000518", "139"),
    ("бир балага алимент канша толейди", "K1100000518", "139"),
    ("Сколько дней у меня чтобы обжаловать штраф?", "K1400000235", "826-2"),
    ("Айыппұлға шағымдану мерзімі қанша күн?", "K1400000235", "826-2"),
    ("Можно ли заплатить половину штрафа?", "K1400000235", "811"),
    ("Меня уволили, в какой срок можно обратиться в суд?", "K1500000414", "160"),
    ("Жұмыстан шығарылдым, сотқа қанша уақыт ішінде жүгінуге болады?", "K1500000414", "160"),
    ("Какое наказание за кражу?", "K1400000226", "188"),
    ("Мошенники в интернете обманом забрали деньги", "K1400000226", "190"),
    ("Алаяқтар ақшамды алдап алды", "K1400000226", "190"),
    ("Работодатель задерживает зарплату", "K1500000414", "113"),
    ("Как расторгнуть брак через суд?", "K1100000518", "19"),
    ("Право на защитника при задержании", "K1400000231", "64"),
    ("Право на ежегодный оплачиваемый трудовой отпуск сколько дней", "K1500000414", "88"),
]


async def main(k: int = 6) -> None:
    INDEX.load()
    hits = 0
    for q, ngr, art in CASES:
        lang = detect_lang(q)
        res = await INDEX.search([q], lang, k=k)
        found = [(s.ngr, s.article) for s in res]
        ok = (ngr, art) in found
        hits += ok
        rank = found.index((ngr, art)) + 1 if ok else "-"
        print(f"{'OK ' if ok else 'MISS'} [{lang}] rank={rank}  {q}")
        if not ok:
            print("      top:", ", ".join(f"{s.code} {s.article}" for s in res[:4]))
    print(f"\nHit@{k}: {hits}/{len(CASES)} = {hits / len(CASES):.0%}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
