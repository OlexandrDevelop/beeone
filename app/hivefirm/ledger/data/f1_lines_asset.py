# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Balance Sheet F1 asset lines with formulas (docs/бухоблік/звіт-ф1-баланс.md › Рядки (повна форма)).

Formula notation: СД(р), СК(р), РСД(р), РСК(р), line references [код], "+", "−";
"РСД(641) за податком income_tax" restricts the balance to one Tax Kind. The parser is BUH-153.
"""

SECTION_I = "I"
SECTION_II = "II"
SECTION_III = "III"
SECTION_BALANCE = "Баланс"

_GROUP_I = (
	"Інвестиційна нерухомість, довгострокові біологічні активи, довгострокові фінансові інвестиції, "
	"довгострокова дебіторська заборгованість, відстрочені податкові активи, гудвіл, інші рядки розділу I"
)
_GROUP_BIO = "Поточні біологічні активи, депозити перестрахування, векселі одержані"
_GROUP_ACCRUED = "з нарахованих доходів; із внутрішніх розрахунків"
_GROUP_REINSURER = "Частка перестраховика у страхових резервах"

# (code, name, formula, section, brackets)
F1_ASSET_LINES = [
	("1000", "Нематеріальні активи", "[1001] − [1002]", SECTION_I, False),
	("1001", "первісна вартість", "СД(12)", SECTION_I, False),
	("1002", "накопичена амортизація", "СК(133)", SECTION_I, True),
	("1005", "Незавершені капітальні інвестиції", "СД(15)", SECTION_I, False),
	("1010", "Основні засоби", "[1011] − [1012]", SECTION_I, False),
	("1011", "первісна вартість", "СД(10) + СД(11)", SECTION_I, False),
	("1012", "знос", "СК(131) + СК(132)", SECTION_I, True),
	("1015", _GROUP_I, "0", SECTION_I, False),
	("1020", _GROUP_I, "0", SECTION_I, False),
	("1030", _GROUP_I, "0", SECTION_I, False),
	("1035", _GROUP_I, "0", SECTION_I, False),
	("1040", _GROUP_I, "0", SECTION_I, False),
	("1045", _GROUP_I, "0", SECTION_I, False),
	("1050", _GROUP_I, "0", SECTION_I, False),
	("1060", _GROUP_I, "0", SECTION_I, False),
	("1065", _GROUP_I, "0", SECTION_I, False),
	("1090", "Інші необоротні активи", "0", SECTION_I, False),
	(
		"1095",
		"Усього за розділом I",
		"[1000] + [1005] + [1010] + [1015] + [1020] + [1030] + [1035] + [1040] + [1045] + [1050] + [1060] + [1065] + [1090]",
		SECTION_I,
		False,
	),
	("1100", "Запаси", "[1101] + [1102] + [1103] + [1104]", SECTION_II, False),
	("1101", "Виробничі запаси", "СД(20) + СД(22)", SECTION_II, False),
	("1102", "Незавершене виробництво", "СД(23) + СД(91)", SECTION_II, False),
	("1103", "Готова продукція", "СД(26)", SECTION_II, False),
	("1104", "Товари", "СД(28)", SECTION_II, False),
	("1110", _GROUP_BIO, "0", SECTION_II, False),
	("1115", _GROUP_BIO, "0", SECTION_II, False),
	("1120", _GROUP_BIO, "0", SECTION_II, False),
	(
		"1125",
		"Дебіторська заборгованість за продукцію, товари, роботи, послуги",
		"РСД(361) + РСД(362) − СК(38)",
		SECTION_II,
		False,
	),
	(
		"1130",
		"Дебіторська заборгованість за розрахунками: за виданими авансами",
		"СД(371) + РСД(631) + РСД(632)",
		SECTION_II,
		False,
	),
	("1135", "з бюджетом", "РСД(641) + РСД(642) + РСД(651)", SECTION_II, False),
	("1136", "у тому числі з податку на прибуток", "РСД(641) за податком income_tax", SECTION_II, False),
	("1140", _GROUP_ACCRUED, "0", SECTION_II, False),
	("1145", _GROUP_ACCRUED, "0", SECTION_II, False),
	(
		"1155",
		"Інша поточна дебіторська заборгованість",
		"РСД(372) + СД(375) + РСД(377) + РСД(684) + РСД(685) + РСД(661) + РСД(663)",
		SECTION_II,
		False,
	),
	("1160", "Поточні фінансові інвестиції", "0", SECTION_II, False),
	("1165", "Гроші та їх еквіваленти", "СД(30) + СД(31) + СД(33)", SECTION_II, False),
	("1166", "Готівка", "СД(30)", SECTION_II, False),
	("1167", "Рахунки в банках", "СД(31)", SECTION_II, False),
	("1170", "Витрати майбутніх періодів", "СД(39)", SECTION_II, False),
	("1180", _GROUP_REINSURER, "0", SECTION_II, False),
	("1181", _GROUP_REINSURER, "0", SECTION_II, False),
	("1182", _GROUP_REINSURER, "0", SECTION_II, False),
	("1183", _GROUP_REINSURER, "0", SECTION_II, False),
	("1184", _GROUP_REINSURER, "0", SECTION_II, False),
	("1190", "Інші оборотні активи", "СД(643)", SECTION_II, False),
	(
		"1195",
		"Усього за розділом II",
		"[1100] + [1110] + [1115] + [1120] + [1125] + [1130] + [1135] + [1140] + [1145] + [1155] + [1160] + [1165] + [1170] + [1180] + [1190]",
		SECTION_II,
		False,
	),
	(
		"1200",
		"Необоротні активи, утримувані для продажу, та групи вибуття",
		"0",
		SECTION_III,
		False,
	),
	("1300", "Баланс", "[1095] + [1195] + [1200]", SECTION_BALANCE, False),
]
