"""Нормативные акты РК, которые попадают в базу знаний QorganAI.

ngr — регистрационный номер акта на adilet.zan.kz (часть URL /rus/docs/<ngr>).
area — правовая сфера, по ней фильтрует поиск и интерфейс.
"""

LAWS = [
    {"ngr": "K950001000_", "area": "constitution", "short_ru": "Конституция РК", "short_kk": "ҚР Конституциясы"},
    {"ngr": "K1400000226", "area": "criminal", "short_ru": "УК РК", "short_kk": "ҚР ҚК"},
    {"ngr": "K1400000231", "area": "criminal_process", "short_ru": "УПК РК", "short_kk": "ҚР ҚПК"},
    {"ngr": "K1400000235", "area": "administrative", "short_ru": "КоАП РК", "short_kk": "ҚР ӘҚБтК"},
    {"ngr": "K2000000350", "area": "administrative_process", "short_ru": "АППК РК", "short_kk": "ҚР ӘРПК"},
    {"ngr": "K940001000_", "area": "civil", "short_ru": "ГК РК (Общая часть)", "short_kk": "ҚР АК (Жалпы бөлім)"},
    {"ngr": "K990000409_", "area": "civil", "short_ru": "ГК РК (Особенная часть)", "short_kk": "ҚР АК (Ерекше бөлім)"},
    {"ngr": "K1500000377", "area": "civil_process", "short_ru": "ГПК РК", "short_kk": "ҚР АПК"},
    {"ngr": "K1500000414", "area": "labor", "short_ru": "Трудовой кодекс РК", "short_kk": "ҚР Еңбек кодексі"},
    {"ngr": "K1100000518", "area": "family", "short_ru": "Кодекс о браке и семье РК", "short_kk": "ҚР Неке және отбасы кодексі"},
    {"ngr": "K1500000375", "area": "business", "short_ru": "Предпринимательский кодекс РК", "short_kk": "ҚР Кәсіпкерлік кодексі"},
]

AREAS = {
    "constitution": {"ru": "Конституция", "kk": "Конституция"},
    "criminal": {"ru": "Уголовное право", "kk": "Қылмыстық құқық"},
    "criminal_process": {"ru": "Уголовный процесс", "kk": "Қылмыстық процесс"},
    "administrative": {"ru": "Административное право", "kk": "Әкімшілік құқық"},
    "administrative_process": {"ru": "Административный процесс", "kk": "Әкімшілік процесс"},
    "civil": {"ru": "Гражданское право", "kk": "Азаматтық құқық"},
    "civil_process": {"ru": "Гражданский процесс", "kk": "Азаматтық процесс"},
    "labor": {"ru": "Трудовое право", "kk": "Еңбек құқығы"},
    "family": {"ru": "Семейное право", "kk": "Отбасы құқығы"},
    "business": {"ru": "Предпринимательское право", "kk": "Кәсіпкерлік құқық"},
}

BY_NGR = {law["ngr"]: law for law in LAWS}
