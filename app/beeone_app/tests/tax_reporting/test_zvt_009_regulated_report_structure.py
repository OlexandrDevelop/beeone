# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""
Contract tests for ZVT-009: Регламентований звіт — структура базового документа Regulated Report.

Source of truth: docs/звітність/регламентований-звіт.md («Нумерація і дата», «Поля шапки», «Табличні частини»,
«Статуси», «Права»). The task text of ZVT-009 differs from the docs; by the project rule the docs win
(decision of the Team Lead on the board, T-1263):
  * numbering prefix «РЗ» of the platform numbering (not «РЗВ-.YYYY.-.#####»), is_submittable = 1 («Проводиться: так»);
  * period fields periodicity / year / period_number / period_from / period_to (not period_year / quarter / month);
  * the field `status` with the docs states (not `report_status`); no `data_json` — four child tables instead;
  * the full header of the docs, the rights of the docs section «Права».

Not covered here (other tasks or objects that do not exist yet): movements into Budget Settlement, filling and
validation algorithms, checks on save and posting, state transitions, signing and sending, the field
`signed_document` (the DocType Signed Document of ZVT-020 does not exist yet).
"""

import csv
import importlib
import json
from pathlib import Path

import frappe

from beeone_app.tax_reporting import enums
from beeone_app.tests.base import BeeOneTestCase, desk_names

DOCTYPE = "Regulated Report"
APP = Path(__file__).resolve().parents[2]
DOCTYPE_DIR = APP / "tax_reporting" / "doctype"
UK_CSV = APP / "tax_reporting" / "translations" / "uk.csv"
PERMISSION_ERRORS = (frappe.PermissionError, PermissionError)

ROWS = "Regulated Report Row"
APPENDIX = "Regulated Report Appendix"
APPENDIX_ROW = "Regulated Report Appendix Row"
CHECK = "Regulated Report Check"
TABLES = {"rows": ROWS, "appendices": APPENDIX, "appendix_rows": APPENDIX_ROW, "checks": CHECK}

TEXT_TYPES = {"Text", "Long Text", "Small Text", "Code", "JSON", "Text Editor"}
# fieldname: (allowed fieldtypes, options or None); docs «Поля шапки»
HEADER = {
    "posting_date": ({"Date"}, None),
    "posting_time": ({"Time"}, None),
    "organization": ({"Link"}, "Organization"),
    "report_kind": ({"Link"}, "Report Kind"),
    "periodicity": ({"Select"}, None),
    "year": ({"Int"}, None),
    "period_number": ({"Int"}, None),
    "period_from": ({"Date"}, None),
    "period_to": ({"Date"}, None),
    "report_type": ({"Select"}, None),
    "correction_number": ({"Int"}, None),
    "original_report": ({"Link"}, DOCTYPE),
    "correction_reason": (TEXT_TYPES, None),
    "tax_office_code": ({"Data"}, None),
    "regime": ({"Select"}, None),
    "vat_payer": ({"Check"}, None),
    "parameters_snapshot": (TEXT_TYPES, None),
    "status": ({"Select"}, None),
    "form_version": ({"Data"}, None),
    "amount_to_pay": ({"Currency"}, None),
    "amount_refund": ({"Currency"}, None),
    "filing_deadline": ({"Date"}, None),
    "payment_deadline": ({"Date"}, None),
    "signer": ({"Link"}, "Employee"),
    "responsible": ({"Link"}, "Employee"),
    "comment": (TEXT_TYPES, None),
}
# unconditional «так» of the docs (the «за умови …» ones are not mandatory); Check fields cannot be mandatory
# the time, the year, the code of the tax authority, the regime, the snapshot, the form version, the signer and the
# responsible are filled at the write (tax_reporting.fill.set_requisites, user 2026-11-24); a missing code of the
# authority or signer is a warning of «Перевірки» before signing
HEADER_REQD = {"posting_date", "organization", "report_kind", "periodicity", "period_from", "period_to", "report_type",
               "status"}
SELECT_ENUMS = {
    "periodicity": "report_periodicity",
    "report_type": "report_type",
    "regime": "reporting_regime",
    "status": "report_status",
}
TASK_TEXT_FIELDS = ["period_year", "period_quarter", "period_month", "report_status", "data_json"]
DATA_LENGTHS = {"tax_office_code": 4, "form_version": 10}

# child tables of docs «Табличні частини»: column -> (fieldtypes, options, length, mandatory)
COLUMNS = {
    ROWS: {
        "section": ({"Data"}, None, 20, True),
        "row_code": ({"Data"}, None, 20, True),
        "row_title": ({"Data"}, None, 500, True),
        "value": ({"Currency"}, None, None, False),
        "text_value": ({"Data"}, None, 250, False),
        "is_manual": ({"Check"}, None, None, False),
        "source": ({"Data"}, None, 250, False),
        "formula": ({"Data"}, None, 500, False),
    },
    APPENDIX: {
        "appendix_code": ({"Data"}, None, 10, True),
        "appendix_title": ({"Data"}, None, 250, True),
        "include": ({"Check"}, None, None, False),
        "rows_count": ({"Int"}, None, None, False),
        "is_filled": ({"Check"}, None, None, False),
    },
    APPENDIX_ROW: {
        "appendix_code": ({"Data"}, None, 10, True),
        "line_no": ({"Int"}, None, None, True),
        "data": (TEXT_TYPES, None, None, True),
        "source_document": ({"Dynamic Link"}, "source_document_type", None, False),
        "source_document_type": ({"Link", "Select"}, None, None, False),
    },
    CHECK: {
        "check_code": ({"Data"}, None, 30, True),
        "check_text": ({"Data"}, None, 500, True),
        "result": ({"Select"}, None, None, True),
        "message": ({"Data"}, None, 500, False),
        "row_ref": ({"Data"}, None, 20, False),
    },
}
UK_NAMES = {
    DOCTYPE: "Регламентований звіт",
    ROWS: "Показник регламентованого звіту",
    APPENDIX: "Додаток регламентованого звіту",
    APPENDIX_ROW: "Рядок додатка регламентованого звіту",
    CHECK: "Перевірка регламентованого звіту",
}


def _scrub(doctype: str) -> str:
    return doctype.lower().replace(" ", "_")


def _data(doctype: str = DOCTYPE) -> dict:
    path = DOCTYPE_DIR / _scrub(doctype) / f"{_scrub(doctype)}.json"
    assert path.is_file(), f"DocType definition is missing: {path}"
    return json.loads(path.read_text(encoding="utf-8"))


def _fields(doctype: str = DOCTYPE) -> dict:
    return {f["fieldname"]: f for f in _data(doctype).get("fields", []) if f.get("fieldname")}


def _options(field: dict) -> list:
    return [o.strip() for o in (field.get("options") or "").splitlines() if o.strip()]


def _uk() -> dict:
    assert UK_CSV.is_file(), "tax_reporting/translations/uk.csv is missing"
    with UK_CSV.open(encoding="utf-8", newline="") as f:
        return {row[0]: row[1] for row in csv.reader(f) if len(row) >= 2}


def _report(**values):
    """Forward to make_regulated_report in factories/tax_reporting.py."""
    try:
        from beeone_app.tests.factories.tax_reporting import make_regulated_report as factory
    except (ImportError, AttributeError) as exc:
        raise NotImplementedError("Factory make_regulated_report is not implemented") from exc
    return factory(**values)


class TestZvt009RegulatedReportStructure(BeeOneTestCase):
    """Contract tests for the base document Regulated Report (ZVT-009)."""

    # ---------------------------------------------------------------- document
    def test_regulated_report_doctype(self):
        """Документ-оболонка: модуль tax_reporting, проводиться (is_submittable=1), не таблиця й не single."""
        data = _data()
        self.assertEqual(data.get("name"), DOCTYPE)
        self.assertEqual(str(data.get("module", "")).strip().lower().replace(" ", "_"), "tax_reporting")
        self.assertEqual(data.get("is_submittable"), 1, "docs: «Проводиться: так»")
        for flag in ("issingle", "istable"):
            self.assertEqual(data.get(flag, 0), 0, flag)
        self.assertTrue(frappe.db.exists("DocType", DOCTYPE), "DocType is not installed")

    def test_controller_class(self):
        """Клас контролера RegulatedReport успадковує BeeOneDocument."""
        from beeone_app.core.document import BeeOneDocument

        module = importlib.import_module("beeone_app.tax_reporting.doctype.regulated_report.regulated_report")
        self.assertTrue(issubclass(module.RegulatedReport, BeeOneDocument))

    def test_numbering_prefix(self):
        """Нумерація платформи (autoname numbering), префікс «РЗ» (не «РЗВ-.YYYY.-.#####»); номери унікальні."""
        self.assertEqual(frappe.get_meta(DOCTYPE).autoname, "numbering")
        first, second = _report(), _report()
        for doc in (first, second):
            self.assertTrue(doc.name.startswith(f"{doc.number}-") and len(doc.number) == 11, f"unexpected number {doc.name}")  # T-2739: як у 1С
            self.assertFalse(doc.name.startswith("РЗВ"), doc.name)
        self.assertNotEqual(first.name, second.name)

    # ------------------------------------------------------------------ header
    def test_header_fields(self):
        """Шапка містить усі поля docs з ідентифікаторами й типами."""
        fields = _fields()
        for name, (types, options) in HEADER.items():
            with self.subTest(field=name):
                self.assertIn(name, fields, f"header field '{name}' is missing")
                self.assertIn(fields[name]["fieldtype"], types, name)
                if options:
                    self.assertEqual(fields[name].get("options"), options, name)

    def test_header_mandatory(self):
        """Обов'язкові лише безумовні «так»; «за умови …» і розрахункові поля не обов'язкові."""
        fields = _fields()
        for name in HEADER:
            with self.subTest(field=name):
                self.assertEqual(bool(fields[name].get("reqd")), name in HEADER_REQD, name)

    def test_data_lengths(self):
        """tax_office_code — Рядок(4), form_version — Рядок(10)."""
        fields = _fields()
        for name, length in DATA_LENGTHS.items():
            self.assertEqual(int(fields[name].get("length") or 140), length, name)

    def test_select_options_from_enums(self):
        """Select-поля беруть опції з перерахувань enums.py (ZVT-001); status — стани docs."""
        fields = _fields()
        for name, enum in SELECT_ENUMS.items():
            with self.subTest(field=name):
                self.assertEqual(_options(fields[name]), enums.ids(enum))
        self.assertEqual(
            enums.ids("report_status"),
            ["draft", "filled", "checked", "signed", "sent", "accepted", "rejected", "outdated"],
        )

    def test_currency_precision(self):
        """Суми — Currency(2)."""
        fields = _fields()
        for name in ("amount_to_pay", "amount_refund"):
            self.assertIn(str(fields[name].get("precision") or 2), ("2",), name)

    def test_task_text_names_absent(self):
        """Назви з тексту задачі, що суперечать docs, відсутні; data_json немає."""
        fields = _fields()
        for name in TASK_TEXT_FIELDS:
            self.assertNotIn(name, fields, f"'{name}' contradicts the docs")

    # ------------------------------------------------------------------- tables
    def test_child_tables_declared(self):
        """Чотири ТЧ docs — Table-поля на дочірні DocType."""
        fields = _fields()
        for name, child in TABLES.items():
            with self.subTest(table=name):
                self.assertEqual(fields[name]["fieldtype"], "Table")
                self.assertEqual(fields[name].get("options"), child)
                self.assertEqual(_data(child).get("istable"), 1, f"{child} must be a child table")
                self.assertTrue(frappe.db.exists("DocType", child), f"{child} is not installed")
                self.assertEqual(_data(child).get("name"), child)

    def test_child_columns(self):
        """Колонки ТЧ: ідентифікатори, типи, довжини й обов'язковість за docs."""
        for child, columns in COLUMNS.items():
            fields = _fields(child)
            for name, (types, options, length, reqd) in columns.items():
                with self.subTest(child=child, column=name):
                    self.assertIn(name, fields, f"{child}.{name} is missing")
                    self.assertIn(fields[name]["fieldtype"], types)
                    if options:
                        self.assertEqual(fields[name].get("options"), options)
                    if length:
                        self.assertEqual(int(fields[name].get("length") or 140), length)
                    if name != "source_document_type":
                        self.assertEqual(bool(fields[name].get("reqd")), reqd)

    def test_check_result_options(self):
        """Результат перевірки: Пройдено | Попередження | Помилка."""
        self.assertEqual(len(_options(_fields(CHECK)["result"])), 3)

    def test_child_controllers(self):
        """Класи контролерів дочірніх DocType існують (ім'я = DocType без пробілів)."""
        for child in TABLES.values():
            with self.subTest(child=child):
                path = f"beeone_app.tax_reporting.doctype.{_scrub(child)}.{_scrub(child)}"
                module = importlib.import_module(path)
                self.assertTrue(hasattr(module, child.replace(" ", "")))

    def test_signed_document_deferred(self):
        """Поле signed_document відкладене до ZVT-020: якщо DocType Signed Document ще немає — поля теж немає."""
        if not frappe.db.exists("DocType", "Signed Document"):
            self.assertNotIn("signed_document", _fields())

    # ----------------------------------------------------------------- factory
    def test_factory_make_report(self):
        """Фабрика створює збережений регламентований звіт із типовими значеннями; ТЧ зберігаються."""
        doc = _report()
        stored = frappe.get_doc(DOCTYPE, doc.name)
        self.assertEqual(stored.docstatus, 0)
        self.assertEqual(stored.status, "draft")
        self.assertTrue(stored.organization and stored.report_kind and stored.signer and stored.responsible)
        self.assertEqual(str(stored.period_from), "2026-01-01")
        self.assertEqual(str(stored.period_to), "2026-03-31")

        full = _report(
            rows=[{"section": "I", "row_code": "1", "row_title": "Row", "value": 10, "is_manual": 1}],
            appendices=[{"appendix_code": "D1", "appendix_title": "Appendix", "include": 1}],
            appendix_rows=[{"appendix_code": "D1", "line_no": 1, "data": "{}"}],
            checks=[{"check_code": "C1", "check_text": "Check", "result": _options(_fields(CHECK)["result"])[0]}],
        )
        stored = frappe.get_doc(DOCTYPE, full.name)
        self.assertEqual([r.row_code for r in stored.rows], ["1"])
        self.assertEqual(stored.rows[0].value, 10)
        self.assertEqual([r.appendix_code for r in stored.appendices], ["D1"])
        self.assertEqual([r.line_no for r in stored.appendix_rows], [1])
        self.assertEqual([r.check_code for r in stored.checks], ["C1"])

    def test_factory_values_and_original_link(self):
        """Фабрика бере задані значення; уточнюючий звіт посилається на першоджерело."""
        original = _report()
        corrected = _report(
            organization=original.organization,
            report_kind=original.report_kind,
            report_type="correcting",
            correction_number=1,
            original_report=original.name,
            correction_reason="reason",
            amount_to_pay=12.5,
        )
        stored = frappe.get_doc(DOCTYPE, corrected.name)
        self.assertEqual(stored.original_report, original.name)
        self.assertEqual(stored.report_type, "correcting")
        self.assertEqual(stored.correction_number, 1)
        self.assertEqual(stored.amount_to_pay, 12.5)
        self.assertNotEqual(corrected.name, original.name)

    def test_mandatory_fields_enforced(self):
        """Без обов'язкового реквізиту звіт не зберігається (MandatoryError)."""
        template = _report()
        base = {f: template.get(f) for f in HEADER if template.get(f) not in (None, "")}
        base["doctype"] = DOCTYPE
        # the period follows the year and the number, the state starts as «Чернетка» (tax_reporting.fill)
        # the periodicity is filled from the report kind (docs/звітність/регламентований-звіт.md, «Вид звіту»)
        for name in sorted(HEADER_REQD - {"period_from", "period_to", "status", "periodicity"}):
            with self.subTest(missing=name):
                values = {k: v for k, v in base.items() if k != name}
                with self.assertRaises(frappe.MandatoryError):
                    frappe.get_doc(values).insert(ignore_permissions=True)
        values = {k: v for k, v in base.items() if k != "periodicity"}
        filled = frappe.get_doc(values).insert(ignore_permissions=True)
        self.assertEqual(filled.periodicity, template.periodicity)

    # ------------------------------------------------------------------ rights
    def test_permissions_configuration(self):
        """У JSON: читають Бухгалтер і Керівник; створюють/змінюють Бухгалтер і Головний бухгалтер."""
        perms = {p["role"]: p for p in _data().get("permissions", []) if p.get("role")}
        for role in ("Бухгалтер", "Керівник"):
            self.assertTrue(perms.get(role, {}).get("read"), f"{role} must read")
        for role in ("Бухгалтер", "Головний бухгалтер"):
            self.assertTrue(perms.get(role, {}).get("create"), f"{role} must create")
            self.assertTrue(perms.get(role, {}).get("write"), f"{role} must write")
        self.assertFalse(perms.get("Керівник", {}).get("create"), "Керівник only reads")
        self.assertFalse(perms.get("Керівник", {}).get("write"), "Керівник only reads")

    def test_role_actions_in_practice(self):
        """Реальні дії: адміністратор бачить звіт; Бухгалтер і Керівник читають; Касир — PermissionError."""
        organization = _report().organization
        report = _report(organization=organization)
        self.assertTrue(frappe.get_all(DOCTYPE, filters={"name": report.name}), "administrator sees the report")
        for role in ("Бухгалтер", "Керівник"):
            with self.subTest(role=role), self.as_user([role]):
                frappe.get_list(DOCTYPE, filters={"organization": organization}, limit=1)
        with self.as_user(["Касир"]):
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_list(DOCTYPE, limit=1)

    def test_write_rights_in_practice(self):
        """Бухгалтер і Головний бухгалтер створюють звіт; Керівник — PermissionError."""
        template = _report()
        values = {
            f: template.get(f)
            for f in list(HEADER) + ["doctype"]
            if f not in ("amount_to_pay", "amount_refund") and template.get(f) not in (None, "")
        }
        for role in ("Бухгалтер", "Головний бухгалтер"):
            with self.subTest(role=role), self.as_user([role]):
                self.assertTrue(frappe.has_permission(DOCTYPE, "create"), role)
                frappe.get_doc(values).insert()
        with self.as_user(["Керівник"]):
            self.assertFalse(frappe.has_permission(DOCTYPE, "create"))
            with self.assertRaises(PERMISSION_ERRORS):
                frappe.get_doc(values).insert()

    def test_row_level_security_hooks(self):
        """RLS за організаціями підключено через hooks.py (has_permission і permission_query_conditions)."""
        for hook in ("has_permission", "permission_query_conditions"):
            with self.subTest(hook=hook):
                target = frappe.get_hooks(hook, app_name="beeone_app").get(DOCTYPE, [])
                self.assertTrue(target, f"{hook} for '{DOCTYPE}' is not registered in hooks.py")
                target = target[-1] if isinstance(target, list) else target
                module, _, function = target.rpartition(".")
                self.assertTrue(callable(getattr(importlib.import_module(module), function)))

    def test_row_level_security_in_practice(self):
        """Користувач з обмеженням на організацію бачить звіти лише своєї організації."""
        mine, other = _report(), _report()
        with self.as_user(["Бухгалтер"]):
            frappe.get_doc({
                "doctype": "User Permission", "user": frappe.session.user, "allow": "Organization",
                "for_value": mine.organization,
            }).insert(ignore_permissions=True)
            frappe.clear_cache(user=frappe.session.user)
            names = {r.name for r in frappe.get_list(DOCTYPE, filters={"name": ["in", [mine.name, other.name]]})}
            self.assertEqual(names, {mine.name})
            self.assertFalse(frappe.has_permission(DOCTYPE, "read", doc=other.name))
            self.assertTrue(frappe.has_permission(DOCTYPE, "read", doc=mine.name))

    # ---------------------------------------------------------------- platform
    def test_desk_entry(self):
        """Regulated Report додано в DESK['Звітність'] (чинні записи збережено)."""
        platform = importlib.import_module("beeone_app.tax_reporting.platform")
        items = desk_names(platform.DESK.get("vat", []))
        self.assertIn(DOCTYPE, items)
        for existing in ("Report Kind", "Tax Parameter", "Reporting Setting", "Tax Book Entry", "Budget Settlement"):
            self.assertIn(existing, items, f"existing entry '{existing}' lost")

    def test_translations(self):
        """Переклади DocType і підписів полів — в uk.csv; наявні рядки збережено."""
        uk = _uk()
        for name, expected in UK_NAMES.items():
            self.assertEqual(uk.get(name), expected, name)
        self.assertTrue(uk.get("Tax Parameter"), "existing translation kept")
        self.assertEqual(uk["non_income"], "Не дохід", "existing rows kept")
        missing = set()
        for doctype in [DOCTYPE, *TABLES.values()]:
            for field in _fields(doctype).values():
                label = field.get("label")
                if label and label.isascii() and not uk.get(label):
                    missing.add(label)
        self.assertEqual(sorted(missing), [], f"field labels without translation in uk.csv: {sorted(missing)}")
