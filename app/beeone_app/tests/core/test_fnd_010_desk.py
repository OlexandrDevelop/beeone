# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import importlib
import sys
import types
import unittest
from contextlib import nullcontext
from unittest.mock import MagicMock, patch

try:
    import frappe
    from frappe.tests import IntegrationTestCase
except (ImportError, ModuleNotFoundError):
    class IntegrationTestCase(unittest.TestCase):
        pass
    frappe = None

try:
    from beeone_app.core import desk
except (ImportError, ModuleNotFoundError):
    desk = None

try:
    from beeone_app.core import platform
except (ImportError, ModuleNotFoundError):
    platform = None


EXPECTED_SECTIONS_ORDER = [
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

SECTION_ID_ALIASES = {
    "home": ["home", "main"],
    "crm": ["crm"],
    "sales": ["sales"],
    "purchases": ["purchases", "buying"],
    "inventory": ["inventory", "stock"],
    "manufacturing": ["manufacturing", "production"],
    "services": ["services", "services_and_works", "service"],
    "retail": ["retail"],
    "money": ["money"],
    "settlements": ["settlements"],
    "payroll": ["payroll"],
    "assets": ["assets"],
    "finance": ["finance"],
    "budgeting": ["budgeting"],
    "vat": ["vat"],
    "ledger": ["ledger", "accounting"],
    "company": ["company"],
    "administration": ["administration", "admin"],
}

EXPECTED_SUBSECTIONS = {
    "crm": ["Ліди і воронка", "Події і завдання", "Розсилки"],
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

EXPECTED_ROLES = [
    "Керівник",
    "Менеджер з продажу",
    "Закупівельник",
    "Комірник",
    "Касир",
    "Бухгалтер-обліковець",
    "Адміністратор",
]


class TestFnd010Desk(IntegrationTestCase):
    """Червоні тести для FND-010: Розділи інтерфейсу і робочі столи ролей за деревом підсистем."""

    def _require_desk(self):
        if desk is None:
            raise NotImplementedError("beeone_app.core.desk is not implemented yet")
        return desk

    def _get_desk_attr(self, *names):
        d = self._require_desk()
        for name in names:
            if hasattr(d, name):
                return getattr(d, name)
        raise NotImplementedError(
            f"None of attributes {names} is implemented in beeone_app.core.desk"
        )

    def test_sections_order(self):
        """test_sections_order — порядок розділів збігається з деревом 01."""
        d = self._require_desk()

        # Отримуємо розділи з desk.SECTIONS або desk.get_sections() / desk.get_sections_list()
        sections = None
        if hasattr(d, "SECTIONS"):
            sections = d.SECTIONS
        elif hasattr(d, "get_sections_list"):
            sections = d.get_sections_list()
        elif hasattr(d, "get_sections"):
            sections = d.get_sections()
        elif platform and hasattr(platform, "get_desk_sections"):
            sections = platform.get_desk_sections()

        if sections is None:
            raise NotImplementedError(
                "Neither desk.SECTIONS nor desk.get_sections() is implemented"
            )

        if isinstance(sections, dict):
            # Якщо словник {sec_id: sec_info}
            actual_section_ids = list(sections.keys())
            sections_list = list(sections.values())
        elif isinstance(sections, list):
            # Якщо список [{"id": "sales", ...}, ...] або [(id, label), ...]
            actual_section_ids = [
                s.get("id") if isinstance(s, dict) else s[0] for s in sections
            ]
            sections_list = sections
        else:
            self.fail(f"Unexpected type for sections: {type(sections)}")

        # 1. Кількість розділів — рівно 18 з дерева 01
        self.assertEqual(
            len(actual_section_ids),
            len(EXPECTED_SECTIONS_ORDER),
            f"Expected {len(EXPECTED_SECTIONS_ORDER)} sections, but got {len(actual_section_ids)}: {actual_section_ids}",
        )

        # 2. Порядок розділів відповідає дереву 01
        for idx, (expected_key, expected_title_ua) in enumerate(EXPECTED_SECTIONS_ORDER):
            actual_id = actual_section_ids[idx]
            allowed_aliases = SECTION_ID_ALIASES.get(expected_key, [expected_key])
            self.assertIn(
                actual_id,
                allowed_aliases,
                f"Section at index {idx} should be one of {allowed_aliases} ('{expected_title_ua}'), got '{actual_id}'",
            )

        # 3. Розділ «Головне» — без власних об'єктів (docs/01-підсистеми.md рядок 15)
        home_sec = None
        for s in sections_list:
            sid = s.get("id") if isinstance(s, dict) else (s[0] if isinstance(s, (list, tuple)) else None)
            if sid in SECTION_ID_ALIASES["home"]:
                home_sec = s
                break

        self.assertIsNotNone(home_sec, "Section 'home'/'main' ('Головне') not found")
        if isinstance(home_sec, dict):
            # Перевіряємо відсутність власних об'єктів / команд
            commands = home_sec.get("commands", [])
            subsections = home_sec.get("subsections", [])
            items = home_sec.get("items", [])
            self.assertEqual(
                len(commands),
                0,
                f"Section 'Головне' must not have own commands, found {commands}",
            )
            self.assertEqual(
                len(items),
                0,
                f"Section 'Головне' must not have own items, found {items}",
            )
            self.assertEqual(
                len(subsections),
                0,
                f"Section 'Головне' must not have own subsections, found {subsections}",
            )

        # 4. Перевірка наявності структури підрозділів (subsections)
        subsections_def = getattr(d, "SUBSECTIONS", None)
        if subsections_def is None and isinstance(sections, list):
            # Перевіряємо, чи підрозділи задані всередині розділів
            subsections_def = {}
            for s in sections:
                if isinstance(s, dict) and "id" in s:
                    subsections_def[s["id"]] = s.get("subsections", [])

        if subsections_def:
            # CRM має 3 підрозділи
            crm_subs = subsections_def.get("crm", [])
            self.assertGreaterEqual(
                len(crm_subs),
                3,
                "CRM must have at least 3 subsections ('Ліди і воронка', 'Події і завдання', 'Розсилки')",
            )
            # Sales має 5 підрозділів
            sales_subs = subsections_def.get("sales", [])
            self.assertGreaterEqual(
                len(sales_subs),
                5,
                "Sales must have at least 5 subsections",
            )

    def test_roles_created(self):
        """test_roles_created — усі ролі з 01 існують."""
        d = self._require_desk()

        # 1. Перевірка наявності константи / списку ролей у desk.py
        roles = None
        for attr_name in ("ROLES", "DEFAULT_ROLES", "USER_ROLES"):
            if hasattr(d, attr_name):
                roles = getattr(d, attr_name)
                break

        if roles is None and hasattr(d, "ROLE_DESKS"):
            roles = list(d.ROLE_DESKS.keys())

        if roles is None and platform and hasattr(platform, "get_role_desks"):
            roles = list(platform.get_role_desks().keys())

        if roles is None:
            raise NotImplementedError(
                "Neither desk.ROLES nor desk.ROLE_DESKS is implemented"
            )

        for expected_role in EXPECTED_ROLES:
            self.assertIn(
                expected_role,
                roles,
                f"Role '{expected_role}' from docs/01-підсистеми.md not found in {roles}",
            )

        # 2. Перевірка зв'язку ролей і розділів (ROLE_DESKS)
        role_desks = getattr(
            d, "ROLE_DESKS", None
        ) or (platform and hasattr(platform, "get_role_desks") and platform.get_role_desks())

        self.assertIsNotNone(role_desks, "ROLE_DESKS mapping not found in desk or platform")

        # Перевірка специфічних розділів для ключових ролей згідно з таблицею 01:
        # Менеджер з продажу -> хаби «Продажі та CRM», «Закупівлі та Склад» (перегляд), «Гроші та Розрахунки»
        sales_mgr = role_desks.get("Менеджер з продажу")
        self.assertIsNotNone(sales_mgr, "Role 'Менеджер з продажу' missing from ROLE_DESKS")
        sales_mgr_sections = sales_mgr.get("sections") if isinstance(sales_mgr, dict) else sales_mgr
        if isinstance(sales_mgr_sections, (tuple, list)):
            self.assertEqual(
                list(sales_mgr_sections),
                ["dashboard", "sales", "supply_chain", "finance_treasury"],
                f"'Менеджер з продажу' must have the hubs of docs/01 «Навігація», got {sales_mgr_sections}",
            )

        # Закупівельник -> хаб «Закупівлі та Склад»
        purchaser = role_desks.get("Закупівельник")
        self.assertIsNotNone(purchaser, "Role 'Закупівельник' missing from ROLE_DESKS")
        purchaser_sections = purchaser.get("sections") if isinstance(purchaser, dict) else purchaser
        if isinstance(purchaser_sections, (tuple, list)):
            self.assertEqual(
                list(purchaser_sections),
                ["dashboard", "supply_chain"],
                f"'Закупівельник' must have the hubs of docs/01 «Навігація», got {purchaser_sections}",
            )

        # 3. Перевірка створення ролей через ensure_roles / after_migrate
        ensure_roles_fn = None
        for fn_name in ("ensure_roles", "sync_roles", "create_roles"):
            if hasattr(d, fn_name):
                ensure_roles_fn = getattr(d, fn_name)
                break

        if ensure_roles_fn is None:
            if hasattr(d, "after_migrate"):
                ensure_roles_fn = getattr(d, "after_migrate")
            elif platform and hasattr(platform, "after_migrate"):
                ensure_roles_fn = getattr(platform, "after_migrate")

        if ensure_roles_fn is None:
            raise NotImplementedError(
                "Role creation function (ensure_roles or after_migrate) not implemented"
            )

        # Викликаємо функцію створення ролей
        if frappe and hasattr(frappe, "db") and frappe.db:
            ensure_roles_fn()
            for r in EXPECTED_ROLES:
                self.assertTrue(
                    frappe.db.exists("Role", r),
                    f"Role '{r}' was not created in Frappe DB by after_migrate",
                )
        else:
            # Якщо запускається без живої БД, перевіряємо через mock frappe
            mock_frappe = MagicMock()
            mock_frappe.db.exists.return_value = False
            with patch.dict(sys.modules, {"frappe": mock_frappe}):
                ensure_roles_fn()
                created_roles = [
                    call.kwargs.get("role_name") or call.args[0]
                    for call in mock_frappe.get_doc.call_args_list
                    if call.args and call.args[0] == "Role" or isinstance(call.args[0], dict) and call.args[0].get("doctype") == "Role"
                ] or [
                    call.args[0].get("role_name")
                    for call in mock_frappe.get_doc.call_args_list
                    if call.args and isinstance(call.args[0], dict) and call.args[0].get("doctype") == "Role"
                ]
                # Переконуємося, що frappe викликано для ролей
                self.assertTrue(
                    mock_frappe.get_doc.called or mock_frappe.db.insert.called or mock_frappe.db.exists.called,
                    "ensure_roles must query/create Role documents via frappe API",
                )

    def test_desk_item_from_module(self):
        """test_desk_item_from_module — DocType з DESK модуля є в своєму підрозділі."""
        d = self._require_desk()

        get_sections_fn = getattr(
            d, "get_desk_sections", getattr(d, "get_sections", None)
        )
        if get_sections_fn is None and platform:
            get_sections_fn = getattr(
                platform, "get_desk_sections", getattr(platform, "get_sections", None)
            )

        if get_sections_fn is None:
            raise NotImplementedError("get_desk_sections function is not implemented")

        test_doctype = "Test FND010 Customer Order"
        mock_module = types.ModuleType("beeone_app.sales.platform")
        mock_module.DESK = {
            "sales": [
                {
                    "doctype": test_doctype,
                    "subsection": "Замовлення покупців",
                    "column": "docs",
                }
            ]
        }

        # Також підтримуємо спрощений формат списку: {"sales": [test_doctype]}
        with patch.dict(sys.modules, {"beeone_app.sales.platform": mock_module}):
            sections = get_sections_fn()

            found = False
            if isinstance(sections, dict):
                sales_sec = sections.get("sales", [])
                if isinstance(sales_sec, list):
                    for item in sales_sec:
                        target = item.get("target") or item.get("doctype") if isinstance(item, dict) else item
                        if target == test_doctype:
                            found = True
                            break
                elif isinstance(sales_sec, dict):
                    # Може бути словник підрозділів {"Замовлення покупців": [test_doctype]}
                    for sub, sub_items in sales_sec.items():
                        for item in sub_items:
                            target = item.get("target") or item.get("doctype") if isinstance(item, dict) else item
                            if target == test_doctype:
                                found = True
                                break
            elif isinstance(sections, list):
                for sec in sections:
                    sid = sec.get("id") if isinstance(sec, dict) else None
                    if sid == "sales":
                        commands = sec.get("commands", sec.get("items", []))
                        for cmd in commands:
                            target = cmd.get("target") or cmd.get("doctype") if isinstance(cmd, dict) else cmd
                            if target == test_doctype:
                                found = True
                                # Якщо підрозділ задано, перевіряємо group або subsection
                                if isinstance(cmd, dict) and "group" in cmd:
                                    self.assertIn("Замовлення", cmd["group"])
                                break

            self.assertTrue(
                found,
                f"DocType '{test_doctype}' from sales module DESK was not found in sales section: {sections}",
            )

    def test_item_hidden_without_read(self):
        """test_item_hidden_without_read — користувач без права читання не бачить елемента."""
        d = self._require_desk()

        get_sections_fn = getattr(
            d, "get_desk_sections", getattr(d, "get_sections", None)
        )
        if get_sections_fn is None and platform:
            get_sections_fn = getattr(
                platform, "get_desk_sections", getattr(platform, "get_sections", None)
            )

        if get_sections_fn is None:
            raise NotImplementedError("get_desk_sections function is not implemented")

        allowed_doctype = "Test FND010 Allowed Doc"
        secret_doctype = "Test FND010 Secret Doc"

        mock_module = types.ModuleType("beeone_app.purchases.platform")
        mock_module.DESK = {
            "purchases": [
                {"doctype": allowed_doctype, "column": "docs"},
                {"doctype": secret_doctype, "column": "docs"},
            ]
        }

        def mock_has_permission(doctype, ptype="read", user=None, **kwargs):
            if doctype == allowed_doctype:
                return True
            if doctype == secret_doctype:
                return False
            return True

        with patch.dict(sys.modules, {"beeone_app.purchases.platform": mock_module}):
            with patch("frappe.has_permission", side_effect=mock_has_permission) if frappe else nullcontext():
                # Якщо frappe None, мокаємо sys.modules["frappe"]
                if not frappe:
                    fake_frappe = MagicMock()
                    fake_frappe.has_permission = mock_has_permission
                    patcher = patch.dict(sys.modules, {"frappe": fake_frappe})
                    patcher.start()

                try:
                    sections = get_sections_fn(user="test_restricted_user")

                    # Збираємо всі видимі doctype у секції purchases
                    visible_doctypes = []
                    if isinstance(sections, dict):
                        purchases_sec = sections.get("purchases", [])
                        if isinstance(purchases_sec, list):
                            for item in purchases_sec:
                                target = item.get("target") or item.get("doctype") if isinstance(item, dict) else item
                                visible_doctypes.append(target)
                        elif isinstance(purchases_sec, dict):
                            for sub, sub_items in purchases_sec.items():
                                for item in sub_items:
                                    target = item.get("target") or item.get("doctype") if isinstance(item, dict) else item
                                    visible_doctypes.append(target)
                    elif isinstance(sections, list):
                        for sec in sections:
                            sid = sec.get("id") if isinstance(sec, dict) else None
                            if sid in ("purchases", "buying"):
                                commands = sec.get("commands", sec.get("items", []))
                                for cmd in commands:
                                    target = cmd.get("target") or cmd.get("doctype") if isinstance(cmd, dict) else cmd
                                    visible_doctypes.append(target)

                    self.assertIn(
                        allowed_doctype,
                        visible_doctypes,
                        f"Permitted DocType '{allowed_doctype}' should be visible to user, got {visible_doctypes}",
                    )
                    self.assertNotIn(
                        secret_doctype,
                        visible_doctypes,
                        f"DocType '{secret_doctype}' without read permission MUST NOT be visible, but was found in {visible_doctypes}",
                    )
                finally:
                    if not frappe:
                        patcher.stop()
