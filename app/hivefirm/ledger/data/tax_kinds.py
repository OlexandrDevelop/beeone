# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Predefined Tax Kind elements (docs/бухоблік/податки-і-збори.md › Предвизначені елементи)."""

# code, tax_name, account, budget_code
PREDEFINED_TAX_KINDS = [
    ("vat", "Податок на додану вартість", "641", "14010100"),
    ("income_tax", "Податок на прибуток", "641", "11021000"),
    ("pit", "Податок на доходи фізичних осіб", "641", ""),
    ("military_levy", "Військовий збір", "642", ""),
    ("ssc", "Єдиний соціальний внесок", "651", ""),
    ("single_tax", "Єдиний податок", "641", "18050400"),
]
