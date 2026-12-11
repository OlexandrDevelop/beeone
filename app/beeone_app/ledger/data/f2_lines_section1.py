# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Income Statement F2 section I lines with formulas (docs/бухоблік/звіт-ф2-фінансові-результати.md › Розділ I).

Formula notation: ЧК(р), ЧД(р), line references [код], max(a, b), "+", "−". The parser is BUH-163.
Р, Р2, Р3 are written out inline in the formulas of the result lines.
"""

SECTION_I = "I"

_INSURANCE = "Рядки страхової діяльності"

_P = "[2090] − [2095] + [2120] − [2130] − [2150] − [2180]"
_P2 = "[2190] − [2195] + [2200] + [2220] + [2240] − [2250] − [2255] − [2270]"
_P3 = "[2290] − [2295] − [2300] + [2305]"

# (code, name, formula, section, brackets, income_item)
# income_item restricts the 746 turnover of the line to one Income and Expense Item (2241 only).
F2_SECTION1_LINES = [
	("2000", "Чистий дохід від реалізації продукції (товарів, робіт, послуг)", "ЧК(701) + ЧК(702) + ЧК(703) − ЧД(704)", SECTION_I, False, None),
	("2010", _INSURANCE, "0", SECTION_I, False, None),
	("2011", _INSURANCE, "0", SECTION_I, False, None),
	("2012", _INSURANCE, "0", SECTION_I, False, None),
	("2013", _INSURANCE, "0", SECTION_I, False, None),
	("2014", _INSURANCE, "0", SECTION_I, False, None),
	("2050", "Собівартість реалізованої продукції (товарів, робіт, послуг)", "ЧД(901) + ЧД(902) + ЧД(903)", SECTION_I, True, None),
	("2070", _INSURANCE, "0", SECTION_I, False, None),
	("2105", _INSURANCE, "0", SECTION_I, False, None),
	("2110", _INSURANCE, "0", SECTION_I, False, None),
	("2090", "Валовий прибуток", "max([2000] − [2050], 0)", SECTION_I, False, None),
	("2095", "Валовий збиток", "max([2050] − [2000], 0)", SECTION_I, True, None),
	("2120", "Інший операційний дохід", "ЧК(711) + ЧК(712) + ЧК(713) + ЧК(714) + ЧК(715) + ЧК(716) + ЧК(717) + ЧК(718) + ЧК(719)", SECTION_I, False, None),
	("2121", "у тому числі: дохід від зміни вартості активів за справедливою вартістю", "0", SECTION_I, False, None),
	("2122", "у тому числі: дохід від первісного визнання біологічних активів", "0", SECTION_I, False, None),
	("2130", "Адміністративні витрати", "ЧД(92)", SECTION_I, True, None),
	("2150", "Витрати на збут", "ЧД(93)", SECTION_I, True, None),
	("2180", "Інші операційні витрати", "ЧД(942) + ЧД(943) + ЧД(944) + ЧД(945) + ЧД(946) + ЧД(947) + ЧД(948) + ЧД(949)", SECTION_I, True, None),
	("2181", "у тому числі: витрати від зміни вартості активів", "0", SECTION_I, False, None),
	("2182", "у тому числі: витрати від первісного визнання біологічних активів", "0", SECTION_I, False, None),
	("2190", "Фінансовий результат від операційної діяльності: прибуток", f"max({_P}, 0)", SECTION_I, False, None),
	("2195", "Фінансовий результат від операційної діяльності: збиток", f"max(−({_P}), 0)", SECTION_I, True, None),
	("2200", "Дохід від участі в капіталі", "0", SECTION_I, False, None),
	("2220", "Інші фінансові доходи", "ЧК(73)", SECTION_I, False, None),
	("2240", "Інші доходи", "ЧК(742) + ЧК(744) + ЧК(746)", SECTION_I, False, None),
	("2241", "у тому числі дохід від благодійної допомоги", "ЧК(746)", SECTION_I, False, "charity_aid"),
	("2250", "Фінансові витрати", "ЧД(951) + ЧД(952)", SECTION_I, True, None),
	("2255", "Втрати від участі в капіталі", "0", SECTION_I, True, None),
	("2270", "Інші витрати", "ЧД(972) + ЧД(974) + ЧД(975) + ЧД(976) + ЧД(977)", SECTION_I, True, None),
	("2275", "Прибуток (збиток) від впливу інфляції на монетарні статті", "0", SECTION_I, False, None),
	("2290", "Фінансовий результат до оподаткування: прибуток", f"max({_P2}, 0)", SECTION_I, False, None),
	("2295", "Фінансовий результат до оподаткування: збиток", f"max(−({_P2}), 0)", SECTION_I, True, None),
	("2300", "Витрати (дохід) з податку на прибуток", "ЧД(981)", SECTION_I, True, None),
	("2305", "Прибуток (збиток) від припиненої діяльності після оподаткування", "0", SECTION_I, False, None),
	("2350", "Чистий фінансовий результат: прибуток", f"max({_P3}, 0)", SECTION_I, False, None),
	("2355", "Чистий фінансовий результат: збиток", f"max(−({_P3}), 0)", SECTION_I, True, None),
]
