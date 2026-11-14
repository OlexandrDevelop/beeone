# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Contract tests for DocType Report Kind structure and behavior (ZVT-002).

Single source of truth:
- docs/звітність/види-звітів.md
- docs/звітність/перерахування.md
Sections: Призначення; Структура; Поля; Табличні частини; Поведінка полів;
          Початкове заповнення (2026); Права; Перевірки при записі; Відкриті питання.
"""

import csv
import json
from pathlib import Path
import frappe

from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories import make_tag


class TestZvt002ReportKindStructure(HiveFirmTestCase):
    """Test suite verifying DocType Report Kind structure and contracts against docs/."""

    def _get_app_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    def _get_factory(self):
        try:
            from hivefirm.tests.factories.tax_reporting import make_report_kind
            return make_report_kind
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Factory make_report_kind is not implemented in hivefirm.tests.factories.tax_reporting: {exc}")

    def _load_uk_translations(self) -> dict[str, str]:
        csv_path = self._get_app_root() / "tax_reporting" / "translations" / "uk.csv"
        if not csv_path.is_file():
            return {}
        translations = {}
        with open(csv_path, encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip():
                    translations[row[0].strip()] = row[1].strip()
        return translations

    def test_report_kind_structure(self):
        """AC1: DocType Report Kind schema, fields, catalog base class, and exclusion of authority."""
        # 1. DocType existence and metadata
        self.assertTrue(
            frappe.db.exists("DocType", "Report Kind"),
            "DocType 'Report Kind' must exist in Frappe database",
        )
        meta = frappe.get_meta("Report Kind")

        self.assertEqual(
            str(meta.module).strip().lower().replace(" ", "_"),
            "tax_reporting",
            "DocType 'Report Kind' must belong to module 'Tax Reporting' / 'tax_reporting'",
        )
        self.assertEqual(meta.title_field, "title", "title_field must be 'title'")
        self.assertFalse(meta.issingle, "Report Kind must not be a Single DocType")
        self.assertFalse(meta.istable, "Report Kind must not be a Child Table")
        self.assertFalse(meta.is_submittable, "Report Kind must not be Submittable")

        # 2. Document Controller and HiveFirmCatalog base class
        try:
            from hivefirm.core.catalog import HiveFirmCatalog
            from hivefirm.tax_reporting.doctype.report_kind.report_kind import ReportKind

            self.assertTrue(
                issubclass(ReportKind, HiveFirmCatalog),
                "ReportKind controller must inherit from HiveFirmCatalog",
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"ReportKind controller class not found or import failed: {exc}")

        # 3. Required Fields according to docs/звітність/види-звітів.md
        code = meta.get_field("code")
        self.assertIsNotNone(code, "Field 'code' must exist")
        self.assertEqual(code.fieldtype, "Data", "Field 'code' must be Data")
        self.assertEqual(code.length, 30, "Field 'code' length must be 30")
        self.assertTrue(code.reqd, "Field 'code' must be mandatory (reqd = 1)")
        self.assertTrue(code.unique, "Field 'code' must be unique")

        title = meta.get_field("title")
        self.assertIsNotNone(title, "Field 'title' must exist")
        self.assertEqual(title.fieldtype, "Data", "Field 'title' must be Data")
        self.assertEqual(title.length, 250, "Field 'title' length must be 250")
        self.assertTrue(title.reqd, "Field 'title' must be mandatory (reqd = 1)")

        form_code = meta.get_field("form_code")
        self.assertIsNotNone(form_code, "Field 'form_code' must exist")
        self.assertEqual(form_code.fieldtype, "Data", "Field 'form_code' must be Data")
        self.assertEqual(form_code.length, 10, "Field 'form_code' length must be 10")

        form_sub = meta.get_field("form_sub")
        self.assertIsNotNone(form_sub, "Field 'form_sub' must exist")
        self.assertEqual(form_sub.fieldtype, "Data", "Field 'form_sub' must be Data")
        self.assertEqual(form_sub.length, 10, "Field 'form_sub' length must be 10")

        form_version = meta.get_field("form_version")
        self.assertIsNotNone(form_version, "Field 'form_version' must exist")
        self.assertEqual(form_version.fieldtype, "Data", "Field 'form_version' must be Data")
        self.assertEqual(form_version.length, 10, "Field 'form_version' length must be 10")

        xsd_name = meta.get_field("xsd_name")
        self.assertIsNotNone(xsd_name, "Field 'xsd_name' must exist")
        self.assertEqual(xsd_name.fieldtype, "Data", "Field 'xsd_name' must be Data")
        self.assertEqual(xsd_name.length, 100, "Field 'xsd_name' length must be 100")

        is_submitted = meta.get_field("is_submitted")
        self.assertIsNotNone(is_submitted, "Field 'is_submitted' must exist")
        self.assertEqual(is_submitted.fieldtype, "Check", "Field 'is_submitted' must be Check")

        periodicity = meta.get_field("periodicity")
        self.assertIsNotNone(periodicity, "Field 'periodicity' must exist")
        self.assertEqual(periodicity.fieldtype, "Select", "Field 'periodicity' must be Select")
        self.assertTrue(periodicity.reqd, "Field 'periodicity' must be mandatory")

        deadline_days = meta.get_field("deadline_days")
        self.assertIsNotNone(deadline_days, "Field 'deadline_days' must exist")
        self.assertEqual(deadline_days.fieldtype, "Int", "Field 'deadline_days' must be Int")

        payment_days = meta.get_field("payment_days")
        self.assertIsNotNone(payment_days, "Field 'payment_days' must exist")
        self.assertEqual(payment_days.fieldtype, "Int", "Field 'payment_days' must be Int")

        generator = meta.get_field("generator")
        self.assertIsNotNone(generator, "Field 'generator' must exist")
        self.assertEqual(generator.fieldtype, "Data", "Field 'generator' must be Data")
        self.assertEqual(generator.length, 60, "Field 'generator' length must be 60")
        self.assertTrue(generator.reqd, "Field 'generator' must be mandatory")

        signer_role = meta.get_field("signer_role")
        self.assertIsNotNone(signer_role, "Field 'signer_role' must exist")
        self.assertEqual(signer_role.fieldtype, "Select", "Field 'signer_role' must be Select")
        self.assertTrue(signer_role.reqd, "Field 'signer_role' must be mandatory")

        is_active = meta.get_field("is_active")
        self.assertIsNotNone(is_active, "Field 'is_active' must exist")
        self.assertEqual(is_active.fieldtype, "Check", "Field 'is_active' must be Check")

        comment = meta.get_field("comment")
        self.assertIsNotNone(comment, "Field 'comment' must exist")
        self.assertEqual(comment.fieldtype, "Text", "Field 'comment' must be Text")

        deletion_mark = meta.get_field("deletion_mark")
        self.assertIsNotNone(deletion_mark, "Field 'deletion_mark' must exist")
        self.assertEqual(deletion_mark.fieldtype, "Check", "Field 'deletion_mark' must be Check")

        # Table fields
        conditions = meta.get_field("conditions")
        self.assertIsNotNone(conditions, "Field 'conditions' must exist")
        self.assertEqual(conditions.fieldtype, "Table", "Field 'conditions' must be Table")
        self.assertEqual(conditions.options, "Report Kind Condition", "conditions options must be 'Report Kind Condition'")

        appendices = meta.get_field("appendices")
        self.assertIsNotNone(appendices, "Field 'appendices' must exist")
        self.assertEqual(appendices.fieldtype, "Table", "Field 'appendices' must be Table")
        self.assertEqual(appendices.options, "Report Kind Appendix", "appendices options must be 'Report Kind Appendix'")

        # 4. Explicit negative contract check: undocumented authority must NOT exist
        self.assertIsNone(
            meta.get_field("authority"),
            "Field 'authority' must NOT exist in Report Kind (statistics is excluded per docs §Відкриті питання)",
        )

    def test_report_kind_periodicity_and_roles(self):
        """AC1 & AC4: Періодичність за перерахуванням report_periodicity, підписанти, desk та переклади."""
        self.assertTrue(frappe.db.exists("DocType", "Report Kind"), "DocType 'Report Kind' must exist")
        meta = frappe.get_meta("Report Kind")

        # 1. Periodicity enum options
        periodicity_field = meta.get_field("periodicity")
        self.assertIsNotNone(periodicity_field, "Field 'periodicity' must exist")
        raw_options = [o.strip() for o in (periodicity_field.options or "").splitlines() if o.strip()]
        expected_periodicities = ["month", "quarter", "half_year", "nine_months", "year", "custom"]
        for exp in expected_periodicities:
            self.assertIn(
                exp,
                raw_options,
                f"Periodicity options must contain '{exp}' from docs/звітність/перерахування.md; got: {raw_options}",
            )

        # 2. Signer roles options
        signer_field = meta.get_field("signer_role")
        self.assertIsNotNone(signer_field, "Field 'signer_role' must exist")
        signer_options = [o.strip() for o in (signer_field.options or "").splitlines() if o.strip()]
        for exp_role in ["Керівник", "Головний бухгалтер", "Керівник чи ФОП"]:
            self.assertIn(
                exp_role,
                signer_options,
                f"Signer role options must contain '{exp_role}'; got: {signer_options}",
            )

        # 3. Platform DESK registration in DESK['Звітність'] or DESK['tax_reporting']
        try:
            from hivefirm.tax_reporting import platform

            desk = getattr(platform, "DESK", {})
            registered = False
            for sec in ("Звітність", "tax_reporting"):
                if sec in desk and "Report Kind" in desk[sec]:
                    registered = True
                    break
            self.assertTrue(
                registered,
                f"Report Kind must be registered in hivefirm.tax_reporting.platform.DESK under 'Звітність' or 'tax_reporting', got {desk}",
            )
        except (ImportError, ModuleNotFoundError) as exc:
            self.fail(f"Could not import hivefirm.tax_reporting.platform: {exc}")

        # 4. Ukrainian translations
        translations = self._load_uk_translations()
        self.assertIn("Report Kind", translations, "Translation for 'Report Kind' missing in uk.csv")
        self.assertTrue(bool(translations["Report Kind"].strip()), "Translation for 'Report Kind' must not be empty")

    def test_report_kind_child_tables(self):
        """AC2: Структура табличних частин Report Kind Condition та Report Kind Appendix."""
        # 1. Report Kind Condition
        self.assertTrue(
            frappe.db.exists("DocType", "Report Kind Condition"),
            "Child DocType 'Report Kind Condition' must exist in Frappe database",
        )
        cond_meta = frappe.get_meta("Report Kind Condition")
        self.assertTrue(cond_meta.istable, "Report Kind Condition must be a Child Table (istable = 1)")

        cond_fields = {f.fieldname: f for f in cond_meta.fields}
        for fieldname in ["regime", "vat_payer", "has_employees", "periodicity", "mandatory", "note"]:
            self.assertIn(fieldname, cond_fields, f"Field '{fieldname}' missing in Report Kind Condition")

        self.assertEqual(cond_fields["note"].fieldtype, "Data", "Field 'note' must be Data")
        self.assertEqual(cond_fields["note"].length, 250, "Field 'note' length must be 250")
        self.assertEqual(cond_fields["mandatory"].fieldtype, "Check", "Field 'mandatory' must be Check")

        # 2. Report Kind Appendix
        self.assertTrue(
            frappe.db.exists("DocType", "Report Kind Appendix"),
            "Child DocType 'Report Kind Appendix' must exist in Frappe database",
        )
        app_meta = frappe.get_meta("Report Kind Appendix")
        self.assertTrue(app_meta.istable, "Report Kind Appendix must be a Child Table (istable = 1)")

        app_fields = {f.fieldname: f for f in app_meta.fields}
        for fieldname in ["appendix_code", "appendix_title", "appendix_sub", "appendix_xsd", "appendix_condition"]:
            self.assertIn(fieldname, app_fields, f"Field '{fieldname}' missing in Report Kind Appendix")

        self.assertEqual(app_fields["appendix_code"].fieldtype, "Data", "Field 'appendix_code' must be Data")
        self.assertEqual(app_fields["appendix_code"].length, 10, "Field 'appendix_code' length must be 10")
        self.assertTrue(app_fields["appendix_code"].reqd, "Field 'appendix_code' must be mandatory")

        self.assertEqual(app_fields["appendix_title"].fieldtype, "Data", "Field 'appendix_title' must be Data")
        self.assertEqual(app_fields["appendix_title"].length, 250, "Field 'appendix_title' length must be 250")
        self.assertTrue(app_fields["appendix_title"].reqd, "Field 'appendix_title' must be mandatory")

    def test_report_kind_factory(self):
        """AC3: Фабрика make_report_kind створює валідні та унікальні записи."""
        make_report_kind = self._get_factory()

        tag1 = make_tag()
        doc1 = make_report_kind(
            code=f"rep_{tag1}",
            title=f"Report Form {tag1}",
            periodicity="quarter",
            generator="hivefirm.tax_reporting.generators.test",
            signer_role="Керівник",
            is_submitted=0,
        )
        self.assertIsNotNone(doc1, "make_report_kind() returned None")
        self.assertEqual(doc1.code, f"rep_{tag1}")
        self.assertEqual(doc1.title, f"Report Form {tag1}")
        self.assertEqual(int(doc1.is_active or 0), 1, "Default is_active must be 1")

        # Second creation produces distinct record
        doc2 = make_report_kind()
        self.assertIsNotNone(doc2, "Second make_report_kind() returned None")
        self.assertNotEqual(doc1.code, doc2.code, "make_report_kind() must generate unique codes by default")

    def test_report_kind_validations(self):
        """AC3: Валідації унікальності code, обов'язковості реквізитів подання та діапазону днів 0–400."""
        make_report_kind = self._get_factory()

        tag = make_tag()
        code_unique = f"dup_{tag}"
        make_report_kind(
            code=code_unique,
            title="First Form",
            periodicity="year",
            generator="hivefirm.tax_reporting.gen",
            signer_role="Керівник",
            is_submitted=0,
        )

        # 1. Uniqueness of code
        with self.assertRaises(frappe.ValidationError, msg="Duplicate code must raise ValidationError"):
            make_report_kind(
                code=code_unique,
                title="Duplicate Form",
                periodicity="year",
                generator="hivefirm.tax_reporting.gen",
                signer_role="Керівник",
                is_submitted=0,
            )

        # 2. When is_submitted = 1, form attributes and deadline_days are mandatory
        tag_sub = make_tag()
        with self.assertRaises(
            frappe.ValidationError,
            msg="When is_submitted=1, missing form_code/form_sub/form_version/xsd_name/deadline_days must raise ValidationError",
        ):
            make_report_kind(
                code=f"sub_{tag_sub}",
                title="Submitted Form Without Requirements",
                periodicity="quarter",
                generator="hivefirm.tax_reporting.gen",
                signer_role="Керівник",
                is_submitted=1,
                form_code=None,
                form_sub=None,
                form_version=None,
                xsd_name=None,
                deadline_days=None,
            )

        # Valid submitted report with all submission requisites
        tag_valid_sub = make_tag()
        valid_sub = make_report_kind(
            code=f"vsub_{tag_valid_sub}",
            title="Valid Submitted Form",
            periodicity="month",
            generator="hivefirm.tax_reporting.gen",
            signer_role="Головний бухгалтер",
            is_submitted=1,
            form_code="J02001",
            form_sub="01",
            form_version="26",
            xsd_name="J0200126.xsd",
            deadline_days=20,
            payment_days=10,
        )
        self.assertIsNotNone(valid_sub.name)

        # 3. Days range 0–400 validation
        tag_range = make_tag()
        with self.assertRaises(frappe.ValidationError, msg="deadline_days > 400 must raise ValidationError"):
            make_report_kind(
                code=f"rng_{tag_range}",
                title="Range Test Form",
                periodicity="year",
                generator="hivefirm.tax_reporting.gen",
                signer_role="Керівник",
                is_submitted=0,
                deadline_days=450,
            )

        with self.assertRaises(frappe.ValidationError, msg="deadline_days < 0 must raise ValidationError"):
            make_report_kind(
                code=f"rng2_{tag_range}",
                title="Negative Range Test Form",
                periodicity="year",
                generator="hivefirm.tax_reporting.gen",
                signer_role="Керівник",
                is_submitted=0,
                deadline_days=-5,
            )

        with self.assertRaises(frappe.ValidationError, msg="payment_days > 400 must raise ValidationError"):
            make_report_kind(
                code=f"rng3_{tag_range}",
                title="Payment Days Range Test Form",
                periodicity="year",
                generator="hivefirm.tax_reporting.gen",
                signer_role="Керівник",
                is_submitted=0,
                payment_days=405,
            )

    def test_report_kind_permissions(self):
        """AC4: Права доступу: Головний бухгалтер і Адміністратор створюють/змінюють, Бухгалтер читає, Касир не має доступу."""
        make_report_kind = self._get_factory()

        tag = make_tag()
        test_code = f"perm_{tag}"
        doc = make_report_kind(
            code=test_code,
            title="Permission Test Form",
            periodicity="quarter",
            generator="hivefirm.tax_reporting.gen",
            signer_role="Керівник",
            is_submitted=0,
        )

        # 1. Головний бухгалтер: can read and create/write
        with self.as_user(["Головний бухгалтер"]):
            fetched = frappe.get_doc("Report Kind", doc.name)
            self.assertEqual(fetched.title, "Permission Test Form")
            fetched.comment = "Updated by Chief Accountant"
            fetched.save()

            tag_gb = make_tag()
            doc_gb = frappe.get_doc({
                "doctype": "Report Kind",
                "code": f"gb_{tag_gb}",
                "title": f"Report by GB {tag_gb}",
                "periodicity": "quarter",
                "generator": "hivefirm.tax_reporting.gen",
                "signer_role": "Головний бухгалтер",
                "is_submitted": 0,
            })
            doc_gb.insert()
            self.assertIsNotNone(doc_gb.name)

        # 2. Бухгалтер: can read, but cannot create
        with self.as_user(["Бухгалтер"]):
            fetched = frappe.get_doc("Report Kind", doc.name)
            self.assertEqual(fetched.title, "Permission Test Form")

            tag_acc = make_tag()
            doc_acc = frappe.get_doc({
                "doctype": "Report Kind",
                "code": f"acc_{tag_acc}",
                "title": f"Report by Accountant {tag_acc}",
                "periodicity": "quarter",
                "generator": "hivefirm.tax_reporting.gen",
                "signer_role": "Керівник",
                "is_submitted": 0,
            })
            with self.assertRaises(frappe.PermissionError, msg="Бухгалтер must not have create permission on Report Kind"):
                doc_acc.insert()

        # 3. Unprivileged role (Касир): cannot read or create
        with self.as_user(["Касир"]):
            with self.assertRaises(frappe.PermissionError, msg="Касир must not have read permission on Report Kind"):
                frappe.get_doc("Report Kind", doc.name)
