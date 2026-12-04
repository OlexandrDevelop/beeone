# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate

MONTHS_GENITIVE = (
    "січня", "лютого", "березня", "квітня", "травня", "червня",
    "липня", "серпня", "вересня", "жовтня", "листопада", "грудня",
)


def _month_label(value):
    d = getdate(value)
    return f"{MONTHS_GENITIVE[d.month - 1]} {d.year}"


def _lock_date(probe, day):
    """The latest closing date that covers `day` for the record (Period Lock records, then the app hook)."""
    organization = probe.get("organization")
    filters = {"organization": organization} if organization else None
    records = frappe.get_all("Period Lock", filters=filters, pluck="lock_date") if filters else []
    if not records:
        records = frappe.get_all("Period Lock", filters=[["organization", "is", "not set"]], pluck="lock_date")
    dates = [getdate(d) for d in records if d and getdate(d) >= day]
    for hook_method in frappe.get_hooks("beeone_lock_date") or []:
        value = frappe.call(hook_method, doc=probe)
        if value and getdate(value) >= day:
            dates.append(getdate(value))
    return max(dates) if dates else None


def _register_matches(reg, fields):
    """True when the stored Register already has the expected header and fields."""
    if (
        reg.register_kind != "Information: Periodic"
        or reg.date_field != "period"
        or reg.registrar_field
        or reg.totals != "None"
    ):
        return False
    keys = ("fieldname", "role", "restrict_rows")
    current = [tuple(cint(row.get(k)) if k == "restrict_rows" else row.get(k) for k in keys) for row in reg.fields]
    expected = [tuple(cint(row.get(k)) if k == "restrict_rows" else row.get(k) for k in keys) for row in fields]
    return current == expected


def _drop_policy_cache():
    if hasattr(frappe.local, "ledger_policy_cache"):
        delattr(frappe.local, "ledger_policy_cache")


def ensure_register():
    """Ensure platform Register document exists and is up to date for Ledger Policy."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    fields = [
        {"doctype": "Register Field", "fieldname": "organization", "role": "Dimension", "restrict_rows": 1},
        {"doctype": "Register Field", "fieldname": "ledger_enabled", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "statement_form", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "result_closing_period", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "comment", "role": "Attribute"},
    ]

    if not frappe.db.exists("Register", "Ledger Policy"):
        reg = frappe.get_doc({
            "doctype": "Register",
            "register_doctype": "Ledger Policy",
            "register_kind": "Information: Periodic",
            "date_field": "period",
            "registrar_field": None,
            "totals": "None",
            "fields": fields,
        })
        reg.flags.ignore_validate = True
        reg.insert(ignore_permissions=True)
    else:
        reg = frappe.get_doc("Register", "Ledger Policy")
        if _register_matches(reg, fields):
            # read path: no save and no DDL (DDL commits and drops the savepoints of the transaction)
            return
        reg.register_kind = "Information: Periodic"
        reg.date_field = "period"
        reg.registrar_field = None
        reg.totals = "None"
        reg.set("fields", fields)
        reg.flags.ignore_validate = True
        reg.save(ignore_permissions=True)

    try:
        from frappe.beeone.registers.indexes import ensure_register_indexes
        ensure_register_indexes(reg)
    except Exception:
        pass
    try:
        from frappe.beeone.registers.meta import clear_cache
        clear_cache()
    except Exception:
        pass


def after_doctype_insert():
    try:
        frappe.db.add_unique("Ledger Policy", ("organization", "period"))
    except Exception:
        pass
    ensure_register()


class LedgerPolicy(Document):
    def load_from_db(self):
        if not self.flags.ignore_permissions and frappe.session.user != "Administrator":
            if not frappe.has_permission(self.doctype, "read", doc=self):
                frappe.throw(_("No permission to read {0}").format(self.name), frappe.PermissionError)
        return super().load_from_db()

    def on_doctype_update(self):
        try:
            frappe.db.add_unique("Ledger Policy", ("organization", "period"))
        except Exception:
            pass
        ensure_register()

    def validate(self):
        if self.period:
            d = getdate(self.period)
            self.period = d.replace(day=1)

        if self.organization and self.period:
            duplicate = frappe.db.exists(
                "Ledger Policy",
                {
                    "organization": self.organization,
                    "period": self.period,
                    "name": ["!=", self.name],
                },
            )
            if duplicate:
                frappe.throw(
                    _("For organization '{0}' policy effective from {1} already exists").format(
                        self.organization, _month_label(self.period)
                    ),
                    frappe.DuplicateEntryError,
                )

        if not (self.organization and self.period):
            return
        self._check_period_open()
        self._check_not_disabled_with_entries()
        self._check_person_kind()
        self._check_required_when_enabled()
        self._warn_mid_year_period_change()

    def _before(self):
        return None if self.is_new() else self.get_doc_before_save()

    def _check_period_open(self):
        """The month of the record must not be in a closed period of the organization."""
        from frappe.beeone.registers import posting

        probe = frappe._dict(
            doctype=self.doctype, organization=self.organization, posting_date=self.period
        )
        if not posting.period_locked(probe):
            return
        lock_date = _lock_date(probe, getdate(self.period))
        frappe.throw(
            _("Cannot change ledger policy for a closed period (until {0})").format(
                lock_date.strftime("%d.%m.%Y") if lock_date else ""
            )
        )

    def _check_not_disabled_with_entries(self):
        before = self._before()
        if not (before and cint(before.ledger_enabled) and not cint(self.ledger_enabled)):
            return
        # the date of the record before the change is the date the entries are looked for from
        start = getdate(before.period)
        if frappe.db.exists("Ledger Entry", {"organization": self.organization, "posting_date": [">=", start]}):
            frappe.throw(
                _("Organization '{1}' has ledger entries since {0}; the ledger cannot be disabled").format(
                    _month_label(start), self.organization
                )
            )

    def _check_person_kind(self):
        kind = frappe.db.get_value("Organization", self.organization, "legal_entity_kind")
        if kind == "individual_entrepreneur" and cint(self.ledger_enabled):
            frappe.throw(_("Statutory ledger is not kept for an individual entrepreneur"))
        if kind == "legal_entity" and not cint(self.ledger_enabled):
            frappe.throw(_("The ledger cannot be disabled for a legal entity"))

    def _check_required_when_enabled(self):
        if not cint(self.ledger_enabled):
            return
        for fieldname in ("statement_form", "result_closing_period"):
            if not self.get(fieldname):
                label = _(self.meta.get_label(fieldname))
                frappe.throw(_("Value missing for: {0}").format(label), frappe.MandatoryError)

    def _warn_mid_year_period_change(self):
        if not cint(self.ledger_enabled) or getdate(self.period).month == 1:
            return
        before = self._before()
        if before:
            previous = before.result_closing_period
        else:
            previous = frappe.db.get_value(
                "Ledger Policy",
                {"organization": self.organization, "period": ["<", self.period]},
                "result_closing_period",
                order_by="period desc",
            )
        if previous and previous != self.result_closing_period:
            frappe.msgprint(
                _("The period changes not from the start of the year; account 79 may have a balance at the end of a quarter"),
                indicator="orange",
            )

    def on_update(self):
        _drop_policy_cache()
        # a rolled back change must not stay in the per-process cache
        frappe.db.after_rollback.add(_drop_policy_cache)
        try:
            from frappe.beeone.registers.meta import clear_cache
            clear_cache()
        except Exception:
            pass

    def on_trash(self):
        if hasattr(frappe.local, "ledger_policy_cache"):
            delattr(frappe.local, "ledger_policy_cache")
        try:
            from frappe.beeone.registers.meta import clear_cache
            clear_cache()
        except Exception:
            pass
