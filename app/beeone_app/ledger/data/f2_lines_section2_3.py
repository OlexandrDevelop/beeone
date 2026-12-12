# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Income Statement F2 lines of sections II and III and of the 2-м/2-мс variant
(docs/бухоблік/звіт-ф2-фінансові-результати.md › Розділ II, Розділ III, Варіанти звіту).

Formula notation as in f2_lines_section1.py: ЧК(р), ЧД(р), line references [код], "+", "−". The parser is BUH-163.
Section IV (2600–2650) is deliberately absent: joint-stock companies are not among the users (decision in the doc).
"""

SECTION_II = "II"
SECTION_III = "III"
SECTION_SMALL = "small"

_OCI_NAME = "Дооцінка (уцінка) необоротних активів, фінансових інструментів, накопичені курсові різниці, частка іншого сукупного доходу, інший сукупний дохід"

# (code, name, formula, section, brackets, expense_element)
# expense_element is the EXPENSE_ELEMENT value whose turnovers form the line (section III only).
F2_SECTION2_LINES = [
	("2400", "Дооцінка (уцінка) необоротних активів", "ЧК(411) + ЧК(412)", SECTION_II, False, None),
	("2405", _OCI_NAME, "0", SECTION_II, False, None),
	("2410", _OCI_NAME, "0", SECTION_II, False, None),
	("2415", _OCI_NAME, "0", SECTION_II, False, None),
	("2445", _OCI_NAME, "0", SECTION_II, False, None),
	("2450", "Інший сукупний дохід до оподаткування", "[2400] + [2405] + [2410] + [2415] + [2445]", SECTION_II, False, None),
	("2455", "Податок на прибуток, пов'язаний з іншим сукупним доходом", "0", SECTION_II, False, None),
	("2460", "Інший сукупний дохід після оподаткування", "[2450] − [2455]", SECTION_II, False, None),
	("2465", "Сукупний дохід", "[2350] − [2355] + [2460]", SECTION_II, False, None),
]

F2_SECTION3_LINES = [
	("2500", "Матеріальні затрати", "materials", SECTION_III, False, "materials"),
	("2505", "Витрати на оплату праці", "labour", SECTION_III, False, "labour"),
	("2510", "Відрахування на соціальні заходи", "social", SECTION_III, False, "social"),
	("2515", "Амортизація", "depreciation", SECTION_III, False, "depreciation"),
	("2520", "Інші операційні витрати", "other", SECTION_III, False, "other"),
	("2550", "Разом", "[2500] + [2505] + [2510] + [2515] + [2520]", SECTION_III, False, None),
]

# Line code -> EXPENSE_ELEMENT value (section III).
F2_SECTION3_ELEMENTS = {line[0]: line[5] for line in F2_SECTION3_LINES if line[5]}

# Form 2-м (НП(С)БО 25, Додаток 1; J0901107): (code, name, brackets). Its «інші» lines are the sums of the lines of section I
# of the full form with the same name and the lines folded into them (2240 = 2200 + 2220 + 2240, 2180 = 2130 + 2150 + 2180,
# 2270 = 2250 + 2255 + 2270): FOLDS_2M = {code: the lines of section I that make it}.
F2_M_LINES = [
	("2000", "Чистий дохід від реалізації продукції (товарів, робіт, послуг)", False),
	("2120", "Інші операційні доходи", False),
	("2240", "Інші доходи", False),
	("2280", "Разом доходи", False),
	("2050", "Собівартість реалізованої продукції (товарів, робіт, послуг)", True),
	("2180", "Інші операційні витрати", True),
	("2270", "Інші витрати", True),
	("2285", "Разом витрати", True),
	("2290", "Фінансовий результат до оподаткування", False),
	("2300", "Податок на прибуток", True),
	("2350", "Чистий прибуток (збиток)", False),
]
FOLDS_2M = {
	"2000": ("2000",), "2120": ("2120",), "2240": ("2200", "2220", "2240"), "2050": ("2050",),
	"2180": ("2130", "2150", "2180"), "2270": ("2250", "2255", "2270"), "2300": ("2300",),
}

# Form 2-мс (НП(С)БО 25, Додаток 2; J0901205): 2000, 2160, 2280, 2050, 2165, 2285, 2290, 2300, 2310, 2350.
# (2-м has other lines, see F2_M_LINES; 2310 is not filled: the expenses and incomes after tax are not kept.)
F2_SMALL_LINES = [
	("2000", "Чистий дохід", "ЧК(701) + ЧК(702) + ЧК(703) − ЧД(704)", SECTION_SMALL, False, None),
	("2160", "Інші доходи", "[2120] + [2200] + [2220] + [2240]", SECTION_SMALL, False, None),
	("2280", "Разом доходи", "[2000] + [2160]", SECTION_SMALL, False, None),
	("2050", "Собівартість реалізованої продукції", "ЧД(901) + ЧД(902) + ЧД(903)", SECTION_SMALL, True, None),
	("2165", "Інші витрати", "[2130] + [2150] + [2180] + [2250] + [2255] + [2270]", SECTION_SMALL, True, None),
	("2285", "Разом витрати", "[2050] + [2165]", SECTION_SMALL, True, None),
	("2290", "Фінансовий результат до оподаткування", "[2280] − [2285]", SECTION_SMALL, False, None),
	("2300", "Податок на прибуток", "ЧД(981)", SECTION_SMALL, True, None),
	("2310", "Витрати (доходи), які зменшують (збільшують) фінансовий результат після оподаткування", "0", SECTION_SMALL, True, None),
	("2350", "Чистий прибуток (збиток)", "[2290] − [2300] − [2310]", SECTION_SMALL, False, None),
]
