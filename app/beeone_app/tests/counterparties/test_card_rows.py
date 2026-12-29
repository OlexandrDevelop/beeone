# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The table parts «Контактні особи» and «Банківські рахунки» of the counterparty card (docs/контрагенти/контрагенти.md)."""

import json
import secrets
from unittest.mock import patch

import frappe
from frappe.desk.form.save import savedocs

from beeone_app.counterparties import card_rows
from beeone_app.counterparties.contact_info import get_contact_info
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_bank, make_bank_account, make_currency, make_iban
from beeone_app.tests.factories.counterparties import make_contact_person, make_counterparty

CP, PERSON, ACCOUNT = "Counterparty", "Contact Person", "Bank Account"
CONTACT_ROW, ACCOUNT_ROW = "Counterparty Contact Row", "Counterparty Account Row"


class CardRowsCase(BeeOneTestCase):
    def setUp(self):
        super().setUp()
        make_currency("UAH")
        if not frappe.db.exists("Bank", "300001"):
            make_bank("300001")
        self.cp = make_counterparty(is_customer=1)

    def iban(self):
        return make_iban("300001", secrets.randbelow(10**19))

    def form(self, name=None):
        """What the browser holds: the JSON of the loaded card."""
        return json.loads(frappe.as_json(frappe.get_doc(CP, name or self.cp.name)))

    def save(self, form):
        """The save of the browser, through the same endpoint."""
        form["__unsaved"] = 1
        frappe.response.docs = []
        savedocs(json.dumps(form, default=str), "Save")
        [sent] = [d for d in frappe.response.docs if d.doctype == CP]
        self.assertEqual(str(sent.modified), str(frappe.db.get_value(CP, form["name"], "modified")), "the card can be saved again")
        return self.form(form["name"])

    def refuse(self, form, error=frappe.ValidationError, text=""):
        """The save fails and leaves nothing behind (the request is rolled back)."""
        frappe.db.savepoint("card_rows_test")
        with self.assertRaisesRegex(error, text):
            self.save(form)
        frappe.db.rollback(save_point="card_rows_test")

    def add(self, form, field, **values):
        row = {"doctype": CONTACT_ROW if field == "contact_rows" else ACCOUNT_ROW, "__islocal": 1, "parentfield": field,
               "name": f"new-{frappe.generate_hash(length=6)}", **values}
        form.setdefault(field, []).append(row)
        return row

    def persons(self, **filters):
        return frappe.get_all(PERSON, {"counterparty": self.cp.name, **filters}, ["*"], order_by="creation asc")

    def accounts(self, **filters):
        return frappe.get_all(ACCOUNT, {"owner_type": "counterparty", "owner": self.cp.name, **filters}, ["*"], order_by="creation asc")

    def account(self, **values):
        return make_bank_account(owner_type="counterparty", owner=self.cp.name, currency="UAH", **values)

    def main(self):
        return frappe.db.get_value(CP, self.cp.name, "main_bank_account")

    def as_role(self, *roles):
        user = frappe.get_doc({"doctype": "User", "email": f"{frappe.generate_hash(length=8)}@example.com",
                               "first_name": "Т", "last_name": "Т", "send_welcome_email": 0, "roles": [{"role": r} for r in roles]})
        user.insert(ignore_permissions=True)
        frappe.set_user(user.name)
        self.addCleanup(frappe.set_user, "Administrator")


class TestContactRows(CardRowsCase):
    def test_records_are_shown_as_rows(self):
        person = make_contact_person(counterparty=self.cp.name, contact_name="Іван Петренко", position="Директор")
        make_contact_person(counterparty=self.cp.name, contact_name="Позначена", deletion_mark=1)
        rows = self.form()["contact_rows"]
        self.assertEqual([(r["name"], r["contact_name"], r["position"], r["idx"]) for r in rows], [(person.name, "Іван Петренко", "Директор", 1)])

    def test_added_row_becomes_a_contact_person(self):
        form = self.form()
        self.add(form, "contact_rows", contact_name=" Олена ", position="Бухгалтер", phone="+380 (50) 123-45-67", email="olena@example.com",
                 birth_date="1990-02-03")
        self.add(form, "contact_rows")  # an empty line is not written
        saved = self.save(form)
        [person] = self.persons()
        self.assertEqual((person.contact_name, person.position, person.is_main, str(person.birth_date)), ("Олена", "Бухгалтер", 1, "1990-02-03"))
        self.assertEqual((person.main_phone, person.main_email), ("+380 (50) 123-45-67", "olena@example.com"))
        self.assertEqual([r["kind"] for r in get_contact_info("contact_person", person.name)], ["mobile_phone", "email"])
        self.assertEqual([r["name"] for r in saved["contact_rows"]], [person.name])

    def test_edited_row_changes_the_record_and_keeps_other_contact_data(self):
        person = make_contact_person(counterparty=self.cp.name, contact_name="Іван", comment="було")
        from beeone_app.counterparties.contact_info import set_contact_info

        set_contact_info("contact_person", person.name, [
            {"kind": "work_phone", "presentation": "+380 (44) 111-11-11", "comment": "робочий"}, {"kind": "mobile_phone", "presentation": "+380 (67) 222-22-22"},
            {"kind": "email", "presentation": "a@example.com"}])
        form = self.form()
        form["contact_rows"][0].update(contact_name="Іван Іваненко", phone="+380 (44) 333-33-33", email="")
        self.save(form)
        person.reload()
        self.assertEqual((person.contact_name, person.main_phone, person.main_email or "", person.comment), ("Іван Іваненко", "+380 (44) 333-33-33", "", "було"))
        info = [(r["kind"], r["presentation"], r["comment"] or "") for r in get_contact_info("contact_person", person.name)]
        self.assertEqual(info, [("work_phone", "+380 (44) 333-33-33", "робочий"), ("mobile_phone", "+380 (67) 222-22-22", "")])

    def test_removed_row_deletes_an_unused_person_and_marks_a_used_one(self):
        make_contact_person(counterparty=self.cp.name, contact_name="Зайвий")
        used = make_contact_person(counterparty=self.cp.name, contact_name="Потрібний")
        form = self.form()
        form["contact_rows"] = []
        with patch("beeone_app.counterparties.usage.person_usage", side_effect=lambda n, limit=None: [("CRM Event", "X")] if n == used.name else []):
            saved = self.save(form)
        self.assertEqual([(p.name, p.deletion_mark) for p in self.persons()], [(used.name, 1)])
        self.assertFalse(saved["contact_rows"])

    def test_one_main_person(self):
        first = make_contact_person(counterparty=self.cp.name, contact_name="Перший", is_main=1)
        second = make_contact_person(counterparty=self.cp.name, contact_name="Другий")
        form = self.form()
        form["contact_rows"][0]["is_main"], form["contact_rows"][1]["is_main"] = 0, 1
        self.save(form)
        self.assertEqual([(p.name, p.is_main) for p in self.persons()], [(first.name, 0), (second.name, 1)])

    def test_errors_cancel_the_whole_save(self):
        make_contact_person(counterparty=self.cp.name, contact_name="Іван")
        form = self.form()
        form["comment"] = "новий коментар"
        self.add(form, "contact_rows", position="Без імені")
        self.refuse(form, text="ПІБ")
        self.assertEqual(len(self.persons()), 1)

    def test_sales_manager_edits_and_removes_only_own_persons(self):
        make_contact_person(counterparty=self.cp.name, contact_name="Чужа")
        self.as_role("Менеджер з продажу")
        form = self.form()
        self.add(form, "contact_rows", contact_name="Своя")
        form = self.save(form)
        form["contact_rows"] = [r for r in form["contact_rows"] if r["contact_name"] != "Своя"]
        form = self.save(form)
        self.assertEqual([p.contact_name for p in self.persons()], ["Чужа"])
        form["contact_rows"] = []
        self.refuse(form, frappe.PermissionError)


class TestAccountRows(CardRowsCase):
    def test_added_account_gets_bank_currency_title_and_becomes_main(self):
        form = self.form()
        iban = self.iban()
        self.add(form, "account_rows", iban=f"{iban[:4]} {iban[4:].lower()}")
        saved = self.save(form)
        [account] = self.accounts()
        self.assertEqual((account.iban, account.bank, account.currency), (iban, "300001", "UAH"))
        self.assertTrue(account.title.startswith(iban))
        self.assertEqual((self.main(), saved["main_bank_account"], saved["account_rows"][0]["is_main"]), (account.name, account.name, 1))

    def test_ticked_new_row_becomes_main(self):
        first = self.account()
        form = self.form()
        self.assertEqual(form["account_rows"][0]["is_main"], 1)
        form["account_rows"][0]["is_main"], form["main_bank_account"] = 0, None
        self.add(form, "account_rows", iban=self.iban(), is_main=1)
        self.save(form)
        self.assertNotEqual(self.main(), first.name)
        self.assertEqual(self.main(), self.accounts()[1].name)

    def test_field_and_tick_choose_the_main_account(self):
        first, second = self.account(), self.account()
        form = self.form()
        form["main_bank_account"] = second.name  # the field alone, the ticks were not touched
        form = self.save(form)
        self.assertEqual([r["is_main"] for r in form["account_rows"]], [0, 1])
        form["account_rows"][0]["is_main"], form["account_rows"][1]["is_main"] = 1, 0  # the ticks alone
        form = self.save(form)
        self.assertEqual(self.main(), first.name)
        form["account_rows"][0]["is_main"] = 0
        self.save(form)
        self.assertFalse(self.main())

    def test_changed_iban_rewrites_the_automatic_title(self):
        account = self.account()
        form = self.form()
        iban = self.iban()
        form["account_rows"][0]["iban"] = iban
        self.save(form)
        account.reload()
        self.assertEqual(account.iban, iban)
        self.assertTrue(account.title.startswith(iban))

    def test_removed_main_account_gives_its_place_to_the_next(self):
        first, second = self.account(), self.account()
        form = self.form()
        form["account_rows"] = form["account_rows"][1:]
        self.save(form)
        self.assertFalse(frappe.db.exists(ACCOUNT, first.name))
        self.assertEqual(self.main(), second.name)

    def test_used_account_is_marked(self):
        account = self.account()
        form = self.form()
        form["account_rows"] = []
        with patch("beeone_app.company.utils.is_used", return_value=True):
            self.save(form)
        self.assertEqual(frappe.db.get_value(ACCOUNT, account.name, "deletion_mark"), 1)
        self.assertFalse(self.main())

    def test_wrong_iban_is_refused(self):
        form = self.form()
        self.add(form, "account_rows", iban="UA00" + self.iban()[4:])
        self.refuse(form, frappe.ValidationError)
        self.assertFalse(self.accounts())

    def test_closed_account_cannot_be_main(self):
        self.account()
        form = self.form()
        form["account_rows"][0].update(is_closed=1, closing_date="2026-01-01")
        self.refuse(form, text="основним")

    def test_sales_manager_adds_but_does_not_replace_accounts(self):
        account = self.account()
        self.as_role("Менеджер з продажу")
        self.assertFalse(card_rows.rights()["account_rows"]["remove"])
        form = self.form()
        self.add(form, "account_rows", iban=self.iban())
        form = self.save(form)
        self.assertEqual(len(self.accounts()), 2)
        form["account_rows"][0]["iban"] = self.iban()
        self.refuse(form, frappe.PermissionError)
        form = self.form()
        form["account_rows"] = form["account_rows"][1:]
        self.refuse(form, frappe.PermissionError)
        self.assertTrue(frappe.db.exists(ACCOUNT, account.name))


class TestSafety(CardRowsCase):
    def test_server_save_never_touches_the_records(self):
        person = make_contact_person(counterparty=self.cp.name, contact_name="Іван")
        self.account()
        doc = frappe.get_doc(CP, self.cp.name)
        doc.as_dict()  # reads the rows into the document
        frappe.db.set_value(PERSON, person.name, "contact_name", "Змінений")
        doc.comment = "x"
        doc.save()
        doc.set("contact_rows", [])
        doc.set("account_rows", [])
        doc.save()
        self.assertEqual([p.contact_name for p in self.persons()], ["Змінений"])
        self.assertEqual(len(self.accounts()), 1)

    def test_a_record_added_meanwhile_is_not_removed(self):
        form = self.form()
        person = make_contact_person(counterparty=self.cp.name, contact_name="Пізніша")
        form["comment"] = "x"
        self.save(form)
        self.assertTrue(frappe.db.exists(PERSON, person.name))

    def test_a_row_changed_by_two_users_is_refused(self):
        person = make_contact_person(counterparty=self.cp.name, contact_name="Іван")
        form = self.form()
        frappe.db.set_value(PERSON, person.name, "position", "Директор")
        form["comment"] = "x"
        form["contact_rows"][0]["contact_name"] = "Петро"
        self.refuse(form, text="інший користувач")

    def test_rows_of_another_counterparty_are_refused(self):
        other = make_counterparty(is_customer=1)
        foreign = make_bank_account(owner_type="counterparty", owner=other.name, currency="UAH")
        stranger = self.form(other.name)
        form = self.form()
        form["account_rows"], form["card_rows_state"] = stranger["account_rows"], stranger["card_rows_state"]
        self.refuse(form, frappe.ValidationError)
        form["account_rows"] = []
        self.save(form)
        self.assertTrue(frappe.db.exists(ACCOUNT, foreign.name))

    def test_new_counterparty_with_rows_and_a_copy_without_them(self):
        doc = frappe.get_doc({"doctype": CP, "counterparty_name": f"Нова {frappe.generate_hash(length=6)}", "counterparty_kind": "legal_entity", "is_customer": 1,
                              "contact_rows": [{"contact_name": "Ганна"}], "account_rows": [{"iban": self.iban()}]}).insert()
        self.assertEqual(frappe.get_all(PERSON, {"counterparty": doc.name}, pluck="contact_name"), ["Ганна"])
        self.assertTrue(frappe.db.get_value(CP, doc.name, "main_bank_account"))
        copy = frappe.copy_doc(frappe.get_doc(CP, doc.name), ignore_no_copy=False)
        self.assertFalse(copy.get("contact_rows"))
        copy.update({"code": None, "main_bank_account": None, "counterparty_name": f"Копія {frappe.generate_hash(length=6)}"})
        copy.insert()
        self.assertFalse(frappe.db.exists(PERSON, {"counterparty": copy.name}))

    def test_without_the_right_to_read_accounts_nothing_is_shown_or_removed(self):
        self.account()
        with patch.object(card_rows.frappe, "has_permission", side_effect=lambda d, *a, **k: d != ACCOUNT):
            form = self.form()
            self.assertFalse(form["account_rows"])
            self.assertEqual(json.loads(form["card_rows_state"])["account_rows"], {})
