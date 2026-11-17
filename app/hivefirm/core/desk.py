# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Розділи інтерфейсу і робочі столи ролей за деревом підсистем (FND-010).

Відповідає специфікації docs/01-підсистеми.md:
- 18 розділів інтерфейсу у визначеному порядку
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

# Зв'язок ролей і доступних розділів з docs/01-підсистеми.md
ROLE_DESKS: dict[str, dict[str, Any]] = {
    "Керівник": {
        "sections": [
            "home", "crm", "sales", "purchases", "inventory",
            "manufacturing", "services", "retail", "money",
            "settlements", "payroll", "assets", "finance",
            "budgeting", "vat", "ledger", "company", "administration",
        ],
        "tiles": [{"section": "home"}],
    },
    "Менеджер з продажу": {
        "sections": ["home", "crm", "sales", "inventory", "money"],
        "tiles": [{"section": "sales"}],
    },
    "Закупівельник": {
        "sections": ["home", "purchases", "inventory"],
        "tiles": [{"section": "purchases"}],
    },
    "Комірник": {
        "sections": ["home", "inventory", "sales", "purchases"],
        "tiles": [{"section": "inventory"}],
    },
    "Касир": {
        "sections": ["home", "retail", "money"],
        "tiles": [{"section": "retail"}],
    },
    "Бухгалтер-обліковець": {
        "sections": ["home", "money", "settlements", "payroll", "assets", "finance", "vat", "ledger"],
        "tiles": [{"section": "ledger"}],
    },
    "Адміністратор": {
        "sections": "*",
        "tiles": [{"section": "company"}],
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
    from hivefirm.core import platform as hf_platform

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
        data.setdefault("label", _object_label(data["target"]) if data.get("target") else "")
    else:
        return
    if not data.get("target"):
        return

    # Перевірка прав читання
    if data.get("functional_option"):
        from hivefirm.company.settings import is_enabled

        if not is_enabled(data["functional_option"]):
            return
    target_dt = data.get("doctype") or data.get("target")
    if target_dt and not _has_read_permission(target_dt, user=user):
        return

    _classify(data)
    # Той самий об'єкт у розділі — одна команда
    if any(d.get("target") == data["target"] and d.get("type") == data["type"] for d in dest_list):
        return
    dest_list.append(data)


get_sections = get_desk_sections


def _home_commands() -> list[dict[str, Any]]:
    """«Головне» не має власних об'єктів: єдина команда відкриває робочий стіл оболонки."""
    return [
        {
            "column": "reps",
            "label": _("Робочий стіл"),
            "type": "page",
            "target": DESKTOP_PAGE,
            "main": True,
            "group": "",
        }
    ]


def _command_sort_key(sec_id: str, cmd: dict[str, Any]) -> tuple[int, int]:
    subs = SUBSECTIONS.get(sec_id) or []
    group = cmd.get("group")
    return (
        COLUMN_ORDER.get(cmd["column"], len(COLUMN_ORDER)),
        subs.index(group) if group in subs else len(subs),
    )


def beeone_sections(user: str | None = None) -> list[dict[str, Any]]:
    """Адаптер до контракту beeone: список розділів {id, label, order, commands}."""
    desk = get_desk_sections(user=user)
    known = {sec_id: (label, (idx + 1) * 10) for idx, (sec_id, label) in enumerate(SECTIONS_DEF)}
    result: list[dict[str, Any]] = []
    for sec_id, items in desk.items():
        label, order = known[sec_id]
        if sec_id == HOME_SECTION:
            commands = _home_commands()
        else:
            commands = [dict(item) for item in items or [] if isinstance(item, dict) and item.get("target")]
            for cmd in commands:
                cmd.setdefault("column", "docs")
            commands.sort(key=lambda cmd: _command_sort_key(sec_id, cmd))
        if not commands:
            continue
        result.append({"id": sec_id, "label": label, "order": order, "commands": commands})
    result.sort(key=lambda s: s["order"])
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
