# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Header field behaviour of the Organization form (KOM-060).

Single source of truth: docs/компанія/організації.md
Section: Поведінка полів › Шапка.

Specification vs environment (specification is not changed):
- «first save gets 00000001» cannot run on a shared base: the code is checked as an 8-digit
  zero-padded number and the next one as previous + 1.
- the form emulator passes no previous value to handlers: «was autofilled» is checked through
  states the handler can derive (full_name empty / equal to title / «ФОП {ПІБ}»).
"""

import csv
import json
import secrets
from pathlib import Path

import frappe

from beeone_app.core import api, forms
from beeone_app.tests.base import HiveFirmTestCase
from beeone_app.tests.factories import make_tag
from beeone_app.tests.factories.company import make_edrpou, make_organization, make_user
from beeone_app.tests.forms import change, copy, new

DOCTYPE = "Organization"
REF_DOCTYPE = "HF Test Ref"
LE = "legal_entity"
FOP = "individual_entrepreneur"
CONFIRM_TEXT = "Поля, що не стосуються вибраного виду особи, буде очищено. Продовжити?"
ALL_ROLES = ["Керівник", "Менеджер з продажу", "Закупівельник", "Комірник", "Касир",
             "Бухгалтер-обліковець", "Адміністратор"]
APP = Path(__file__).resolve().parents[2]


def _fields() -> dict:
    path = APP / "company" / "doctype" / "organization" / "organization.json"
    with path.open(encoding="utf-8") as stream:
        return {f["fieldname"]: f for f in json.load(stream)["fields"]}


def _js(expression: str, **doc) -> bool:
    """Evaluate a Frappe depends_on expression (`eval:...`) against a plain dict."""
    assert expression.startswith("eval:"), expression
    body = expression[5:].replace("&&", " and ").replace("||", " or ")
    body = body.replace("===", "==").replace("!==", "!=")
    body = "".join(" not " if ch == "!" and body[i + 1:i + 2] != "=" else ch for i, ch in enumerate(body))
    body = body.replace("true", "True").replace("false", "False")
    return bool(eval(body, {"__builtins__": {}}, {"doc": frappe._dict(doc)}))


def _change_kind(doc, kind, confirm=True):
    """Emulate changing the kind field; answer «yes» to the confirmation when asked."""
    doc.legal_entity_kind = kind
    try:
        api.field_changed(doc, "legal_entity_kind")
    except forms.NeedConfirmation as ex:
        if not confirm:
            return ex
        api.field_changed(doc, "legal_entity_kind", confirmed=[ex.key])
    return None


class TestKom060OrganizationForm(HiveFirmTestCase):
    # ------------------------------------------------------------------ create

    def test_on_create_defaults(self):
        doc = new(DOCTYPE)
        self.assertEqual(doc.legal_entity_kind, LE)
        self.assertFalse(doc.code)
        self.assertFalse(doc.title)
        self.assertEqual(doc.deletion_mark, 0)

    def test_code_assigned_on_first_save(self):
        first = new(DOCTYPE, title="Перша " + make_tag(), full_name="Перша", legal_address="Київ")
        self.assertFalse(first.code)
        first.edrpou = make_edrpou(secrets.randbelow(10_000_000))
        first.insert(ignore_permissions=True)
        self.assertRegex(first.code, r"^\d{8}$")
        second = make_organization()
        self.assertEqual(int(second.code), int(first.code) + 1)

    # ------------------------------------------------------------------ full name

    def test_title_fills_full_name(self):
        doc = new(DOCTYPE)
        change(doc, "title", "Ромашка")
        self.assertEqual(doc.full_name, "Ромашка")

    def test_title_change_updates_autofilled_full_name(self):
        doc = new(DOCTYPE)
        change(doc, "title", "Ромашка")
        change(doc, "title", "Ромашка ТОВ")
        self.assertEqual(doc.full_name, "Ромашка ТОВ")

    def test_title_change_keeps_manual_full_name(self):
        doc = new(DOCTYPE)
        change(doc, "title", "Ромашка")
        doc.full_name = "ТОВ Ромашка"
        change(doc, "title", "Ромашка ТОВ")
        self.assertEqual(doc.full_name, "ТОВ Ромашка")

    def test_fop_proprietor_fills_full_name(self):
        doc = new(DOCTYPE, title="Ромашка", legal_entity_kind=FOP)
        change(doc, "proprietor_name", "Іваненко Іван Іванович")
        self.assertEqual(doc.full_name, "ФОП Іваненко Іван Іванович")

    def test_proprietor_change_keeps_manual_full_name(self):
        doc = new(DOCTYPE, title="Ромашка", legal_entity_kind=FOP, full_name="Приватний підприємець Іваненко")
        change(doc, "proprietor_name", "Іваненко Іван Іванович")
        self.assertEqual(doc.full_name, "Приватний підприємець Іваненко")

    def test_proprietor_change_updates_autofilled_fop_name(self):
        doc = new(DOCTYPE, title="Ромашка", legal_entity_kind=FOP)
        change(doc, "proprietor_name", "Іваненко І.І.")
        change(doc, "proprietor_name", "Петренко П.П.")
        self.assertEqual(doc.full_name, "ФОП Петренко П.П.")

    # ------------------------------------------------------------------ kind

    def test_kind_to_fop_clears_edrpou_with_confirmation(self):
        doc = new(DOCTYPE, title="Ромашка", edrpou="00032129")
        asked = _change_kind(doc, FOP, confirm=False)
        self.assertIsNotNone(asked, "confirmation was not requested")
        self.assertEqual(asked.text, CONFIRM_TEXT)
        self.assertEqual(doc.edrpou, "00032129")
        self.assertEqual(doc.legal_entity_kind, LE)
        self.assertIsNone(_change_kind(doc, FOP))
        self.assertFalse(doc.edrpou)
        self.assertEqual(doc.legal_entity_kind, FOP)

    def test_kind_to_fop_without_data_no_confirmation(self):
        doc = new(DOCTYPE, title="Ромашка")
        self.assertIsNone(_change_kind(doc, FOP, confirm=False))
        self.assertEqual(doc.legal_entity_kind, FOP)

    def test_kind_to_fop_full_name_becomes_fop_name(self):
        doc = new(DOCTYPE, title="Ромашка", full_name="Ромашка", proprietor_name="Петренко П.П.")
        _change_kind(doc, FOP)
        self.assertEqual(doc.full_name, "ФОП Петренко П.П.")

    def test_kind_to_legal_entity_clears_fop_fields(self):
        doc = new(DOCTYPE, title="Ромашка", legal_entity_kind=FOP, rnokpp="1234567890",
                  proprietor_name="Петренко П.П.", refused_rnokpp=1, passport_series_number="АА123456")
        asked = _change_kind(doc, LE, confirm=False)
        self.assertEqual(asked.text, CONFIRM_TEXT)
        self.assertEqual(doc.rnokpp, "1234567890")
        self.assertEqual(doc.legal_entity_kind, FOP)
        _change_kind(doc, LE)
        self.assertFalse(doc.rnokpp)
        self.assertFalse(doc.proprietor_name)
        self.assertFalse(doc.passport_series_number)
        self.assertEqual(doc.refused_rnokpp, 0)

    def test_kind_change_refills_autofilled_full_name(self):
        doc = new(DOCTYPE, title="Ромашка", legal_entity_kind=FOP, proprietor_name="Петренко П.П.",
                  full_name="ФОП Петренко П.П.")
        _change_kind(doc, LE)
        self.assertEqual(doc.full_name, "Ромашка")

    def test_refused_rnokpp_clears_rnokpp(self):
        doc = new(DOCTYPE, legal_entity_kind=FOP, rnokpp="1234567890", passport_series_number="АА123456")
        change(doc, "refused_rnokpp", 1)
        self.assertFalse(doc.rnokpp)
        self.assertEqual(doc.passport_series_number, "АА123456")
        change(doc, "refused_rnokpp", 0)
        self.assertFalse(doc.passport_series_number)

    def test_field_change_under_each_role(self):
        for role in ALL_ROLES:
            with self.subTest(role=role):
                user = make_user(roles=[role]).name
                frappe.set_user(user)
                try:
                    doc = new(DOCTYPE)
                    change(doc, "title", "Ромашка " + role)
                    self.assertEqual(doc.full_name, "Ромашка " + role)
                    doc.edrpou = "00032129"
                    asked = _change_kind(doc, FOP, confirm=False)
                    self.assertEqual(asked.text, CONFIRM_TEXT)
                finally:
                    frappe.set_user("Administrator")

    def test_field_change_without_read_permission_denied(self):
        user = make_user(roles=[]).name
        frappe.set_user(user)
        try:
            with self.assertRaises(frappe.PermissionError):
                api.field_changed(new(DOCTYPE), "title")
        finally:
            frappe.set_user("Administrator")

    # ------------------------------------------------------------------ copy

    def _source(self, **values):
        # ІПН is 12 digits (KOM-062)
        base = dict(vat_number=make_tag(12, "0123456789"), document_prefix="P" + make_tag(3, "ABCDEFGH"), legal_address="м. Київ, 1",
                    actual_address="м. Львів, 2", phone="+380441234567", email="o@example.test",
                    comment="Коментар", logo="/files/logo.png", stamp_image="/files/stamp.png",
                    signature_image="/files/sign.png", activity_start_date="2020-01-01",
                    registration_date="2019-12-01", title="Ромашка", full_name="Ромашка")
        base.update(values)
        return make_organization(**base)

    def test_copy_clears_unique_codes(self):
        source = self._source()
        source.proprietor_name = "Петренко П.П."
        duplicate = copy(source)
        for field in ("code", "edrpou", "rnokpp", "vat_number", "document_prefix", "proprietor_name"):
            self.assertFalse(duplicate.get(field), field)

    def test_copy_title_suffix(self):
        duplicate = copy(self._source())
        self.assertEqual(duplicate.title, "Ромашка (копія)")

    def test_copy_keeps_addresses_and_comment(self):
        source = self._source()
        source.deletion_mark = 1
        duplicate = copy(source)
        for field in ("legal_address", "actual_address", "phone", "email", "comment", "legal_entity_kind",
                      "full_name", "activity_start_date", "registration_date"):
            self.assertEqual(str(duplicate.get(field)), str(source.get(field)), field)
        self.assertEqual(duplicate.deletion_mark, 0)

    def test_copy_fop_drops_personal_data(self):
        source = self._source(legal_entity_kind=FOP)
        source.refused_rnokpp = 1
        source.passport_series_number = "АА123456"
        duplicate = copy(source)
        self.assertEqual(duplicate.legal_entity_kind, FOP)
        self.assertEqual(duplicate.refused_rnokpp, 0)
        self.assertFalse(duplicate.passport_series_number)

    def test_copy_clears_images(self):
        duplicate = copy(self._source())
        for field in ("logo", "stamp_image", "signature_image"):
            self.assertFalse(duplicate.get(field), field)

    # ------------------------------------------------------------------ methods

    def test_actual_address_for_print_fallback(self):
        org = self._source(actual_address="")
        self.assertEqual(org.actual_address_for_print(), "м. Київ, 1")
        org.actual_address = "м. Львів, 2"
        self.assertEqual(org.actual_address_for_print(), "м. Львів, 2")

    def _make_ref_doctype(self):
        if frappe.db.exists("DocType", REF_DOCTYPE):
            frappe.delete_doc("DocType", REF_DOCTYPE, force=True, ignore_permissions=True)
        frappe.get_doc({
            "doctype": "DocType", "name": REF_DOCTYPE, "module": "Company", "custom": 1, "autoname": "hash",
            "permissions": [{"role": "System Manager", "read": 1, "write": 1, "create": 1}],
            "fields": [{"fieldname": "organization", "fieldtype": "Link", "label": "Organization",
                        "options": "Organization"}],
        }).insert(ignore_permissions=True)
        self.addCleanup(lambda: frappe.db.exists("DocType", REF_DOCTYPE)
                        and frappe.delete_doc("DocType", REF_DOCTYPE, force=True, ignore_permissions=True))

    def test_onload_has_documents_false(self):
        doc = frappe.get_doc(DOCTYPE, make_organization().name)
        doc.run_method("onload")
        self.assertIs(doc.get_onload("has_documents"), False)

    def test_onload_has_documents_true(self):
        org = make_organization()
        self._make_ref_doctype()
        frappe.get_doc({"doctype": REF_DOCTYPE, "organization": org.name}).insert(ignore_permissions=True)
        doc = frappe.get_doc(DOCTYPE, org.name)
        doc.run_method("onload")
        self.assertIs(doc.get_onload("has_documents"), True)

    # ------------------------------------------------------------------ metadata

    def test_visibility_depends_on_kind(self):
        fields = _fields()
        for name in ("edrpou", "rnokpp", "proprietor_name", "passport_series_number", "registration_date"):
            self.assertTrue(fields[name].get("depends_on"), f"{name} has no depends_on")
        self.assertTrue(_js(fields["edrpou"]["depends_on"], legal_entity_kind=LE))
        self.assertFalse(_js(fields["edrpou"]["depends_on"], legal_entity_kind=FOP))
        for name in ("rnokpp", "proprietor_name"):
            self.assertTrue(_js(fields[name]["depends_on"], legal_entity_kind=FOP), name)
            self.assertFalse(_js(fields[name]["depends_on"], legal_entity_kind=LE), name)
        self.assertTrue(_js(fields["registration_date"]["depends_on"], legal_entity_kind=LE))
        self.assertFalse(_js(fields["registration_date"]["depends_on"], legal_entity_kind=FOP))
        self.assertTrue(_js(fields["passport_series_number"]["depends_on"], refused_rnokpp=1))
        self.assertFalse(_js(fields["passport_series_number"]["depends_on"], refused_rnokpp=0))
        self.assertTrue(_js(fields["refused_rnokpp"]["depends_on"], legal_entity_kind=FOP))
        self.assertFalse(_js(fields["refused_rnokpp"]["depends_on"], legal_entity_kind=LE))
        self.assertFalse(fields["activity_start_date"].get("depends_on"))
        self.assertEqual(fields["code"].get("read_only"), 1)

    def test_legal_entity_kind_read_only_when_documents(self):
        expression = _fields()["legal_entity_kind"].get("read_only_depends_on")
        self.assertTrue(expression, "read_only_depends_on is not set")
        self.assertIn("has_documents", expression)
        self.assertTrue(_js(expression, __onload=frappe._dict(has_documents=True)))
        self.assertFalse(_js(expression, __onload=frappe._dict(has_documents=False)))
        self.assertFalse(_js(expression))

    def test_mandatory_depends_on(self):
        fields = _fields()
        edrpou = fields["edrpou"].get("mandatory_depends_on")
        rnokpp = fields["rnokpp"].get("mandatory_depends_on")
        proprietor = fields["proprietor_name"].get("mandatory_depends_on")
        passport = fields["passport_series_number"].get("mandatory_depends_on")
        for name, expr in (("edrpou", edrpou), ("rnokpp", rnokpp), ("proprietor_name", proprietor),
                           ("passport_series_number", passport)):
            self.assertTrue(expr, f"{name} has no mandatory_depends_on")
        self.assertTrue(_js(edrpou, legal_entity_kind=LE))
        self.assertFalse(_js(edrpou, legal_entity_kind=FOP))
        self.assertTrue(_js(rnokpp, legal_entity_kind=FOP, refused_rnokpp=0))
        self.assertFalse(_js(rnokpp, legal_entity_kind=FOP, refused_rnokpp=1))
        self.assertFalse(_js(rnokpp, legal_entity_kind=LE, refused_rnokpp=0))
        self.assertTrue(_js(proprietor, legal_entity_kind=FOP))
        self.assertFalse(_js(proprietor, legal_entity_kind=LE))
        self.assertTrue(_js(passport, refused_rnokpp=1))
        self.assertFalse(_js(passport, refused_rnokpp=0))

    def test_confirmation_text_translated(self):
        path = APP / "company" / "translations" / "uk.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = [row for row in csv.reader(stream) if row]
        match = [row for row in rows if row[0] == CONFIRM_TEXT]
        self.assertTrue(match, "confirmation text is not in company uk.csv")
        # the server question is translated without a context (organization_form.CONFIRM_KIND)
        self.assertTrue(match[0][1].strip())
