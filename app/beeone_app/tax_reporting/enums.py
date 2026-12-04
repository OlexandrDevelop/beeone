# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Перерахування підсистеми податкової звітності (ZVT-001).

Усі перерахування підсистеми податкової звітності визначені згідно з docs/звітність/перерахування.md
та специфікацією tasks/звітність/ZVT-001-перерахування-звітності-структура.md:
- системи оподаткування (tax_system)
- види бюджетних платежів (budget_charge_kind)
- статуси квитанцій (receipt_status)
- режим оподаткування для звітності (reporting_regime)
- періодичність звіту (report_periodicity)
- тип звіту (report_type)
- стан звіту (report_status)
- вид квитанції (receipt_kind)
- стан документа в журналі поданих (submission_status)
- провайдер підпису і подання (signature_provider)
- середовище ДПС (dps_environment)
- рівень підпису (sign_level)
- режим перевірки сертифіката (ca_mode)
- вид книги обліку (book_kind)
- вид запису книги (book_entry_kind)
- період / база ЄСВ ФОП (ssc_base_kind)
- параметр податку (tax_parameter, ZVT-004)
- функції options(), label(), default().
"""

from typing import List, Tuple

ENUMS: dict[str, list[tuple[str, str]]] = {
    # 1. Системи оподаткування
    "tax_system": [
        ("general_tax", "Загальна система оподаткування"),
        ("ep_group_1", "Єдиний податок 1 група"),
        ("ep_group_2", "Єдиний податок 2 група"),
        ("ep_group_3_3pct", "Єдиний податок 3 група (3 %)"),
        ("ep_group_3_5pct", "Єдиний податок 3 група (5 %)"),
    ],
    # 2. Види бюджетних платежів
    "budget_charge_kind": [
        ("single_tax", "Єдиний податок"),
        ("pit", "ПДФО"),
        ("military_levy", "Військовий збір"),
        ("ssc_self", "ЄСВ"),
        ("income_tax", "Податок на прибуток"),
        ("vat", "ПДВ"),
    ],
    # 3. Статуси квитанцій
    "receipt_status": [
        ("accepted", "Прийнято"),
        ("rejected", "Відхилено"),
    ],
    # 4. Режим оподаткування для звітності
    "reporting_regime": [
        ("fop_ep1", "ФОП, єдиний податок 1 група"),
        ("fop_ep2", "ФОП, єдиний податок 2 група"),
        ("fop_ep3", "ФОП, єдиний податок 3 група"),
        ("fop_ep4", "ФОП, єдиний податок 4 група"),
        ("fop_general", "ФОП, загальна система"),
        ("llc_general", "Юрособа, загальна система"),
        ("llc_ep3", "Юрособа, єдиний податок 3 група"),
        ("llc_invalid", "Юрособа, інша (ЄП 1/2/4)"),
    ],
    # 5. Періодичність звіту
    "report_periodicity": [
        ("month", "Місяць"),
        ("quarter", "Квартал"),
        ("half_year", "Півріччя"),
        ("nine_months", "Дев'ять місяців"),
        ("year", "Рік"),
        ("custom", "Довільний"),
    ],
    # 6. Тип звіту
    "report_type": [
        ("original", "Звітний"),
        ("new_original", "Новий звітний"),
        ("correcting", "Уточнюючий"),
    ],
    # 7. Стан звіту
    "report_status": [
        ("draft", "Чернетка"),
        ("filled", "Заповнено"),
        ("checked", "Перевірено"),
        ("signed", "Підписано"),
        ("sent", "Надіслано"),
        ("accepted", "Прийнято"),
        ("rejected", "Відхилено"),
        ("outdated", "Застарілий"),
    ],
    # 8. Вид квитанції
    "receipt_kind": [
        ("receipt_1", "Квитанція №1"),
        ("receipt_2", "Квитанція №2"),
    ],
    # 9. Стан документа в журналі поданих
    "submission_status": [
        ("signed", "Підписано"),
        ("sent", "Надіслано"),
        ("accepted", "Прийнято"),
        ("rejected", "Відхилено"),
        ("outdated", "Застарілий"),
    ],
    # 10. Провайдер підпису і подання
    "signature_provider": [
        ("iit_eusign", "ІІТ (EUSign)"),
        ("test", "Тестовий провайдер"),
        ("other", "Інший API"),
        ("dstu_server", "КЕП на сервері (ДСТУ 4145)"),
    ],
    # 11. Середовище ДПС
    "dps_environment": [
        ("production", "Робоче"),
        ("staging", "Тестове"),
        ("sandbox", "Пісочниця (імітація ДПС)"),
    ],
    # 12. Рівень підпису
    "sign_level": [
        ("cades_bes", "CAdES-BES"),
        ("cades_t", "CAdES-T"),
    ],
    # 13. Режим перевірки сертифіката
    "ca_mode": [
        ("online", "Онлайн (OCSP і TSP ЦСК)"),
        ("offline", "Офлайн (лише тестовий ЦСК)"),
    ],
    # 14. Вид книги обліку
    "book_kind": [
        ("income", "Книга обліку доходів"),
        ("income_expense", "Книга обліку доходів і витрат"),
    ],
    # 15. Вид запису книги
    "book_entry_kind": [
        ("income", "Дохід"),
        ("non_income", "Не дохід"),
        ("expense", "Витрата"),
        ("non_expense", "Не витрата"),
    ],
    # 16. Період / база ЄСВ ФОП
    "ssc_base_kind": [
        ("minimum", "Мінімальний внесок"),
        ("chosen", "Обрана база"),
        ("exempt", "Звільнено"),
    ],
    # 17. Параметр податку (docs/звітність/регістр-параметри-податків.md)
    "tax_parameter": [
        ("min_wage", "Мінімальна заробітна плата"),
        ("living_wage", "Прожитковий мінімум для працездатних"),
        ("ssc_rate", "Ставка ЄСВ"),
        ("ssc_max_multiplier", "Максимальна база ЄСВ (кратність мінімальної)"),
        ("pit_rate", "Ставка ПДФО"),
        ("military_levy_rate", "Ставка військового збору"),
        ("military_levy_ep12_share", "Ставка військового збору ФОП на ЄП 1–2 груп (частка мінімальної зарплати)"),
        ("military_levy_ep3_rate", "Ставка військового збору ФОП на ЄП 3 групи"),
        ("psp_share", "Податкова соціальна пільга (частка прожиткового мінімуму)"),
        ("psp_income_multiplier", "Множник граничного доходу для ПСП"),
        ("profit_tax_rate", "Ставка податку на прибуток"),
        ("pit_dividend_rate", "Ставка ПДФО з дивідендів від платника податку на прибуток"),
        ("pit_dividend_rate_other", "Ставка ПДФО з дивідендів від неплатника податку на прибуток"),
        ("ep1_rate", "Ставка ЄП 1 групи (від прожиткового мінімуму)"),
        ("ep2_rate", "Ставка ЄП 2 групи (від мінімальної)"),
        ("ep3_rate_no_vat", "Ставка ЄП 3 групи (без ПДВ)"),
        ("ep3_rate_vat", "Ставка ЄП 3 групи (з ПДВ)"),
        ("ep1_income_limit", "Ліміт річного доходу ЄП 1 групи"),
        ("ep2_income_limit", "Ліміт річного доходу ЄП 2 групи"),
        ("ep3_income_limit", "Ліміт річного доходу ЄП 3 групи"),
        ("ep_staff_limit", "Ліміт кількості працівників ЄП 1 / 2"),
        ("vat_registration_limit", "Поріг обов'язкової реєстрації платником ПДВ"),
        ("pn_register_days", "Строк реєстрації ПН / РК"),
        ("pn_threshold_no_request", "Поріг ПН на вимогу покупця"),
        ("credit_period_days", "Строк права на кредит за ПН"),
        ("prro_offline_limit_hours", "Максимальна тривалість офлайн-режиму ПРРО"),
        ("shift_max_hours", "Максимальна тривалість зміни ПРРО"),
        ("vat_return_quarterly_limit", "Поріг щомісячної декларації ПДВ → квартальна"),
        ("profit_return_quarterly_threshold", "Поріг квартальної декларації з податку на прибуток"),
        ("profit_diff_income_threshold", "Поріг річного доходу для коригування на податкові різниці"),
        ("deadline_days", "Строк подання (днів після закінчення періоду)"),
    ],
}

_DEFAULTS: dict[str, str] = {
    "tax_system": "general_tax",
    "budget_charge_kind": "single_tax",
    "receipt_status": "accepted",
    "reporting_regime": "fop_ep1",
    "report_periodicity": "quarter",
    "report_type": "original",
    "report_status": "draft",
    "receipt_kind": "receipt_1",
    "submission_status": "signed",
    "signature_provider": "iit_eusign",
    "dps_environment": "production",
    "sign_level": "cades_t",
    "ca_mode": "online",
    "book_kind": "income",
    "book_entry_kind": "income",
    "ssc_base_kind": "minimum",
    "tax_parameter": "min_wage",
}

_NAME_ALIASES: dict[str, str] = {
    # tax_system
    "tax_systems": "tax_system",
    "taxation_system": "tax_system",
    "taxation_systems": "tax_system",
    "tax_regime": "tax_system",
    "tax_regimes": "tax_system",
    # budget_charge_kind
    "budget_charge_kinds": "budget_charge_kind",
    "budget_payment_kind": "budget_charge_kind",
    "budget_payment_kinds": "budget_charge_kind",
    "budget_payment": "budget_charge_kind",
    "budget_payments": "budget_charge_kind",
    "budget_charge": "budget_charge_kind",
    "budget_charges": "budget_charge_kind",
    "budget_payments_kind": "budget_charge_kind",
    # receipt_status
    "receipt_statuses": "receipt_status",
    "receipt_result": "receipt_status",
    "receipt_results": "receipt_status",
    "receipt_state": "receipt_status",
    "receipt_states": "receipt_status",
    # reporting_regime
    "reporting_regimes": "reporting_regime",
    "regime": "reporting_regime",
    "regimes": "reporting_regime",
    "report_regime": "reporting_regime",
    "report_regimes": "reporting_regime",
    # report_periodicity
    "report_periodicities": "report_periodicity",
    "periodicity": "report_periodicity",
    "periodicities": "report_periodicity",
    "reporting_periodicity": "report_periodicity",
    # report_type
    "report_types": "report_type",
    "reporting_type": "report_type",
    "reporting_types": "report_type",
    # report_status
    "report_statuses": "report_status",
    "report_state": "report_status",
    "report_states": "report_status",
    "reporting_status": "report_status",
    # receipt_kind
    "receipt_kinds": "receipt_kind",
    "receipt_type": "receipt_kind",
    "receipt_types": "receipt_kind",
    # submission_status
    "submission_statuses": "submission_status",
    "signed_document_status": "submission_status",
    "signed_document_statuses": "submission_status",
    "submission_state": "submission_status",
    # signature_provider
    "signature_providers": "signature_provider",
    "provider": "signature_provider",
    "providers": "signature_provider",
    "sign_provider": "signature_provider",
    "sign_providers": "signature_provider",
    # dps_environment
    "dps_environments": "dps_environment",
    "environment": "dps_environment",
    "environments": "dps_environment",
    "dps_env": "dps_environment",
    # sign_level
    "sign_levels": "sign_level",
    "signature_level": "sign_level",
    "signature_levels": "sign_level",
    # ca_mode
    "ca_modes": "ca_mode",
    "certificate_mode": "ca_mode",
    "certificate_validation_mode": "ca_mode",
    # book_kind
    "book_kinds": "book_kind",
    "book_type": "book_kind",
    "book_types": "book_kind",
    "ledger_book_kind": "book_kind",
    # book_entry_kind
    "book_entry_kinds": "book_entry_kind",
    "book_operation_kind": "book_entry_kind",
    "book_record_kind": "book_entry_kind",
    # ssc_base_kind
    "ssc_base_kinds": "ssc_base_kind",
    "ssc_period_kind": "ssc_base_kind",
    "ssc_kind": "ssc_base_kind",
}

_VALUE_ALIASES: dict[str, str] = {
    # tax_system
    "general": "general_tax",
    "general_system": "general_tax",
    "simplified_1": "ep_group_1",
    "simplified_2": "ep_group_2",
    "simplified_3": "ep_group_3_5pct",
    "simplified_4": "ep_group_3_3pct",
    # budget_charge_kind
    "military_tax": "military_levy",
    "ssc": "ssc_self",
}

# Прямий доступ як константи
TAX_SYSTEMS = ENUMS["tax_system"]
BUDGET_CHARGE_KINDS = ENUMS["budget_charge_kind"]
RECEIPT_STATUSES = ENUMS["receipt_status"]
REPORTING_REGIMES = ENUMS["reporting_regime"]
REPORT_PERIODICITIES = ENUMS["report_periodicity"]
REPORT_TYPES = ENUMS["report_type"]
REPORT_STATUSES = ENUMS["report_status"]
RECEIPT_KINDS = ENUMS["receipt_kind"]
SUBMISSION_STATUSES = ENUMS["submission_status"]
SIGNATURE_PROVIDERS = ENUMS["signature_provider"]
DPS_ENVIRONMENTS = ENUMS["dps_environment"]
SIGN_LEVELS = ENUMS["sign_level"]
CA_MODES = ENUMS["ca_mode"]
BOOK_KINDS = ENUMS["book_kind"]
BOOK_ENTRY_KINDS = ENUMS["book_entry_kind"]
SSC_BASE_KINDS = ENUMS["ssc_base_kind"]
TAX_PARAMETERS = ENUMS["tax_parameter"]


def _resolve_name(name: str) -> str:
    key = name.lower()
    if key in ENUMS:
        return key
    if key in _NAME_ALIASES:
        return _NAME_ALIASES[key]
    raise KeyError(f"Unknown enumeration '{name}'")


def _get_enum_list(name: str) -> list[tuple[str, str]]:
    resolved = _resolve_name(name)
    return ENUMS[resolved]


def ids(name: str) -> list[str]:
    """Повертає список ідентифікаторів переліку."""
    return [item[0] for item in _get_enum_list(name)]


def options(name: str) -> str:
    """Повертає ідентифікатори через новий рядок для поля Select."""
    return "\n".join(ids(name))


def label(name: str, value: str) -> str:
    """Повертає українську мітку для ідентифікатора переліку."""
    enum_list = _get_enum_list(name)
    val = _VALUE_ALIASES.get(value, value)
    for ident, lbl in enum_list:
        if ident == val or ident == value:
            return lbl
    raise KeyError(f"Unknown value '{value}' for enumeration '{name}'")


def default(name: str) -> str:
    """Повертає значення за замовчуванням для переліку."""
    resolved = _resolve_name(name)
    if resolved in _DEFAULTS:
        return _DEFAULTS[resolved]
    return ENUMS[resolved][0][0]


# Орган подання виду звіту (docs/звітність/види-звітів.md › «Орган подання», T-2284): перелік, значення зберігаються
# як є; префікси коду форми, допустимі для органу (`J`/`F` — ДПС, `S` — Держстат)
# 2026-11-24: 10-ПОІ — до Фонду соцзахисту осіб з інвалідністю, 3-ПН — до центру зайнятості (без XML-форм HiveFirm)
REPORT_RECIPIENTS: tuple[str, ...] = ("ДПС", "Держстат", "Фонд соцзахисту осіб з інвалідністю", "Центр зайнятості", "ТЦК та СП")
DEFAULT_REPORT_RECIPIENT = "ДПС"
RECIPIENT_FORM_PREFIXES: dict[str, tuple[str, ...]] = {
    "ДПС": ("J", "F"),
    "Держстат": ("S",),
    "Фонд соцзахисту осіб з інвалідністю": (),
    "Центр зайнятості": (),
    "ТЦК та СП": (),
}
