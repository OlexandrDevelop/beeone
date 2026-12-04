# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Balance Sheet F1 variants «Мала (1-м)» and «Мікро (1-мс)»
(docs/бухоблік/звіт-ф1-баланс.md › Варіанти звіту, Відкриті питання).

The forms keep the line codes of the full balance. Until the line lists are
reconciled with the appendices to НП(С)БО 25, the lines of the catalog with a
non-zero amount in any column are shown, plus the lines below that are always
shown, even when zero.
"""

# Totals of the sections and of the balance.
SMALL_FORM_TOTALS = ("1095", "1195", "1300", "1495", "1595", "1695", "1900")
# Dividing (parent) lines.
SMALL_FORM_DIVIDERS = ("1000", "1010", "1100", "1125", "1165")
SMALL_FORM_ALWAYS_SHOWN = SMALL_FORM_TOTALS + SMALL_FORM_DIVIDERS

# Statement form (STATEMENT_FORM value) -> the form number in the report title.
SMALL_FORM_NUMBERS = {"small": "1-м", "micro": "1-мс"}
FULL_FORM_TITLE = "Баланс (Звіт про фінансовий стан)"
