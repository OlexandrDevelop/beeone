# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Balance Sheet F1 variants «Мала (1-м)» and «Мікро (1-мс)»
(docs/бухоблік/звіт-ф1-баланс.md › Варіанти звіту).

The line lists are those of the appendices to НП(С)БО 25 «Спрощена фінансова звітність» (Додаток 1 — Ф1-м, Додаток 2 —
Ф1-мс) as the printed forms of ДПС have them (the blanks fin_small / fin_micro and the XSD J0901107 / J0901205). The
forms keep the codes of the full balance, but only these lines are on them, always shown, even when zero. A line of the
full balance the form has not is folded into the line of its section that takes it (FOLDS); the lines that are only
«у тому числі» of a line of the form (1016, 1017, 1021, 1022, 1101, 1102, 1104, 1166, 1167, 1181–1184, 1103, 1136, 1621 on
Ф1-мс) are not folded: their amount is already in the parent line.
"""

# Statement form (STATEMENT_FORM value) -> the lines of the form in the order of the printed form.
SMALL_FORM_LINES = {
	"small": (
		# Актив
		"1000", "1001", "1002", "1005", "1010", "1011", "1012", "1020", "1030", "1090", "1095",
		"1100", "1103", "1110", "1125", "1135", "1136", "1155", "1160", "1165", "1170", "1190", "1195",
		"1200", "1300",
		# Пасив
		"1400", "1410", "1415", "1420", "1425", "1495", "1595",
		"1600", "1610", "1615", "1620", "1621", "1625", "1630", "1665", "1690", "1695", "1700", "1900",
	),
	"micro": (
		"1010", "1011", "1012", "1090", "1095", "1100", "1155", "1165", "1190", "1195", "1300",
		"1400", "1420", "1425", "1495", "1595", "1600", "1615", "1620", "1625", "1630", "1690", "1695", "1900",
	),
}

# Totals of the sections and of the balance.
SMALL_FORM_TOTALS = ("1095", "1195", "1300", "1495", "1595", "1695", "1900")

# The long-term lines of the full balance Ф1-м has not: «інші необоротні активи» 1090 (the long-term receivables 1035
# go with the long-term financial investments 1030, the line of the form, T-2814).
_OTHER_NONCURRENT = {code: "1090" for code in ("1015", "1040", "1045", "1050", "1060", "1065")}
_OTHER_LIABILITIES = {code: "1690" for code in ("1605", "1635", "1640", "1645", "1650", "1660", "1670")}

# The lines of the full balance the form has not -> the line of the form that takes them.
FOLDS = {
	"small": {
		**_OTHER_NONCURRENT, "1035": "1030",
		"1115": "1190", "1120": "1190", "1180": "1190",
		**{code: "1155" for code in ("1130", "1140", "1145")},
		"1405": "1410", "1430": "1425", "1435": "1415",
		**_OTHER_LIABILITIES,
	},
	"micro": {
		**_OTHER_NONCURRENT, **{code: "1090" for code in ("1000", "1005", "1020", "1030", "1035")},
		"1110": "1100",
		**{code: "1190" for code in ("1115", "1120", "1160", "1170", "1180", "1200")},
		**{code: "1155" for code in ("1125", "1130", "1135", "1140", "1145")},
		**{code: "1400" for code in ("1405", "1410", "1415", "1435")}, "1430": "1425",
		**_OTHER_LIABILITIES, **{code: "1690" for code in ("1610", "1665", "1700")},
	},
}
# A fold across the totals: the micro form has no section III / IV, so 1200 is in 1195 and 1700 in 1695.
FOLDED_TOTALS = {"micro": {"1200": "1195", "1700": "1695"}}

# Lines that are only «у тому числі» of a line of the form: they stay inside their parent and are not folded.
INFORMATIONAL = (
	"1001", "1002", "1016", "1017", "1021", "1022", "1101", "1102", "1103", "1104", "1136", "1166", "1167", "1181", "1182", "1183",
	"1184", "1621",
)

# Names of the lines on the form where they differ from the full balance.
SMALL_FORM_NAMES = {
	"small": {},
	"micro": {"1400": "Капітал", "1100": "Запаси", "1155": "Поточна дебіторська заборгованість"},
}

# Statement form (STATEMENT_FORM value) -> the form number in the report title.
SMALL_FORM_NUMBERS = {"small": "1-м", "micro": "1-мс"}
FULL_FORM_TITLE = "Баланс (Звіт про фінансовий стан)"


def fold_columns(values, form):
	"""{code: {column: amount}} of the full balance -> the same for the lines of the form: every folded line is added to
	its target (and to the total across which it is folded) and removed; the informational lines are kept as they are."""
	out = {code: dict(columns) for code, columns in values.items()}
	totals = FOLDED_TOTALS.get(form, {})
	for code, target in FOLDS.get(form, {}).items():
		columns = out.pop(code, None)
		if not columns:
			continue
		for name in (target, totals.get(code)):
			if name:
				for column, amount in columns.items():
					out.setdefault(name, {}).setdefault(column, 0)
					out[name][column] += amount
	return out
