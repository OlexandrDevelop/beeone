# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Розділи інтерфейсу і робочі столи ролей за деревом підсистем (FND-010).

Відповідає специфікації docs/01-підсистеми.md:
- 18 підсистем (SECTIONS_DEF): ключі DESK модулів і розподіл документації
- 9 розділів інтерфейсу — 8 бізнес-хабів + Налаштування (HUBS, «Навігація» в docs/01)
- Підрозділи кожного розділу
- Ролі користувачів та їхні робочі столи (ROLE_DESKS)
- Агрегація елементів підрозділів з DESK модулів з перевіркою прав доступу (read)
- Створення ролей в базі даних при after_migrate
"""

import sys
from typing import Any

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None

    def _(msg: str) -> str:
        return msg


# 18 розділів інтерфейсу з docs/01-підсистеми.md у порядку дерева
SECTIONS_DEF = [
    ("home", "Головне"),
    ("crm", "CRM"),
    ("sales", "Продажі"),
    ("purchases", "Закупівлі"),
    ("inventory", "Склад"),
    ("manufacturing", "Виробництво"),
    ("services", "Роботи і послуги"),
    ("retail", "Роздріб"),
    ("money", "Гроші"),
    ("settlements", "Взаєморозрахунки"),
    ("payroll", "Зарплата"),
    ("assets", "Майно"),
    ("finance", "Фінанси"),
    ("budgeting", "Бюджетування"),
    ("vat", "ПДВ"),
    ("ledger", "Бухоблік"),
    ("company", "Компанія"),
    ("administration", "Адміністрування"),
]

# Структура підрозділів з docs/01-підсистеми.md
SUBSECTIONS: dict[str, list[str]] = {
    "home": [],
    "crm": [
        "Ліди і воронка",
        "Події і завдання",
        "Розсилки",
    ],
    "sales": [
        "Замовлення покупців",
        "Рахунки на оплату",
        "Відвантаження і акти",
        "Повернення від покупців",
        "Комісія",
        "Доставка",
    ],
    "purchases": [
        "Замовлення постачальникам",
        "Рахунки постачальників",
        "Надходження і додаткові витрати",
        "Повернення постачальникам",
    ],
    "inventory": [
        "Залишки і резерви",
        "Переміщення",
        "Інвентаризація, оприбуткування, списання",
        "Комірки і серійні номери",
    ],
    "manufacturing": [
        "Специфікації",
        "Замовлення на виробництво",
        "Виробництво",
    ],
    "services": [
        "Ресурси і їх завантаження",
        "Облік робочого часу",
        "Відрядні наряди",
    ],
    "retail": [
        "Чеки",
        "Звіти про роздрібні продажі",
        "Робоче місце касира",
    ],
    "money": [
        "Каса",
        "Банк",
        "Платіжні картки",
        "Підзвітні особи",
        "Платіжний календар",
    ],
    "settlements": [
        "Розрахунки з покупцями і постачальниками",
        "Взаємозалік і коригування боргу",
        "Акти звірки",
    ],
    "payroll": [
        "Співробітники і кадрові документи",
        "Табель",
        "Нарахування і виплата",
    ],
    "assets": [
        "Необоротні активи",
        "Амортизація",
    ],
    "finance": [
        "Доходи і витрати",
        "Закриття місяця",
        "Фінансові звіти",
    ],
    "budgeting": [],
    "vat": [
        "Податкові накладні",
        "Розрахунки коригування",
        "Реєстр і звіти з ПДВ",
    ],
    "ledger": [
        "План рахунків",
        "Операції",
        "Закриття періоду",
        "Оборотно-сальдова відомість",
        "Фінансова звітність",
    ],
    "company": [
        "Організації, підрозділи, склади",
        "Каси, банківські рахунки, валюти",
        "Користувачі",
        "Налаштування обліку",
        "Введення початкових залишків",
    ],
    "administration": [
        "Права і профілі доступу",
        "Обмін даними",
        "Сервісні обробки",
    ],
}

# Групи команд поза підрозділами docs/01 і колонки команд за контрактом beeone
REFERENCES_GROUP = "Довідники"
REPORTS_GROUP = "Звіти"
SERVICE_GROUP = "Сервіс"
COLUMN_ORDER = {"docs": 0, "refs": 1, "reps": 2, "svc": 3}
HOME_SECTION = "home"
DESKTOP_PAGE = "beeone-desktop"
HOME_GROUP = "Робочий простір"

# Список 7 стандартних ролей з docs/01-підсистеми.md
ROLES: list[str] = [
    "Керівник",
    "Менеджер з продажу",
    "Закупівельник",
    "Комірник",
    "Касир",
    "Бухгалтер-обліковець",
    "Адміністратор",
]
DEFAULT_ROLES = ROLES
USER_ROLES = ROLES

# 9 розділів інтерфейсу: 8 бізнес-хабів + «Налаштування» (docs/01-підсистеми.md, «Навігація»).
# (id, назва, іконка beeone, [(група, [(назва пункту, ціль)])]). Ціль — DocType, Page або Report;
# тип визначається за метаданими. Ціль, якої немає на сайті, beeone пропускає.
HUBS: list[tuple[str, str, str, list[tuple[str, list[tuple[str, str]]]]]] = [
    # T-2761: «Головне» — кнопка робочого столу, без панелі підпунктів (лише команда робочого столу, _home_command)
    ("dashboard", "Головне", "dashboard", []),
    ("sales", "Продажі та CRM", "sales", [
        ("Робочі місця", [
            ("Робоче місце менеджера", "sales-manager-workplace"),
            ("Робоче місце касира (РМК)", "pos-workplace"),
        ]),
        ("Клієнти та CRM", [
            ("Воронка продажів", "lead-pipeline"),
            ("Ліди та воронка", "Lead"),
            ("Клієнти (Контрагенти)", "counterparty-catalog"),
            ("Події та комунікації", "CRM Event"),
            ("Календар подій і завдань", "event_calendar"),
        ]),
        ("Документи продажу", [
            ("Замовлення покупців", "Customer Order"),
            ("Рахунки на оплату", "Sales Invoice for Payment"),
            ("Видаткові накладні", "Sales Shipment"),
            ("Акти виконаних робіт", "Service Act"),
            ("Повернення від покупців", "Customer Return"),
            ("Звіти комісіонерів", "Commission Agent Report"),
        ]),
        ("Доставка", [
            ("Відправки", "delivery-workplace"),
            ("Експрес-накладні", "Express Waybill"),
            ("Реєстри відправок", "Delivery Registry"),
            ("Післяплата службам доставки", "Delivery Cash On Delivery Report"),
        ]),
        ("Ціни та знижки", [
            ("Встановлення цін", "Price Setting"),
            ("Автоматичні знижки", "Automatic Discount"),
        ]),
        ("Звіти", [
            ("Продажі за період", "Sales Report"),
            ("Валовий прибуток", "Gross Profit Report"),
            ("Аналіз замовлень", "Customer Orders Analysis"),
        ]),
    ]),
    ("supply_chain", "Закупівлі та Склад", "supply_chain", [
        ("Закупівлі", [
            ("Розрахунок потреб та замовлень", "supplier-order-planning"),
            ("Замовлення постачальникам", "Supplier Order"),
            ("Прибуткові накладні", "Purchase Receipt"),
            ("Додаткові витрати на доставку", "Landed Cost"),
            ("Повернення постачальникам", "Supplier Return"),
        ]),
        ("Складські операції", [
            ("Робоче місце працівника складу", "storekeeper-workplace"),
            ("Переміщення товарів", "Stock Transfer"),
            ("Інвентаризація", "Stock Count"),
            ("Списання запасів", "Stock Write-off"),
            ("Оприбуткування надлишків", "Stock Surplus"),
            ("Коригування вартості партій", "Stock Cost Adjustment"),
            ("Уцінка запасів", "Inventory Writedown"),
            ("Резервування товарів", "Stock Reservation"),
        ]),
        ("Каталог та комірки", [
            ("Номенклатура", "item-catalog"),
            ("Комірки", "Storage Bin"),
            ("Серійні номери та партії", "Serial Number"),
        ]),
        ("Звіти", [
            ("Залишки запасів", "Stock Balance Report"),
            ("Залишки товарів: упр. і бух.", "Stock Both Books"),
            ("Аналіз закупівель", "Purchases Report"),
        ]),
    ]),
    ("operations", "Виробництво та Послуги", "operations", [
        ("Виробництво", [
            ("Потреба в матеріалах", "material_requirements"),
            ("Замовлення на виробництво", "Production Order"),
            ("Специфікації (BOM)", "Bill of Materials"),
            ("Випуск продукції", "Production"),
            ("Розподіл матеріалів", "Material Allocation"),
        ]),
        ("Послуги та Наряди", [
            ("Відрядні наряди", "Piecework Order"),
            ("Облік трудовитрат", "Time Sheet Entry"),
            ("Ресурси підприємства", "Enterprise Resource"),
        ]),
        ("Звіти", [
            ("Собівартість випуску", "Production Cost Report"),
            ("Завантаження обладнання", "Resource Load Report"),
        ]),
    ]),
    ("finance_treasury", "Гроші та Розрахунки", "finance_treasury", [
        ("Банк і Каса", [
            ("Клієнт-Банк", "bank_exchange"),
            ("Регулярні платежі", "Recurring Payment"),
            ("Налаштування прогнозу", "Cash Forecast Settings"),
            ("Банківські виписки (Витрати)", "Bank Payment"),
            ("Банківські виписки (Надходження)", "Bank Receipt"),
            ("Прибуткові касові ордери (ПКО)", "Cash Receipt"),
            ("Видаткові касові ордери (ВКО)", "Cash Payment"),
            ("Авансові звіти", "Expense Report"),
        ]),
        ("Взаєморозрахунки", [
            ("Акти звірки", "Reconciliation Act"),
            ("Взаємозалік та коригування", "Debt Offset"),
        ]),
        ("Звіти", [
            ("Платіжний календар", "Payment Calendar Report"),
            ("Рух коштів", "Cash Flow Report"),
            ("Дебіторська заборгованість", "Customer Settlements Report"),
            ("Кредиторська заборгованість", "Supplier Settlements Report"),
            ("Взаєморозрахунки: упр. і бух.", "Settlements Both Books"),
        ]),
    ]),
    ("hr_payroll", "Персонал і Зарплата", "hr_payroll", [
        ("Кадровий облік", [
            ("Співробітники", "Employee"),
            ("Кадрові накази", "Hire Transfer Dismissal"),
            ("Табель обліку часу", "Timesheet"),
        ]),
        ("Розрахунок і виплата", [
            ("Зарплата (розрахунок місяця)", "payroll-workplace"),
            ("Розрахунок авансу", "Payroll Advance"),
            ("Зміна базового місяця індексації", "Indexation Base Change"),
            ("Індекси споживчих цін", "Consumer Price Index"),
            ("Нарахування зарплати", "Payroll Accrual"),
            ("Платіжні відомості", "Payroll Statement"),
        ]),
        ("Звіти", [
            ("Розрахункові листки", "Payslip"),
            ("Зведення нарахувань", "Payroll Summary"),
            ("Розрахунки з персоналом", "Personnel Settlements"),
            ("Аналіз нарахувань і утримань", "Earnings Deductions Analysis"),
            ("Регістр нарахувань і утримань", "Payroll Register"),
            ("Регістр розрахунків з персоналом", "Payroll Settlements"),
        ]),
    ]),
    ("accounting_tax", "Бухоблік і Податки", "accounting_tax", [
        ("ПДВ та ЄРПН", [
            ("Генератор податкових накладних", "tax-invoice-generation"),
            ("Вихідні податкові накладні", "Tax Invoice"),
            ("Вхідні податкові накладні", "Incoming Tax Invoice"),
            ("Розрахунки коригування", "Tax Invoice Adjustment"),
        ]),
        ("Бухгалтерські операції", [
            ("Ручні операції", "Ledger Operation"),
            ("Необоротні активи (ОЗ)", "Fixed Asset"),
            ("Закриття місяця", "Month Closing"),
        ]),
        # one window for all the regulated reporting (user 2026-11-24: «все в одному вікні»)
        ("Звітність та ДПС", [
            ("Регламентована звітність", "regulated-reporting"),
            # T-2580: the package of the tax invoices, adjustments and reports of a period for M.E.Doc
            ("Вивантаження в M.E.Doc", "medoc-export"),
            # «Медова стиковка» of 1С in BeeOne: BeeOne Конектор puts the documents into M.E.Doc
            ("Медове стикування", "medoc-docking"),
        ]),
        ("Регістри та форми", [
            ("ОСВ", "Ledger Trial Balance"),
            ("Картка рахунку", "Ledger Account Card"),
            ("Баланс (Форма №1)", "Balance Sheet F1"),
            ("Звіт про фінрезультати (Форма №2)", "Income Statement F2"),
            ("Експрес-перевірка ведення обліку", "Accounting Express Check"),
        ]),
    ]),
    ("analytics", "Аналітика та Фінанси", "analytics", [
        ("Управлінська звітність", [
            ("Монітор керівника", "manager-dashboard"),
            ("Прибутки та збитки (P&L)", "Profit And Loss"),
            ("Управлінський баланс", "Management Balance Sheet"),
            ("Рух коштів", "Income Expense Cash Report"),
        ]),
        ("Бюджетування", [
            ("Бюджети компанії", "Budget"),
            ("План-факт аналіз", "Budget Vs Actual PnL"),
        ]),
    ]),
    ("settings", "Налаштування", "settings", [
        ("Параметри обліку", [
            ("Облікова політика", "accounting-settings"),
            ("Майстер залишків", "opening-balance-wizard"),
        ]),
        ("Підприємство", [
            ("Організації", "Organization"),
            ("Банківські рахунки", "Bank Account"),
            ("Каси", "Cash Box"),
        ]),
        ("Користувачі", [
            ("Користувачі", "User"),
            ("Налаштування користувачів", "User Default"),
        ]),
        ("Безпека та Сервіс", [
            ("Права та ролі доступу", "Access Profile"),
            ("Групове перепроведення", "batch_reposting"),
            ("Перевірка цілісності обліку", "register_integrity_check"),
            ("Журнал дій користувачів", "Activity Log Report"),
            ("Видалення позначених об'єктів", "delete_marked_items"),
            ("Заміна дублів контрагентів", "duplicate_resolver"),
            ("Журнал заміни дублів", "Duplicate Merge Log"),
            ("Завантаження даних з файлу", "data_import_tool"),
        ]),
        ("Помічник", [
            ("Налаштування помічника", "AI Assistant Settings"),
            ("Журнал помічника", "AI Assistant Log"),
        ]),
    ]),
]

# T-2938: один DocType «Структурна одиниця» відкривається трьома пунктами, кожен із закріпленим відбором за видом
# (route_options команди): список і форма показують назву свого виду. Пункт стоїть у групі свого хаба.
# (хаб, група, назва пункту, ціль, відбір, можливість, на яку підпорядковано пункт)
FILTERED_ITEMS: list[tuple[str, str, str, str, dict[str, str], str | None]] = [
    ("supply_chain", "Каталог та комірки", "Склади", "Business Unit", {"unit_type": "warehouse"}, None),
    ("sales", REFERENCES_GROUP, "Магазини", "Business Unit", {"unit_type": "retail_store"}, "use_retail"),
    ("settings", "Підприємство", "Підрозділи", "Business Unit", {"unit_type": "department"}, None),
]

# Підсистема (ключ DESK модуля, SECTIONS_DEF) -> розділ інтерфейсу. Об'єкти підсистеми, яких немає
# в явному переліку HUBS, показуються в хабі підсистеми у групі свого підрозділу docs/01.
SUBSYSTEM_HUB: dict[str, str] = {
    "home": "dashboard",
    "crm": "sales",
    "sales": "sales",
    "retail": "sales",
    "purchases": "supply_chain",
    "inventory": "supply_chain",
    "manufacturing": "operations",
    "services": "operations",
    "money": "finance_treasury",
    "settlements": "finance_treasury",
    "payroll": "hr_payroll",
    "assets": "accounting_tax",
    "vat": "accounting_tax",
    "ledger": "accounting_tax",
    "finance": "analytics",
    "budgeting": "analytics",
    "company": "settings",
    "administration": "settings",
}

# Зв'язок ролей і розділів інтерфейсу (хабів HUBS) з docs/01-підсистеми.md, «Навігація»
ROLE_DESKS: dict[str, dict[str, Any]] = {
    "Керівник": {
        "sections": [hub[0] for hub in HUBS],
        # «Головне» не має панелі (T-2761): плитка керівника відкриває розділ з «Монітором керівника»
        "tiles": [{"section": "analytics"}],
    },
    "Менеджер з продажу": {
        "sections": ["dashboard", "sales", "supply_chain", "finance_treasury"],
        "tiles": [{"section": "sales"}],
    },
    "Закупівельник": {
        "sections": ["dashboard", "supply_chain"],
        "tiles": [{"section": "supply_chain"}],
    },
    "Комірник": {
        "sections": ["dashboard", "supply_chain", "sales"],
        "tiles": [{"section": "supply_chain"}],
    },
    "Касир": {
        "sections": ["dashboard", "sales", "finance_treasury"],
        "tiles": [{"section": "sales"}],
    },
    "Бухгалтер-обліковець": {
        "sections": ["dashboard", "finance_treasury", "hr_payroll", "accounting_tax", "analytics"],
        "tiles": [{"section": "accounting_tax"}],
    },
    "Адміністратор": {
        "sections": "*",
        "tiles": [{"section": "settings"}],
    },
}

# SECTIONS словник/список
SECTIONS: list[dict[str, Any]] = [
    {
        "id": sec_id,
        "label": _(sec_label),
        "order": (idx + 1) * 10,
        "subsections": SUBSECTIONS.get(sec_id, []),
        "commands": [],
        "items": [],
    }
    for idx, (sec_id, sec_label) in enumerate(SECTIONS_DEF)
]


def get_sections_list() -> list[dict[str, Any]]:
    """Повертає базову структуру розділів."""
    return [dict(s) for s in SECTIONS]


def _get_frappe():
    """Динамічно отримує frappe (включаючи мок в sys.modules)."""
    return sys.modules.get("frappe", frappe)


def _has_read_permission(doctype: str, user: str | None = None) -> bool:
    """Перевірка права читання для DocType."""
    if not doctype:
        return True
    f = _get_frappe()
    if f and hasattr(f, "has_permission"):
        try:
            return bool(f.has_permission(doctype, ptype="read", user=user))
        except Exception:
            return True
    return True


def get_desk_sections(user: str | None = None) -> dict[str, list[dict[str, Any]]]:
    """Агрегує елементи підрозділів з DESK модулів з перевіркою прав доступу.

    Повертає словник {section_id: [items]}, де кожен item має target/doctype,
    column, group/subsection тощо.
    """
    from beeone_app.core import platform as hf_platform

    modules = hf_platform._get_platform_modules() if hasattr(hf_platform, "_get_platform_modules") else []

    # Ініціалізуємо всі 18 розділів у правильному порядку
    sections: dict[str, list[dict[str, Any]]] = {sec_id: [] for sec_id, _ in SECTIONS_DEF}

    for mod in modules:
        mod_desk = getattr(mod, "DESK", None)
        if not isinstance(mod_desk, dict):
            continue

        for sec_name, sec_items in mod_desk.items():
            if sec_name not in sections:
                # Ключ DESK поза SECTIONS_DEF — дефект модуля, а не новий розділ.
                continue

            if isinstance(sec_items, dict):
                # Словник {підрозділ: [елементи]}
                for sub, sub_items in sec_items.items():
                    if isinstance(sub_items, (list, tuple)):
                        for item in sub_items:
                            _process_item(item, sub, sections[sec_name], user)
                    else:
                        _process_item(sub_items, sub, sections[sec_name], user)
            elif isinstance(sec_items, (list, tuple)):
                for item in sec_items:
                    _process_item(item, None, sections[sec_name], user)

    # Розділ «Головне» не має власних об'єктів
    sections[HOME_SECTION] = []

    return sections


def _object_info(target: str) -> tuple[str, bool] | None:
    """(тип команди, чи це документ) за метаданими об'єкта; None, якщо метаданих немає."""
    f = _get_frappe()
    try:
        if f.db.exists("DocType", target):
            meta = f.get_meta(target)
            if meta.issingle:
                return "single", False
            return "doctype", bool(meta.is_submittable)
        if f.db.exists("Report", target):
            return "report", False
        if f.db.exists("Page", target):
            return "page", False
    except Exception:
        pass
    return None


def _object_label(target: str) -> str:
    """Українська назва об'єкта: переклад без контексту, далі переклад у контексті його модуля."""
    label = _(target)
    if label != target:
        return label
    f = _get_frappe()
    try:
        module = f.db.get_value("DocType", target, "module")
    except Exception:
        module = None
    if module:
        return _(target, context=str(module).lower().replace(" ", "_"))
    return label


def _classify(data: dict[str, Any]) -> None:
    """Визначає тип, колонку (docs | refs | reps | svc) і групу команди з метаданих об'єкта.

    Явні `type`, `column`, `group` в елементі DESK мають пріоритет.
    """
    info = _object_info(data["target"])
    if "type" not in data:
        data["type"] = info[0] if info else "doctype"
    if "column" not in data:
        if data["type"] in ("report", "page"):
            data["column"] = "reps"
        elif data["type"] == "single":
            data["column"] = "svc"
        elif info and info[1]:
            data["column"] = "docs"
        else:
            data["column"] = "refs"
    if not data.get("group"):
        data["group"] = {
            "refs": REFERENCES_GROUP,
            "reps": REPORTS_GROUP,
            "svc": SERVICE_GROUP,
        }.get(data["column"], "")
    data["subsection"] = data["group"]


def _process_item(item: Any, default_subsection: str | None, dest_list: list[dict[str, Any]], user: str | None = None):
    """Обробляє окремий desk item та додає до dest_list, якщо користувач має право на читання."""
    if isinstance(item, str):
        doctype = item
        data = {"doctype": doctype, "target": doctype, "label": _object_label(doctype)}
        if default_subsection:
            data["group"] = default_subsection
    elif isinstance(item, dict):
        doctype = item.get("doctype") or item.get("target")
        data = dict(item)
        if doctype and "doctype" not in data:
            data["doctype"] = doctype
        if doctype and "target" not in data:
            data["target"] = doctype
        if not data.get("group") and (data.get("subsection") or default_subsection):
            data["group"] = data.get("subsection") or default_subsection
        label = _object_label(data["target"]) if data.get("target") else ""
        # a page is named by its «doctype» (the title of the page) when the route of the page has no translation
        if data.get("type") == "page" and data.get("doctype") and label == data.get("target"):
            label = _object_label(data["doctype"])
        data.setdefault("label", label)
    else:
        return
    if not data.get("target"):
        return

    # Перевірка прав читання
    options = item_options(data)
    if options:
        from beeone_app.company.settings import is_enabled

        if not any(is_enabled(option) for option in options):
            return
    target_dt = data.get("doctype") or data.get("target")
    if target_dt and not _has_read_permission(target_dt, user=user):
        return

    _classify(data)
    # Той самий об'єкт у розділі — одна команда
    if any(
        d.get("target") == data["target"] and d.get("type") == data["type"] and d.get("route_options") == data.get("route_options")
        for d in dest_list
    ):
        return
    dest_list.append(data)


get_sections = get_desk_sections


# Функціональні можливості (T-2728): один продукт, розділи й об'єкти вмикають «Функціональні можливості» налаштувань.
# Розділ меню, увесь підпорядкований можливості: об'єкти, що стоять у ньому в DESK модулів, сховані, коли її вимкнено.
SECTION_OPTIONS: dict[str, str] = {
    "crm": "use_crm",
    "manufacturing": "use_production",
    "retail": "use_retail",
    "payroll": "use_payroll",
    "assets": "use_fixed_assets",
    "budgeting": "use_budgeting",
    "vat": "use_vat_accounting",
}
# Спільні довідники не ховаються разом з розділом, де стоять у DESK (контрагенти — в CRM, співробітники — в зарплаті):
# ними користуються й інші розділи
SHARED_TARGETS = frozenset(("Counterparty", "counterparty-catalog", "Item", "item-catalog", "Employee", "Contact Person", "Individual"))
# Окремі об'єкти, підпорядковані можливості
ITEM_OPTIONS: dict[str, str] = {
    "Work Order": "use_work_orders",
    "Payment Request": "use_payment_requests",
    "Discount Card": "use_discount_cards",
    "Commission Agent Report": "use_commission_out",
    "Consignor Report": "use_commission_in",
    "Expense Report": "use_advance_holders",
}


def _target_sections() -> dict[str, set]:
    """{ціль об'єкта: розділи DESK, де він стоїть} — для можливостей розділу (кеш на запит)."""
    cache = getattr(frappe.local, "beeone_target_sections", None) if frappe else None
    if cache is not None:
        return cache
    from beeone_app.core import platform as hf_platform

    out: dict[str, set] = {}
    modules = hf_platform._get_platform_modules() if hasattr(hf_platform, "_get_platform_modules") else []
    for mod in modules:
        for sec_name, sec_items in (getattr(mod, "DESK", None) or {}).items():
            items = [x for v in sec_items.values() for x in (v if isinstance(v, (list, tuple)) else [v])] \
                if isinstance(sec_items, dict) else list(sec_items or [])
            for item in items:
                target = item if isinstance(item, str) else (item.get("target") or item.get("doctype")) if isinstance(item, dict) else None
                if target:
                    out.setdefault(target, set()).add(sec_name)
    if frappe:
        frappe.local.beeone_target_sections = out
    return out


def item_options(data: dict[str, Any]) -> list[str]:
    """Функціональні можливості пункту меню: пункт сховано, коли вимкнено всі. Власна можливість пункту чи об'єкта —
    одна; інакше — можливості розділів, де об'єкт стоїть, якщо всі ці розділи підпорядковані можливостям (спільний
    довідник, що стоїть і в розділі без можливості, не ховається)."""
    target = data.get("target")
    own = data.get("functional_option") or TARGET_OPTIONS.get(target) or ITEM_OPTIONS.get(target)
    if own:
        return [own]
    if target in SHARED_TARGETS:
        return []
    sections = _target_sections().get(target) or set()
    if sections and all(sec in SECTION_OPTIONS for sec in sections):
        return sorted({SECTION_OPTIONS[sec] for sec in sections})
    return []


# Пункти хабів, що належать до вимкненої функціональної опції, в меню не показуються (UI-003: вони падають при відкритті)
TARGET_OPTIONS: dict[str, str] = {
    "pos-workplace": "use_retail",
    # T-2803: робоче місце над лідами — частина розділу CRM
    "lead-pipeline": "use_crm",
    "bank_exchange": "use_bank_exchange",
    "Income Expense Cash Report": "use_cash_basis_reporting",
}


def _hub_commands(hub_id: str, groups, desk: dict[str, list[dict[str, Any]]], listed: set, user: str | None) -> list[dict[str, Any]]:
    """Команди хаба: спершу пункти з HUBS у заданому порядку груп, далі решта об'єктів його підсистем."""
    commands: list[dict[str, Any]] = []
    group_order: list[str] = []
    for group, entries in groups:
        group_order.append(group)
        for label, target in entries:
            item = {"target": target, "label": label, "group": group}
            if target in TARGET_OPTIONS:
                item["functional_option"] = TARGET_OPTIONS[target]
            _process_item(item, None, commands, user)
    for item_hub, group, label, target, route_options, option in FILTERED_ITEMS:
        if item_hub != hub_id:
            continue
        if group not in group_order:
            group_order.append(group)
        item = {"target": target, "label": label, "group": group, "route_options": dict(route_options)}
        if option:
            item["functional_option"] = option
        _process_item(item, None, commands, user)
    # сторінка (робоче місце, обробка), названа в групі хаба, стоїть у колонці своєї групи, а не серед звітів:
    # «Регламентована звітність» поруч із «Регламентованими звітами» (на телефоні колонки йдуть одна під одною)
    for group in group_order:
        members = [c for c in commands if c.get("group") == group]
        columns = {c["column"] for c in members if c.get("type") != "page"}
        column = next((k for k in ("docs", "refs", "reps", "svc") if k in columns), "docs")
        for cmd in members:
            if cmd.get("type") == "page" and not cmd.get("main"):
                # каталог (сторінка замість списку довідника) — завжди серед довідників, навіть коли решту групи
                # сховано функціональною можливістю
                cmd["column"] = "refs" if cmd["target"] in set(REPLACED_BY_PAGE.values()) else column
    # «Головне» — лише робочий стіл оболонки: оболонка показує такий розділ кнопкою робочого столу, без панелі
    if hub_id == "dashboard":
        group_order.insert(0, HOME_GROUP)
        commands.insert(0, {**_home_command(), "group": HOME_GROUP})
    for sec_id, items in desk.items():
        if SUBSYSTEM_HUB.get(sec_id) != hub_id:
            continue
        for item in items or []:
            if not isinstance(item, dict) or not item.get("target"):
                continue
            if (item["type"], item["target"]) in listed:
                continue
            cmd = dict(item)
            cmd.setdefault("column", "docs")
            if cmd["group"] not in group_order:
                group_order.append(cmd["group"])
            commands.append(cmd)
    commands.sort(key=lambda c: (COLUMN_ORDER.get(c["column"], len(COLUMN_ORDER)), group_order.index(c["group"])))
    return commands


# Режим ФОП (docs/фоп/режим-фоп.md §5): 6 розділів замість HUBS, коли ввімкнено use_fop_mode.
# Сторінки fop-* з'являться в наступних задачах; ціль, якої немає на сайті, меню пропускає.
FOP_HUBS: list[tuple[str, str, str, list[tuple[str, list[tuple[str, str]]]]]] = [
    ("dashboard", "Мій ФОП", "dashboard", []),
    ("fop-income", "Доходи", "coins", [
        ("Доходи", [
            ("Доходи", "fop-income"),
            ("Книга обліку доходів", "Income Book"),
            ("Обмін з банком", "bank_exchange"),
            ("Надходження на рахунок", "Bank Receipt"),
            ("Надходження в касу", "Cash Receipt"),
        ]),
    ]),
    ("fop-invoices", "Рахунки й акти", "receipt", [
        ("Рахунки й акти", [
            ("Рахунок або акт", "fop-invoice"),
            ("Рахунки на оплату", "Sales Invoice for Payment"),
            ("Акти виконаних робіт", "Service Act"),
            ("Клієнти", "counterparty-catalog"),
            ("Послуги", "item-catalog"),
        ]),
    ]),
    ("fop-taxes", "Податки", "percent", [
        ("Податки", [
            ("Податки до сплати", "fop-taxes"),
            ("Розрахунок ЄСВ за себе", "SSC Self Calculation"),
            ("Розрахунки з бюджетом", "Budget Settlements Report"),
        ]),
    ]),
    ("fop-reports", "Звіти", "clipboard", [
        ("Звіти", [
            ("Звіти ФОП", "fop-reports"),
            ("Регламентовані звіти", "Regulated Report"),
            ("Календар звітності", "Reporting Calendar"),
            ("Декларація платника ЄП", "EP FOP Return"),
        ]),
    ]),
    ("settings", "Налаштування", "settings", [
        ("Налаштування", [
            ("Налаштування", "fop-settings"),
            ("Банк", "fop-bank"),
            ("Сповіщення", "fop-notifications"),
        ]),
    ]),
]


# об'єкти, які в меню відкриває сторінка: «Номенклатура» і «Контрагенти» — каталоги замість списків Item і Counterparty
REPLACED_BY_PAGE = {("doctype", "Item"): "item-catalog", ("doctype", "Counterparty"): "counterparty-catalog"}


def _listed_targets() -> set[tuple[str, str]]:
    """Явні пункти всіх хабів як (тип, ціль): такий об'єкт показується тільки там, де його назвали."""
    out = set(REPLACED_BY_PAGE)
    # «Структурна одиниця» названа трьома пунктами з відбором: решту пунктів об'єкта підсистема не додає
    out.update(("doctype", target) for _hub, _group, _label, target, _options, _option in FILTERED_ITEMS)
    for _hub_id, _label, _icon, groups in HUBS:
        for _group, entries in groups:
            for _label_, target in entries:
                data: dict[str, Any] = {"target": target}
                _classify(data)
                out.add((data["type"], target))
    return out


def _home_command() -> dict[str, Any]:
    """«Головне» не має власних об'єктів: основна команда відкриває робочий стіл оболонки."""
    return {"column": "reps", "label": _("Робочий стіл"), "type": "page", "target": DESKTOP_PAGE, "main": True}


def beeone_sections(user: str | None = None) -> list[dict[str, Any]]:
    """Адаптер до контракту beeone: 9 розділів інтерфейсу (HUBS) {id, label, icon, order, commands}."""
    from beeone_app.company.fop_mode import is_fop_mode

    fop = is_fop_mode()
    # у режимі ФОП розділи — лише явні пункти FOP_HUBS, без решти об'єктів підсистем
    desk = {} if fop else get_desk_sections(user=user)
    listed = _listed_targets()
    result: list[dict[str, Any]] = []
    for idx, (hub_id, label, icon, groups) in enumerate(FOP_HUBS if fop else HUBS):
        commands = _hub_commands(hub_id, groups, desk, listed, user)
        if not commands:
            continue
        result.append({"id": hub_id, "label": label, "icon": icon, "order": (idx + 1) * 10, "commands": commands})
    return result


def ensure_roles():
    """Створює ролі з docs/01-підсистеми.md при after_migrate, якщо їх немає."""
    f = _get_frappe()
    if not f:
        return

    for role_name in ROLES:
        try:
            if hasattr(f, "db") and f.db and hasattr(f.db, "exists"):
                if not f.db.exists("Role", role_name):
                    doc = f.get_doc({
                        "doctype": "Role",
                        "role_name": role_name,
                        "desk_access": 1,
                    })
                    if hasattr(doc, "insert"):
                        doc.insert(ignore_permissions=True)
            elif hasattr(f, "get_doc"):
                doc = f.get_doc({
                    "doctype": "Role",
                    "role_name": role_name,
                    "desk_access": 1,
                })
                if hasattr(doc, "insert"):
                    doc.insert(ignore_permissions=True)
        except Exception:
            pass


sync_roles = ensure_roles
create_roles = ensure_roles
after_migrate = ensure_roles
