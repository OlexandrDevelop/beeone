# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""
Contract tests for ZVT-004: Регістр «Параметри податків» — структура періодичного регістру відомостей Tax Parameter.

Source of truth: docs/звітність/регістр-параметри-податків.md (розділи «Структура», «Параметри»,
«Форма запису»). The task text of ZVT-004 differs from the docs (parameter_name/numeric_value/start_date);
by the project rule the docs win, so these tests follow the docs.

Acceptance criteria:
- AC1: DocType Tax Parameter у модулі tax_reporting — періодичний (день) незалежний регістр відомостей.
- AC2: Поля valid_from, parameter (перерахування tax_parameter в enums.py), organization, value (15,4), comment (250).
- AC3: Унікальність (valid_from, parameter, organization), діапазони value, обов'язковість, обмеження перевизначення.
- AC4: Фабрика make_tax_parameter(**values), права доступу та переклади в uk.csv.
- AC5: Усі тести цього файлу проходять (кожен ≤ 20 с).

Not covered here (out of the task): initial 2026 fixtures, the closed-period warning.
"""

import csv
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tax_reporting import enums
from beeone_app.tests.base import BeeOneTestCase

# Identifiers of the enumeration «Параметр податку» as listed in the docs table «Параметри».
PARAMETER_IDS = [
    "min_wage",
    "living_wage",
    "ssc_rate",
    "ssc_max_multiplier",
    "pit_rate",
    "military_levy_rate",
    "military_levy_ep12_share",
    "military_levy_ep3_rate",
    "psp_share",
    "psp_income_multiplier",
    "profit_tax_rate",
    "pit_dividend_rate",  # BUH-232 (T-2313)
    "pit_dividend_rate_other",  # BUH-232 (T-2313)
    "ep1_rate",
    "ep2_rate",
    "ep3_rate_no_vat",
    "ep3_rate_vat",
    "ep1_income_limit",
    "ep2_income_limit",
    "ep3_income_limit",
    "ep_staff_limit",
    "vat_registration_limit",
    "pn_register_days",
    "pn_threshold_no_request",
    "credit_period_days",
    "prro_offline_limit_hours",
    "shift_max_hours",
    "vat_return_quarterly_limit",
    "profit_return_quarterly_threshold",
    "profit_diff_income_threshold",
    "deadline_days",
]

# Docs: «Обмеження вибору» of `value` — % 0–100; суми ≥ 0; дні — ціле 0–366.
PERCENT_PARAMETERS = [
    "ssc_rate",
    "pit_rate",
    "military_levy_rate",
    "military_levy_ep12_share",
    "military_levy_ep3_rate",
    "psp_share",
    "profit_tax_rate",
    "pit_dividend_rate",
    "pit_dividend_rate_other",
    "ep1_rate",
    "ep2_rate",
    "ep3_rate_no_vat",
    "ep3_rate_vat",
]
DAY_PARAMETERS = ["pn_register_days", "credit_period_days", "deadline_days"]
AMOUNT_PARAMETERS = [
    "min_wage",
    "living_wage",
    "ep1_income_limit",
    "ep2_income_limit",
    "ep3_income_limit",
    "vat_registration_limit",
    "pn_threshold_no_request",
    "vat_return_quarterly_limit",
    "profit_return_quarterly_threshold",
    "profit_diff_income_threshold",
]
# Docs: перевизначення для організації дозволено лише для цих параметрів.
ORG_OVERRIDE_PARAMETERS = ["deadline_days", "pn_register_days", "ssc_rate", "ep1_rate", "ep2_rate"]
NATIONWIDE_PARAMETERS = ["min_wage", "living_wage", "pit_rate", "profit_tax_rate", "vat_registration_limit"]


def _make_tax_parameter(**values):
    """Forward to make_tax_parameter in factories/tax_reporting.py."""
    try:
        from beeone_app.tests.factories.tax_reporting import make_tax_parameter as factory
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError("Factory make_tax_parameter is not implemented") from exc
    return factory(**values)


class TestZvt004TaxParameterStructure(BeeOneTestCase):
    """Contract tests for the periodic information register Tax Parameter (ZVT-004)."""

    # ----------------------------------------------------------------- helpers
    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _load_doctype(self) -> dict:
        path = self._app_root() / "tax_reporting" / "doctype" / "tax_parameter" / "tax_parameter.json"
        if not path.is_file():
            self.fail(f"DocType 'Tax Parameter' JSON file is missing: {path}")
        with path.open(encoding="utf-8") as f:
            return json.load(f)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._load_doctype().get("fields", []) if f.get("fieldname")}

    def _uk(self) -> dict:
        path = self._app_root() / "tax_reporting" / "translations" / "uk.csv"
        self.assertTrue(path.is_file(), "tax_reporting/translations/uk.csv is missing")
        result = {}
        with path.open(encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) >= 2 and row[0].strip():
                    result.setdefault(row[0].strip(), row[1].strip())
        return result

    def _assert_registered(self):
        if not frappe.db.exists("DocType", "Tax Parameter"):
            self.fail("DocType 'Tax Parameter' is not registered in the database")

    def _org(self):
        from beeone_app.tests.factories.company import make_organization

        return make_organization().name

    def _values(self, **overrides):
        values = {
            "doctype": "Tax Parameter",
            # the documented 2026 values are seeded on 01.01.2026 (company/tax_parameters.py, T-2597): another date
            "valid_from": "2031-01-01",
            "parameter": "min_wage",
            "value": 8647,
        }
        values.update(overrides)
        return values

    def _insert(self, **overrides):
        self._assert_registered()
        return frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)

    def _invalid(self, **overrides):
        self._assert_registered()
        with self.assertRaises(frappe.ValidationError) as ctx:
            frappe.get_doc(self._values(**overrides)).insert(ignore_permissions=True)
        return str(ctx.exception)

    # ------------------------------------------------------------------- AC1
    def test_register_kind_periodic(self):
        """AC1: Information: Periodic, ведучий період valid_from, незалежний, без підсумків; виміри/ресурси/реквізит."""
        self._assert_registered()
        if not frappe.db.exists("Register", "Tax Parameter"):
            self.fail("Register 'Tax Parameter' is not registered in the platform Register table")
        reg = frappe.get_doc("Register", "Tax Parameter")
        self.assertEqual(reg.register_kind, "Information: Periodic")
        self.assertEqual(reg.date_field, "valid_from")
        self.assertIn(reg.registrar_field, (None, False, ""), "Tax Parameter is independent: no registrar")
        self.assertIn(reg.totals, (None, False, "", "None"))

        roles = {f.fieldname: f for f in reg.fields}
        for dim in ("parameter", "organization"):
            self.assertIn(dim, roles)
            self.assertEqual(roles[dim].role, "Dimension", f"{dim} must be a Dimension")
        self.assertTrue(bool(roles["organization"].restrict_rows), "organization carries RLS (restrict_rows=1)")
        self.assertEqual(roles["value"].role, "Resource")
        self.assertEqual(roles["comment"].role, "Attribute")

        data = self._load_doctype()
        self.assertEqual(data.get("name"), "Tax Parameter")
        self.assertEqual(str(data.get("module", "")).strip().lower().replace(" ", "_"), "tax_reporting")
        for flag in ("issingle", "istable", "is_submittable"):
            self.assertEqual(data.get(flag, 0), 0, flag)

    # ------------------------------------------------------------------- AC2
    def test_doctype_fields(self):
        """AC2: типи, обов'язковість, довжини й точність полів за розділом «Структура»."""
        fields = self._fields()
        self.assertEqual(fields["valid_from"]["fieldtype"], "Date")
        self.assertTrue(fields["valid_from"].get("reqd"))
        self.assertEqual(fields["parameter"]["fieldtype"], "Select")
        self.assertTrue(fields["parameter"].get("reqd"))
        self.assertEqual(fields["organization"]["fieldtype"], "Link")
        self.assertEqual(fields["organization"].get("options"), "Organization")
        self.assertFalse(fields["organization"].get("reqd"), "organization is optional (empty = for all)")
        self.assertEqual(fields["value"]["fieldtype"], "Float")
        self.assertTrue(fields["value"].get("reqd"))
        self.assertEqual(str(fields["value"].get("precision")), "4", "value is Число(15,4)")
        self.assertIn(fields["comment"]["fieldtype"], ("Data", "Small Text"))
        self.assertEqual(int(fields["comment"].get("length") or 0), 250)
        self.assertFalse(fields["comment"].get("reqd"))
        for legacy in ("parameter_name", "numeric_value", "start_date"):
            self.assertNotIn(legacy, fields, f"'{legacy}' is a task-text name that contradicts the docs")

    def test_parameter_enum(self):
        """AC2: перерахування tax_parameter в enums.py містить усі 31 ідентифікатор з docs; Select бере їх з нього."""
        self.assertIn("tax_parameter", enums.ENUMS, "enumeration 'tax_parameter' is missing in enums.py")
        # the set of the docs table; the dividend rates of T-2313 stand after military_levy_rate in enums.py
        self.assertEqual(sorted(enums.ids("tax_parameter")), sorted(PARAMETER_IDS))
        self.assertEqual(len(enums.ids("tax_parameter")), 31)
        self.assertEqual(enums.options("tax_parameter"), "\n".join(enums.ids("tax_parameter")))
        for ident in PARAMETER_IDS:
            self.assertTrue(enums.label("tax_parameter", ident).strip(), f"label for {ident}")
        self.assertEqual(enums.label("tax_parameter", "min_wage"), "Мінімальна заробітна плата")
        self.assertEqual(enums.label("tax_parameter", "ssc_rate"), "Ставка ЄСВ")
        # previously existing enumerations stay intact
        self.assertEqual(enums.ids("tax_system")[0], "general_tax")
        options = [o.strip() for o in (self._fields()["parameter"].get("options") or "").splitlines() if o.strip()]
        self.assertEqual(options, enums.ids("tax_parameter"))

    def test_parameter_rejects_unknown_value(self):
        """AC2: ідентифікатор поза перерахуванням не зберігається."""
        self._invalid(parameter="min_salary")  # name used by the task text, not in docs

    def test_mandatory_fields(self):
        """AC3: valid_from, parameter, value обов'язкові; для parameter — повідомлення з docs."""
        message = self._invalid(parameter=None)
        self.assertIn("Не заповнено поле „Параметр“", message)
        self._invalid(valid_from=None)
        self._invalid(value=None)

    # ------------------------------------------------------------------- AC3
    def test_unique_key(self):
        """AC3: (valid_from, parameter, organization) унікальний, у т.ч. для порожньої організації."""
        self._insert()
        message = self._invalid()
        self.assertIn("Для параметра", message)
        self.assertIn("значення вже задано", message)

        # same key with another value / comment is still a duplicate
        self._invalid(value=9000, comment="інше")

        # positive: other date, other parameter, same date
        self._insert(valid_from="2032-01-01", value=9000)
        self._insert(parameter="living_wage", value=3328)
        self._insert(parameter="ssc_rate", value=22)

    def test_unique_key_with_organization(self):
        """AC3: ключ включає організацію: загальний запис і запис організації співіснують, дубль організації — ні."""
        org, other_org = self._org(), self._org()
        self._insert(parameter="ssc_rate", value=22)
        self._insert(parameter="ssc_rate", value=5, organization=org, comment="пільговий тариф")
        self._insert(parameter="ssc_rate", value=8, organization=other_org)
        message = self._invalid(parameter="ssc_rate", value=6, organization=org)
        self.assertIn("значення вже задано", message)

    def test_organization_override_restricted(self):
        """AC3: перевизначення для організації лише для deadline_days, pn_register_days, ssc_rate, ep1_rate, ep2_rate (T-2886)."""
        org = self._org()
        values = {"deadline_days": 30, "pn_register_days": 10, "ssc_rate": 8, "ep1_rate": 5, "ep2_rate": 15}
        for parameter in ORG_OVERRIDE_PARAMETERS:
            with self.subTest(parameter=parameter):
                doc = self._insert(parameter=parameter, value=values[parameter], organization=org)
                self.assertEqual(doc.organization, org)
        for parameter in NATIONWIDE_PARAMETERS:
            with self.subTest(parameter=parameter):
                self._invalid(parameter=parameter, value=10, organization=org)
        # nationwide parameters stay valid with an empty organization
        self._insert(parameter="min_wage", value=8647)

    def test_value_percent_range(self):
        """AC3: % параметри — 0–100 включно; поза межами — «Значення параметра … поза допустимими межами»."""
        for index, parameter in enumerate(PERCENT_PARAMETERS):
            with self.subTest(parameter=parameter):
                year = 2001 + index
                self._insert(parameter=parameter, valid_from=f"{year}-01-01", value=0)
                self._insert(parameter=parameter, valid_from=f"{year}-02-01", value=100)
                self._insert(parameter=parameter, valid_from=f"{year}-03-01", value=22.5)
                for bad in (-0.0001, 100.0001, 150):
                    message = self._invalid(parameter=parameter, valid_from=f"{year}-04-01", value=bad)
                    self.assertIn("поза допустимими межами", message)
                    self.assertIn("Значення параметра", message)

    def test_value_days_range(self):
        """AC3: дні — ціле 0–366."""
        for index, parameter in enumerate(DAY_PARAMETERS):
            with self.subTest(parameter=parameter):
                year = 2001 + index
                for good in (0, 15, 366):
                    self._insert(parameter=parameter, valid_from=f"{year}-0{good % 7 + 1}-01", value=good)
                for bad in (-1, 367, 15.5):
                    message = self._invalid(parameter=parameter, valid_from=f"{year}-12-01", value=bad)
                    self.assertIn("поза допустимими межами", message)

    def test_value_amounts_non_negative(self):
        """AC3: суми ≥ 0, дробова частина зберігається (Число 15,4)."""
        for index, parameter in enumerate(AMOUNT_PARAMETERS):
            with self.subTest(parameter=parameter):
                year = 2001 + index
                self._insert(parameter=parameter, valid_from=f"{year}-01-01", value=0)
                doc = self._insert(parameter=parameter, valid_from=f"{year}-02-01", value=1234.5678)
                self.assertAlmostEqual(
                    float(frappe.db.get_value("Tax Parameter", doc.name, "value")), 1234.5678, places=4
                )
                message = self._invalid(parameter=parameter, valid_from=f"{year}-03-01", value=-1)
                self.assertIn("поза допустимими межами", message)

    def test_multiplier_keeps_four_decimals(self):
        """AC2: psp_income_multiplier = 1,4 зберігається без втрат."""
        doc = self._insert(parameter="psp_income_multiplier", value=1.4)
        self.assertAlmostEqual(float(frappe.db.get_value("Tax Parameter", doc.name, "value")), 1.4, places=4)

    # ------------------------------------------------------------------- AC4
    def test_factory_make_tax_parameter(self):
        """AC4: make_tax_parameter створює збережений запис; без аргументів — валідний і неконфліктний."""
        self._assert_registered()
        first = _make_tax_parameter()
        second = _make_tax_parameter()
        for doc in (first, second):
            self.assertEqual(doc.doctype, "Tax Parameter")
            self.assertTrue(frappe.db.exists("Tax Parameter", doc.name))
            self.assertTrue(doc.valid_from and doc.parameter)
            self.assertIn(doc.parameter, PARAMETER_IDS)
            self.assertIsNotNone(doc.value)
        self.assertNotEqual(first.name, second.name)

        custom = _make_tax_parameter(
            valid_from="2030-01-01", parameter="min_wage", value=9999.5, comment="Закон про Держбюджет"
        )
        self.assertEqual(str(custom.valid_from), "2030-01-01")
        self.assertEqual(custom.parameter, "min_wage")
        self.assertAlmostEqual(float(custom.value), 9999.5, places=4)
        self.assertEqual(custom.comment, "Закон про Держбюджет")

        org = self._org()
        scoped = _make_tax_parameter(parameter="ssc_rate", value=8, organization=org, valid_from="2030-01-01")
        self.assertEqual(scoped.organization, org)

        # the factory goes through the same validation as manual entry
        with self.assertRaises(frappe.ValidationError):
            _make_tax_parameter(parameter="pit_rate", value=101, valid_from="2031-01-01")

    def test_roles_permissions_configuration(self):
        """AC4: у DocType JSON Бухгалтер вводить (read/write/create), без delete; Касир без доступу."""
        perms = {p["role"]: p for p in self._load_doctype().get("permissions", []) if p.get("role")}
        self.assertIn("Бухгалтер", perms)
        for right in ("read", "write", "create"):
            self.assertTrue(perms["Бухгалтер"].get(right), f"Бухгалтер must have {right}")
        self.assertFalse(perms["Бухгалтер"].get("delete"), "records are never edited away: no delete for Бухгалтер")
        admins = [r for r in ("Адміністратор", "System Manager") if r in perms]
        self.assertTrue(admins, "an administrator role must be configured")
        for role in ("Менеджер з продажу", "Комірник", "Касир", "Закупівельник"):
            if role in perms:
                self.assertFalse(perms[role].get("read"), f"{role} must not read tax parameters")
                self.assertFalse(perms[role].get("write"), f"{role} must not write tax parameters")

    def test_role_actions_in_practice(self):
        """AC4: Бухгалтер створює й читає запис; Касир отримує PermissionError."""
        self._assert_registered()
        existing = self._insert(valid_from="2026-05-01", parameter="pit_rate", value=18)
        with self.as_user(["Бухгалтер"]):
            doc = frappe.get_doc(self._values(valid_from="2026-06-01", parameter="pit_rate", value=18))
            doc.insert()
            self.assertTrue(frappe.db.exists("Tax Parameter", doc.name))
            self.assertEqual(frappe.get_doc("Tax Parameter", existing.name).parameter, "pit_rate")
        with self.as_user(["Касир"]):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(self._values(valid_from="2026-07-01", parameter="pit_rate", value=18)).insert()
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc("Tax Parameter", existing.name)

    def test_desk_entry(self):
        """AC4: Tax Parameter додано в DESK підсистеми tax_reporting (чинні записи збережено)."""
        from beeone_app.tests.base import desk_names
        platform = importlib.import_module("beeone_app.tax_reporting.platform")
        for section in ("vat",):
            items = desk_names(platform.DESK.get(section, []))
            self.assertIn("Tax Parameter", items, f"'Tax Parameter' missing in DESK['{section}']")
            self.assertIn("Report Kind", items, f"existing entry 'Report Kind' lost in DESK['{section}']")

    def test_translations(self):
        """AC4: переклади DocType, полів і ідентифікаторів перерахування в tax_reporting/translations/uk.csv."""
        uk = self._uk()
        self.assertTrue(uk.get("Tax Parameter"), "'Tax Parameter' must be translated")
        self.assertTrue(uk.get("Report Kind"), "existing translation 'Report Kind' must be kept")
        labels = {f["label"] for f in self._fields().values() if f.get("label")}
        for needed in ("Valid From", "Parameter", "Organization", "Value", "Comment"):
            self.assertIn(needed, labels, f"field label '{needed}' expected in tax_parameter.json")
        missing = sorted(label for label in labels if not uk.get(label))
        self.assertEqual(missing, [], f"field labels without translation in uk.csv: {missing}")
        wrong = {
            ident: uk.get(ident)
            for ident in PARAMETER_IDS
            if uk.get(ident) != enums.label("tax_parameter", ident)
        }
        self.assertEqual(wrong, {}, "every parameter id must translate to its enums.py label")
        self.assertEqual(uk["general_tax"], "Загальна система оподаткування", "existing rows kept")
