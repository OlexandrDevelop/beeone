# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Контролер DocType «Lead» (CRM-006, CRM-014, CRM-015)."""

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import cint, flt, getdate, now_datetime, validate_email_address

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.counterparties import contact_info as ci

OWNER_TYPE = "lead"
# main field -> (kind, type) of its Contact Info row
MAIN_CONTACTS = {
    "main_phone": ("work_phone", "phone"),
    "main_email": ("email", "email"),
}
FULL_ACCESS_ROLES = {"System Manager", "Адміністратор", "Керівник"}
CLOSED_STATUSES = ("converted", "lost")


SAVEPOINT = "lead_conversion"


@frappe.whitelist()
def convert_to_counterparty(lead):
    """Command «Перетворити на контрагента» (A2): returns the name of the counterparty."""
    doc = frappe.get_doc("Lead", lead)
    doc.check_permission("write")
    return doc.convert_to_counterparty()


def _is_full_access(user):
    return user == "Administrator" or bool(FULL_ACCESS_ROLES & set(frappe.get_roles(user)))


def _employees_of(user):
    return frappe.get_all("Employee", filters={"user": user}, pluck="name", ignore_permissions=True)


def has_permission(doc, ptype=None, user=None, **kwargs):
    """RLS: a sales manager reaches only own leads (by «Відповідальний»); a head reaches all."""
    user = user or frappe.session.user
    if _is_full_access(user) or ptype == "create":
        return True
    if doc.get("owner") == user and not doc.get("responsible"):
        return True
    return bool(doc.get("responsible")) and doc.get("responsible") in set(_employees_of(user))


def permission_query_conditions(user=None):
    user = user or frappe.session.user
    if _is_full_access(user):
        return ""
    employees = _employees_of(user)
    if not employees:
        return "1=0"
    in_list = ", ".join(frappe.db.escape(name) for name in employees)
    return f"`tabLead`.`responsible` in ({in_list})"


class Lead(HiveFirmCatalog):
    """DocType Lead — потенційний покупець до кваліфікації."""

    def before_insert(self):
        if not self.get("code"):
            self.code = getseries("HF-LD-", 5)
        if not self.get("created_on"):
            self.created_on = now_datetime()

    def validate(self):
        super().validate()
        self.lead_name = (self.get("lead_name") or "").strip()
        if not self.get("is_company"):
            self.contact_name = ""
        self.check_mandatory()
        self.check_company_contact()
        self.check_contacts()
        self.check_source_and_stage()
        self.check_responsible()
        self.check_amount_and_date()
        self.check_lost_reason()
        self.check_restore()
        self.warn_duplicates()

    def _changed(self, field):
        before = self.get_doc_before_save()
        return self.is_new() or before is None or (before.get(field) or None) != (self.get(field) or None)

    def check_mandatory(self):
        if not self.lead_name:
            frappe.throw(_("Не заповнено поле „Найменування“"))
        if not self.get("source"):
            frappe.throw(_("Не заповнено поле „Джерело залучення“"))
        if not self.get("responsible"):
            frappe.throw(_("Не заповнено поле „Відповідальний“"))

    def check_company_contact(self):
        if cint(self.get("is_company")) and not (self.get("contact_name") or "").strip():
            frappe.throw(_("Вкажіть контактну особу"))

    def _contact_values(self):
        """Phone / e-mail typed in the card; for a saved lead an empty column means the register value."""
        phone = (self.get("main_phone") or "").strip()
        email = (self.get("main_email") or "").strip()
        if not self.is_new():
            phone = phone or (self._rows("phone") or [{}])[0].get("presentation", "")
            email = email or (self._rows("email") or [{}])[0].get("presentation", "")
        return phone, email

    def check_contacts(self):
        phone, email = self._contact_values()
        if not phone and not email:
            frappe.throw(_("Вкажіть телефон або e-mail ліда"))
        if phone and not ci.phone_digits({"type": "phone", "presentation": phone}):
            frappe.throw(_("Невірний формат телефону"))
        if email and not validate_email_address(email):
            frappe.throw(_("Невірний формат e-mail"))

    def check_source_and_stage(self):
        if self._changed("source") and frappe.db.get_value("Lead Source", self.source, "is_inactive"):
            frappe.throw(_("Джерело залучення „{0}“ неактивне").format(self.source))
        if self.get("stage") and self._changed("stage") and frappe.db.get_value("Lead Stage", self.stage, "is_inactive"):
            frappe.throw(_("Етап воронки „{0}“ неактивний").format(self.stage))

    def check_responsible(self):
        if not self._changed("responsible"):
            return
        state = frappe.db.get_value("Employee", self.responsible, "state")
        if state is None and not frappe.db.exists("Employee", self.responsible):
            frappe.throw(_("Відповідальний „{0}“ не знайдений").format(self.responsible))
        if state != "working":
            frappe.throw(_("Відповідальний не працює: співробітник звільнений або не прийнятий"))

    def check_amount_and_date(self):
        if flt(self.get("expected_amount")) < 0:
            frappe.throw(_("Очікувана сума не може бути від'ємною"))
        if self.get("expected_close_date") and self._changed("expected_close_date"):
            created = getdate(self.get("created_on") or now_datetime())
            if getdate(self.expected_close_date) < created:
                frappe.throw(_("Очікувана дата угоди раніша за дату створення"))

    def _is_lost(self):
        if self.get("status") == "lost":
            return True
        return bool(self.get("stage")) and frappe.db.get_value("Lead Stage", self.stage, "stage_kind") == "lost"

    def check_lost_reason(self):
        if self._is_lost() and not (self.get("lost_reason") or "").strip():
            frappe.throw(_("Вкажіть причину втрати"))

    def check_restore(self):
        """Back from «Перетворений» / «Втрачений» to an open lead — only the head («Відновити»)."""
        before = self.get_doc_before_save()
        if before is None or before.get("status") not in CLOSED_STATUSES:
            return
        if self.get("status") in CLOSED_STATUSES or _is_full_access(frappe.session.user):
            return
        if self.get("status") != before.get("status"):
            frappe.throw(_("Відновити ліда може лише керівник"), frappe.PermissionError)

    def warn_duplicates(self):
        """A1: similar leads by phone / e-mail / name — a warning only, never blocks."""
        if not self.is_new():
            return
        phone, email = self._contact_values()
        found = set()
        digits = ci.phone_digits({"type": "phone", "presentation": phone}) if phone else ""
        if digits:
            found.update(frappe.get_all(
                "Contact Info", filters={"owner_type": OWNER_TYPE, "phone_digits": digits},
                pluck="owner", ignore_permissions=True))
        if email:
            found.update(frappe.db.sql_list(
                "select owner from `tabContact Info` where owner_type = %s and type = 'email' "
                "and lower(presentation) = %s", (OWNER_TYPE, email.lower())))
        found.update(frappe.db.sql_list(
            "select name from `tabLead` where lower(lead_name) = %s", self.lead_name.lower()))
        found.discard(self.name)
        for lead in sorted(found):
            link = frappe.utils.get_link_to_form("Lead", lead)
            frappe.msgprint(_("Можливий дубль: {0}").format(link), indicator="orange", alert=True)

    def onload(self):
        """The register is the only storage: show its first phone and e-mail."""
        for field, value in self._registry_values().items():
            self.set(field, value)

    def on_update(self):
        self._sync_contacts()

    def on_trash(self):
        frappe.db.delete("Contact Info", {"owner_type": OWNER_TYPE, "owner": self.name})

    def _rows(self, type_):
        return frappe.get_all(
            "Contact Info",
            filters={"owner_type": OWNER_TYPE, "owner": self.name, "type": type_},
            fields=["name", "presentation"],
            order_by="line_no asc",
            limit_page_length=1,
        )

    def _registry_values(self):
        values = {}
        for field, (_kind, type_) in MAIN_CONTACTS.items():
            rows = self._rows(type_)
            values[field] = rows[0].presentation if rows else ""
        return values

    def _sync_contacts(self):
        """Write main_phone / main_email into the register (after the lead is saved)."""
        for field, (kind, type_) in MAIN_CONTACTS.items():
            value = (self.get(field) or "").strip()
            if not value:
                # an empty column means "not edited": the register is not touched
                continue
            rows = self._rows(type_)
            digits = ci.phone_digits({"type": type_, "presentation": value}) if type_ == "phone" else ""
            if type_ == "email":
                value = value.lower()
            if rows:
                frappe.db.set_value(
                    "Contact Info", rows[0].name,
                    {"presentation": value, "phone_digits": digits},
                )
            else:
                frappe.get_doc({
                    "doctype": "Contact Info",
                    "owner_type": OWNER_TYPE,
                    "owner": self.name,
                    "line_no": ci.next_line_no(OWNER_TYPE, self.name),
                    "kind": kind,
                    "type": type_,
                    "presentation": value,
                    "phone_digits": digits,
                }).insert(ignore_permissions=True)
            # no second primary storage: the Lead column stays empty
            frappe.db.set_value(self.doctype, self.name, field, "", update_modified=False)

    # ---- A2. Перетворення на контрагента ----

    def convert_to_counterparty(self):
        """One transaction: counterparty, contact person, contact info, links, status, register.

        The lead row is locked, so two concurrent calls cannot create two counterparties;
        a repeated call returns the counterparty created before. Any failure rolls back all steps.
        """
        row = frappe.db.sql(
            "select `counterparty`, `status` from `tabLead` where `name` = %s for update", self.name)
        if not row:
            frappe.throw(_("Лід не знайдено"), frappe.DoesNotExistError)
        if row[0][0]:
            self.reload()
            return row[0][0]
        if row[0][1] == "lost":
            frappe.throw(_("Втрачений лід не можна перетворити на контрагента"))
        self.reload()
        self.check_conversion_possible()
        frappe.db.savepoint(SAVEPOINT)
        try:
            counterparty = self._create_counterparty()
            contact = self._create_contact_person(counterparty)
            self._copy_contact_info(counterparty, contact)
            self._link_events_and_tasks(counterparty)
            self._finish_conversion(counterparty)
        except Exception:
            frappe.db.rollback(save_point=SAVEPOINT)
            raise
        self.reload()
        return counterparty

    def check_conversion_possible(self):
        phone, email = self._contact_values()
        if not phone and not email:
            frappe.throw(_("Вкажіть телефон або e-mail ліда"))
        if not self.get("lead_name"):
            frappe.throw(_("Не заповнено поле „Найменування“"))

    def _create_counterparty(self):
        # EDRPOU / ITN / address are not carried over: the lead has none; a sole proprietor
        # is corrected manually, so the kind follows is_company only
        values = {
            "doctype": "Counterparty",
            "counterparty_name": self.lead_name,
            "counterparty_kind": "legal_entity" if cint(self.get("is_company")) else "individual",
            "is_customer": 1,
            "comment": self.get("comment") or "",
        }
        meta = frappe.get_meta("Counterparty")
        if meta.has_field("lead_source"):
            values["lead_source"] = self.source
        if meta.has_field("responsible"):
            values["responsible"] = self.responsible
        doc = frappe.get_doc(values)
        doc.flags.ignore_permissions = True
        doc.insert()
        return doc.name

    def _create_contact_person(self, counterparty):
        name = (self.get("contact_name") or "").strip() if cint(self.get("is_company")) else ""
        doc = frappe.get_doc({
            "doctype": "Contact Person",
            "contact_name": name or self.lead_name,
            "counterparty": counterparty,
            "position": self.get("position") or "",
            "is_main": 1,
        })
        doc.flags.ignore_permissions = True
        doc.insert()
        return doc.name

    def _copy_contact_info(self, counterparty, contact):
        rows = frappe.get_all(
            "Contact Info", filters={"owner_type": OWNER_TYPE, "owner": self.name},
            fields=["*"], order_by="line_no asc")
        service = {"name", "owner", "creation", "modified", "modified_by", "docstatus", "idx",
                   "owner_type", "line_no", "parent", "parenttype", "parentfield"}
        for owner_type, owner, only_personal in (
            ("counterparty", counterparty, False), ("contact_person", contact, True),
        ):
            line_no = 0
            for row in rows:
                if only_personal and row.type not in ("phone", "email"):
                    continue
                line_no += 1
                values = {k: v for k, v in row.items() if k not in service}
                values.update({"doctype": "Contact Info", "owner_type": owner_type,
                               "owner": owner, "line_no": line_no})
                frappe.get_doc(values).insert(ignore_permissions=True)

    def _link_events_and_tasks(self, counterparty):
        for doctype in ("CRM Event", "Task Entry"):
            frappe.db.set_value(
                doctype, {"lead": self.name}, "counterparty", counterparty, update_modified=False)

    def _finish_conversion(self, counterparty):
        won = frappe.get_all(
            "Lead Stage", filters={"stage_kind": "won", "is_inactive": 0},
            pluck="name", order_by="sort_order asc", limit_page_length=1)
        if not won:
            frappe.throw(_("Не знайдено етап воронки „Виграно“"))
        previous = self.get("stage")
        now = now_datetime()
        frappe.db.set_value("Lead", self.name, {
            "status": "converted", "stage": won[0], "counterparty": counterparty,
            "converted_on": now, "last_activity": now,
        }, update_modified=True)
        frappe.get_doc({
            "doctype": "Lead Stage Register",
            "period": now,
            "lead": self.name,
            "stage": won[0],
            "previous_stage": previous,
            "status": "converted",
            "responsible": self.get("responsible"),
            "expected_amount": self.get("expected_amount"),
            "source": self.get("source"),
            "author": frappe.session.user,
        }).insert(ignore_permissions=True)
