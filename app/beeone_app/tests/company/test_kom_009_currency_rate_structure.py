# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for KOM-009: Currency Rate (independent periodic information register), per docs/компанія/курси-валют.md."""

import csv
import importlib
import json
from pathlib import Path

import frappe
from beeone_app.tests.base import HiveFirmTestCase

DOCTYPE = "Currency Rate"
READ_ROLES = ["Касир", "Комірник", "Менеджер з продажу", "Закупівельник", "Бухгалтер-обліковець", "Керівник", "Адміністратор"]
WRITE_ROLES = ["Бухгалтер-обліковець", "Керівник", "Адміністратор"]
PERM_ERRORS = (frappe.PermissionError, PermissionError)


class TestKom009CurrencyRateStructure(HiveFirmTestCase):
    """Register, field, index, slice, permission, desk, factory and translation contracts of Currency Rate."""

    # ------------------------------------------------------------------ helpers

    def _app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _doctype_json(self) -> dict:
        path = self._app_root() / "company" / "doctype" / "currency_rate" / "currency_rate.json"
        self.assertTrue(path.is_file(), f"DocType 'Currency Rate' JSON file is missing at {path}")
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def _fields(self) -> dict:
        return {f["fieldname"]: f for f in self._doctype_json().get("fields", []) if f.get("fieldname")}

    def _installed(self):
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType Currency Rate is not installed")

    def _factory(self, name):
        try:
            module = importlib.import_module("beeone_app.tests.factories.company")
        except ImportError as exc:
            self.fail(f"beeone_app.tests.factories.company cannot be imported: {exc}")
        fn = getattr(module, name, None)
        self.assertIsNotNone(fn, f"Factory helper {name} is missing")
        return fn

    def _currency(self) -> str:
        return self._factory("make_currency")().name

    def _make_rate(self, **values):
        self._installed()
        return self._factory("make_currency_rate")(**values)

    def _raw_values(self, **overrides):
        """Values for a direct insert; the currency is created before any role switch."""
        self._installed()
        values = {
            "doctype": DOCTYPE,
            "currency": overrides.get("currency") or self._currency(),
            "rate_date": "2026-03-10",
            "rate": 40.0,
            "multiplicity": 1,
            "source": "manual",
        }
        values.update(overrides)
        return values

    def _slice(self, at, **filters):
        from frappe.beeone.registers import slice_last

        kwargs = {"at": at}
        if filters:
            kwargs["filters"] = filters
        return slice_last(DOCTYPE, **kwargs)

    # ------------------------------------------------------------------ register and structure

    def test_register_kind_information_periodic(self):
        """Register: Information: Periodic, день (Date без часу), без реєстратора й підсумків; вимір currency."""
        self._installed()
        self.assertTrue(frappe.db.exists("Register", DOCTYPE), "Register 'Currency Rate' is not registered")
        reg = frappe.get_doc("Register", DOCTYPE)
        self.assertEqual(reg.register_kind, "Information: Periodic")
        self.assertEqual(reg.date_field, "rate_date")
        self.assertFalse(reg.time_field, "periodicity is a day: no time field")
        self.assertFalse(reg.registrar_field, "independent register has no registrar")
        self.assertIn(reg.totals, (None, False, "", "None"), "no totals")

        by_name = {f.fieldname: f for f in reg.fields}
        self.assertEqual(by_name["currency"].role, "Dimension")
        self.assertFalse(bool(by_name["currency"].restrict_rows), "no row restriction by the currency dimension (docs)")
        for name in ("rate", "multiplicity"):
            with self.subTest(resource=name):
                self.assertEqual(by_name[name].role, "Resource")
        for name in ("source", "loaded_at"):
            with self.subTest(attribute=name):
                self.assertEqual(by_name[name].role, "Attribute")

        data = self._doctype_json()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module")).strip().lower(), "company")
        for flag in ("issingle", "istable", "is_submittable"):
            self.assertFalse(data.get(flag), flag)
        self.assertEqual(self._fields()["rate_date"].get("fieldtype"), "Date")

    def test_fields_and_types(self):
        """rate_date Date, currency Link Currency, rate Float(4), multiplicity Int, source Select, loaded_at Datetime."""
        fields = self._fields()
        expected = {
            "rate_date": "Date",
            "currency": "Link",
            "rate": None,
            "multiplicity": "Int",
            "source": "Select",
            "loaded_at": "Datetime",
        }
        for fieldname, fieldtype in expected.items():
            with self.subTest(fieldname=fieldname):
                self.assertIn(fieldname, fields, f"Field '{fieldname}' is missing")
                if fieldtype:
                    self.assertEqual(fields[fieldname].get("fieldtype"), fieldtype)
        self.assertIn(fields["rate"].get("fieldtype"), ("Float", "Currency"))
        self.assertEqual(str(fields["rate"].get("precision")), "4", "rate must have 4 decimal places")
        self.assertEqual(fields["currency"].get("options"), "Currency")

        data = self._doctype_json()
        tables = [f for f in data["fields"] if f.get("fieldtype") in ("Table", "Table MultiSelect")]
        self.assertEqual(tables, [])

        try:
            mod = importlib.import_module("beeone_app.company.doctype.currency_rate.currency_rate")
        except ImportError as exc:
            self.fail(f"Currency Rate controller module is missing: {exc}")
        from frappe.model.document import Document

        cls = getattr(mod, "CurrencyRate", None)
        self.assertIsNotNone(cls, "Class CurrencyRate is missing")
        self.assertTrue(issubclass(cls, Document))

    def test_required_flags(self):
        """rate_date, currency, rate, multiplicity, source — обов'язкові; loaded_at — ні."""
        fields = self._fields()
        for name in ("rate_date", "currency", "rate", "multiplicity", "source"):
            with self.subTest(required=name):
                self.assertTrue(bool(fields[name].get("reqd")), f"{name} must be required")
        self.assertFalse(bool(fields["loaded_at"].get("reqd")), "loaded_at must not be required")

    def test_source_options(self):
        """Опції source — manual, nbu; за замовчуванням manual (як перелік rate_source)."""
        field = self._fields()["source"]
        options = [o.strip() for o in str(field.get("options", "")).splitlines() if o.strip()]
        self.assertEqual(options, ["manual", "nbu"])
        self.assertEqual(field.get("default"), "manual")

        from beeone_app.company.enums import ENUMS

        self.assertEqual([ident for ident, _ in ENUMS["rate_source"]], options)

        self._installed()
        self.assertEqual(frappe.new_doc(DOCTYPE).source, "manual")

    # ------------------------------------------------------------------ uniqueness

    def test_unique_pair_index(self):
        """Індекс (currency, rate_date) існує й унікальний; друга така пара → помилка."""
        self._installed()
        table = f"tab{DOCTYPE}"
        if frappe.db.db_type == "postgres":
            defs = frappe.db.sql(
                "select indexdef from pg_indexes where tablename = %s", (table,), pluck=True
            )
            found = [
                d for d in defs
                if "UNIQUE" in d.upper() and "currency" in d and "rate_date" in d
                and d.index("currency") < d.index("rate_date")
            ]
        else:
            rows = frappe.db.sql(f"show index from `{table}`", as_dict=True)
            by_key = {}
            for row in rows:
                by_key.setdefault(row["Key_name"], []).append((int(row["Seq_in_index"]), row["Column_name"], int(row["Non_unique"])))
            found = [
                k for k, cols in by_key.items()
                if [c for _, c, _ in sorted(cols)] == ["currency", "rate_date"] and cols[0][2] == 0
            ]
        self.assertTrue(found, "Unique index on (currency, rate_date) is missing")

        first = self._make_rate(rate_date="2026-03-10")
        frappe.db.savepoint("kom009_dup")
        with self.assertRaises(Exception):
            frappe.get_doc(self._raw_values(currency=first.currency, rate_date="2026-03-10", rate=41)).insert(
                ignore_permissions=True
            )
        frappe.db.rollback(save_point="kom009_dup")
        self.assertEqual(frappe.db.count(DOCTYPE, {"currency": first.currency, "rate_date": "2026-03-10"}), 1)

    def test_same_currency_different_dates_ok(self):
        """Два записи однієї валюти на різні дати зберігаються; та сама дата іншої валюти теж."""
        currency = self._currency()
        a = self._make_rate(currency=currency, rate_date="2026-03-10")
        b = self._make_rate(currency=currency, rate_date="2026-03-11")
        other = self._make_rate(rate_date="2026-03-10")
        for doc in (a, b, other):
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertEqual(frappe.db.count(DOCTYPE, {"currency": currency}), 2)

    # ------------------------------------------------------------------ slice_last

    def test_slice_last_returns_latest_not_after_date(self):
        """USD-подібна валюта: 2026-03-10 → 40, 2026-03-12 → 41; на 03-11 → 40, на 03-12 → 41."""
        currency = self._currency()
        self._make_rate(currency=currency, rate_date="2026-03-10", rate=40)
        self._make_rate(currency=currency, rate_date="2026-03-12", rate=41)

        for at, expected in (("2026-03-10", 40), ("2026-03-11", 40), ("2026-03-12", 41), ("2026-04-01", 41)):
            with self.subTest(at=at):
                rows = self._slice(at, currency=currency)
                self.assertEqual(len(rows), 1)
                self.assertEqual(float(rows[0]["rate"]), expected)
                self.assertEqual(int(rows[0]["multiplicity"]), 1)

    def test_slice_last_per_currency(self):
        """Зріз по кількох валютах дає останній запис кожної окремо."""
        usd, eur = self._currency(), self._currency()
        self._make_rate(currency=usd, rate_date="2026-03-10", rate=40)
        self._make_rate(currency=usd, rate_date="2026-03-12", rate=41)
        self._make_rate(currency=eur, rate_date="2026-03-05", rate=44, multiplicity=10)

        rows = {r["currency"]: r for r in self._slice("2026-03-11") if r["currency"] in (usd, eur)}
        self.assertEqual(set(rows), {usd, eur})
        self.assertEqual(float(rows[usd]["rate"]), 40)
        self.assertEqual(float(rows[eur]["rate"]), 44)
        self.assertEqual(int(rows[eur]["multiplicity"]), 10)

    def test_slice_last_none_before_first(self):
        """До першої дати зріз порожній (None / порожній список)."""
        currency = self._currency()
        self._make_rate(currency=currency, rate_date="2026-03-10", rate=40)
        self.assertFalse(self._slice("2026-03-09", currency=currency))

    # ------------------------------------------------------------------ permissions

    def test_permissions_read_all(self):
        """Читають усі ролі, зокрема «Касир»."""
        doc = self._make_rate()
        for role in READ_ROLES:
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "read"))
                frappe.get_doc(DOCTYPE, doc.name).check_permission("read")
                self.assertEqual(frappe.get_list(DOCTYPE, filters={"name": doc.name}, pluck="name"), [doc.name])

    def test_permissions_write_accountant(self):
        """«Бухгалтер-обліковець», «Керівник», «Адміністратор» створюють запис; «Касир» → PermissionError."""
        # one currency for all rows (a currency costs seconds to make): the rows differ by date
        currency = self._currency()
        existing = self._make_rate(currency=currency, rate_date="2026-03-01")
        for day, role in enumerate(WRITE_ROLES, start=2):
            values = self._raw_values(currency=currency, rate_date=f"2026-03-{day:02d}")
            with self.subTest(role=role), self.as_user([role]):
                doc = frappe.get_doc(values).insert()
                self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
                doc.rate = 42
                doc.save()
                self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "rate")), 42)

        values = self._raw_values(currency=currency, rate_date="2026-03-20")
        with self.as_user(["Касир"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            self.assertFalse(frappe.has_permission(DOCTYPE, "write"))
            with self.assertRaises(PERM_ERRORS):
                frappe.get_doc(values).insert()
            other = frappe.get_doc(DOCTYPE, existing.name)
            other.rate = 99
            with self.assertRaises(PERM_ERRORS):
                other.save()
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, existing.name, "rate")), 40)

    def test_delete_admin_only(self):
        """«Бухгалтер-обліковець» і «Керівник» не видаляють запис; «Адміністратор» видаляє."""
        permissions = self._doctype_json().get("permissions", [])
        deleters = {p["role"] for p in permissions if p.get("delete") and not int(p.get("permlevel") or 0)}
        self.assertEqual(deleters, {"Адміністратор"})

        currency = self._currency()
        for day, role in enumerate(("Бухгалтер-обліковець", "Керівник", "Касир"), start=1):
            doc = self._make_rate(currency=currency, rate_date=f"2026-03-{day:02d}")
            with self.subTest(role=role), self.as_user([role]):
                self.assertFalse(frappe.has_permission(DOCTYPE, "delete"))
                with self.assertRaises(PERM_ERRORS):
                    frappe.delete_doc(DOCTYPE, doc.name)
            self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))

        doc = self._make_rate(currency=currency, rate_date="2026-03-10")
        with self.as_user(["Адміністратор"]):
            frappe.delete_doc(DOCTYPE, doc.name)
        self.assertFalse(frappe.db.exists(DOCTYPE, doc.name))

    # ------------------------------------------------------------------ platform

    def test_desk_registration(self):
        """DESK['Компанія'] містить Currency Rate; користувач із правом читання бачить пункт."""
        from beeone_app.company.platform import DESK

        names = [item if isinstance(item, str) else (item.get("doctype") or item.get("target")) for item in DESK["company"]]
        self.assertIn(DOCTYPE, names)
        for existing in ("Currency", "Economic Activity", "Bank", "Organization", "Business Unit", "Bank Account", "Cash Box"):
            self.assertIn(existing, names)

        from beeone_app.core.desk import get_desk_sections

        with self.as_user(["Касир"]):
            items = get_desk_sections(user=frappe.session.user).get("company", [])
        self.assertTrue([i for i in items if i.get("doctype") == DOCTYPE], "Currency Rate is not visible on the desk")

    def test_no_change_log(self):
        """Журнал змін для Currency Rate не потрібен."""
        from beeone_app.company.platform import CHANGE_LOG

        self.assertNotIn(DOCTYPE, CHANGE_LOG)

    # ------------------------------------------------------------------ factory

    def test_factory_make_currency_rate(self):
        """make_currency_rate() — курс 40, кратність 1, джерело manual на поточну (фіксовану) дату."""
        self._installed()
        with self.on_date("2026-03-15"):
            doc = self._factory("make_currency_rate")()
        self.assertTrue(frappe.db.exists(DOCTYPE, doc.name))
        self.assertTrue(frappe.db.exists("Currency", doc.currency))
        self.assertEqual(str(doc.rate_date), "2026-03-15")
        self.assertEqual(float(doc.rate), 40)
        self.assertEqual(int(doc.multiplicity), 1)
        self.assertEqual(doc.source, "manual")
        self.assertEqual(float(frappe.db.get_value(DOCTYPE, doc.name, "rate")), 40)

        second = self._make_rate()
        self.assertNotEqual(second.currency, doc.currency, "default currency is a fresh make_currency()")

        currency = self._currency()
        custom = self._make_rate(currency=currency, rate_date="2026-01-05", rate=44.5, multiplicity=10, source="nbu")
        self.assertEqual(custom.currency, currency)
        self.assertEqual(str(custom.rate_date), "2026-01-05")
        self.assertEqual(float(custom.rate), 44.5)
        self.assertEqual(int(custom.multiplicity), 10)
        self.assertEqual(custom.source, "nbu")

    # ------------------------------------------------------------------ translations

    def test_uk_labels(self):
        """Назва DocType і всі мітки полів перекладені в uk.csv модуля company."""
        csv_path = self._app_root() / "company" / "translations" / "uk.csv"
        with csv_path.open(encoding="utf-8", newline="") as stream:
            mapping = {row[0]: row[1] for row in csv.reader(stream) if len(row) >= 2}

        self.assertEqual(mapping.get(DOCTYPE), "Курс валюти")
        fields = self._fields()
        for fieldname, field in fields.items():
            label = field.get("label")
            if label and field.get("fieldtype") not in ("Section Break", "Column Break", "Tab Break"):
                with self.subTest(label_of=fieldname):
                    self.assertTrue(mapping.get(label), f"No uk translation for label '{label}'")
        self.assertEqual(mapping.get(fields["rate_date"]["label"]), "Дата курсу")
        self.assertEqual(mapping.get(fields["multiplicity"]["label"]), "Кратність")
