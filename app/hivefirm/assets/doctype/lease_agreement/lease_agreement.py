# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Lease Agreement catalog (MAI-014).

Lease agreements where the organization is the lessee (docs/майно/договори-оренди.md).
Structure only: conditional mandatory fields are declared in the DocType
(mandatory_depends_on); checks, the schedule calculation (A1, MAI-016) is in lease_math.py.
"""

import frappe
from frappe import _

from hivefirm.assets import enums
from hivefirm.core.catalog import HiveFirmCatalog

DOCTYPE = "Lease Agreement"


class LeaseAgreement(HiveFirmCatalog):
    def autoname(self):
        self.assign_code()
        self.name = self.code

    def before_insert(self):
        self.assign_code()

    def assign_code(self):
        if self.code:
            return
        top = frappe.db.sql(
            """select max(code) from "tabLease Agreement" where code ~ '^[0-9]+$'"""
        )[0][0]
        self.code = f"{int(top or 0) + 1:08d}"

    def validate(self):
        super().validate()
        if not self.lease_kind:
            self.lease_kind = enums.default("lease_kind")
        if self.lease_kind not in enums.ids("lease_kind"):
            frappe.throw(_("Невідомий вид оренди"))
        self.fill_title()
        self.recalculate_schedule()

    def recalculate_schedule(self):
        """Algorithm A1 (hivefirm.assets.lease_math) for a finance lease."""
        from hivefirm.assets.doctype.lease_agreement.lease_agreement_form import recalculate

        recalculate(self)

    def fill_title(self):
        self.title = (self.title or "").strip()
        if self.title:
            return
        number = frappe.db.get_value("Counterparty Contract", self.contract, "contract_number") if self.contract else ""
        lessor = frappe.db.get_value("Counterparty", self.counterparty, "counterparty_name") if self.counterparty else ""
        parts = [enums.label("lease_kind", self.lease_kind), lessor or self.counterparty, number]
        self.title = " ".join(p for p in parts if p)[:150]


# --- Forms (MAI-018): state of the lease, commands «Отримати майно» / «Повернути майно» ---

NOT_RECEIVED = "not_received"
LEASED = "leased"
RETURNED = "returned"
STATE_LABELS = {NOT_RECEIVED: "Не отримано", LEASED: "В оренді", RETURNED: "Повернено"}


def lease_agreement_state(lease) -> str:
    """«Не отримано» without posted receipts, «В оренді» while the last posted receipt has no return, else «Повернено»."""
    from hivefirm.assets import lease_state

    if lease_state.open_receipt(lease):
        return LEASED
    return RETURNED if lease_state.events(lease) else NOT_RECEIVED


@frappe.whitelist()
def get_states(names):
    """States of the leases shown in the list: {name: {"state": id, "label": text}}."""
    frappe.has_permission(DOCTYPE, "read", throw=True)
    if isinstance(names, str):
        names = frappe.parse_json(names)
    result = {}
    for name in names or []:
        state = lease_agreement_state(name)
        result[name] = {"state": state, "label": _(STATE_LABELS[state])}
    return result


@frappe.whitelist()
def get_command_state(name):
    """What the form commands may do: {"state", "lease_kind", "can_receive", "can_return"}."""
    frappe.has_permission(DOCTYPE, "read", throw=True)
    state = lease_agreement_state(name)
    kind = frappe.db.get_value(DOCTYPE, name, "lease_kind")
    return {
        "state": state,
        "lease_kind": kind,
        "can_receive": state != LEASED,
        "can_return": kind == "operating" and state == LEASED,
    }


def _new_document(doctype, lease):
    organization = frappe.db.get_value(DOCTYPE, lease, "organization")
    doc = frappe.new_doc(doctype)
    doc.lease = lease
    doc.organization = organization
    return doc


@frappe.whitelist()
def make_receipt(name):
    """Command «Отримати майно»: a new unsaved Leased Asset Receipt for the lease."""
    frappe.has_permission("Leased Asset Receipt", "create", throw=True)
    doc = _new_document("Leased Asset Receipt", name)
    doc.operation_kind = frappe.db.get_value(DOCTYPE, name, "lease_kind")
    return doc.as_dict()


@frappe.whitelist()
def make_return(name):
    """Command «Повернути майно»: a new unsaved Leased Asset Return, operating lease in the state «В оренді» only."""
    frappe.has_permission("Leased Asset Return", "create", throw=True)
    if frappe.db.get_value(DOCTYPE, name, "lease_kind") != "operating":
        frappe.throw(_("Повернення з оренди доступне лише для операційної оренди"))
    if lease_agreement_state(name) != LEASED:
        frappe.throw(_("Майно за договором не отримано або вже повернено"))
    return _new_document("Leased Asset Return", name).as_dict()


@frappe.whitelist()
def active_filter(on_date=None):
    """«Діючі»: filters of the leases whose period contains the date (today by default)."""
    day = frappe.utils.getdate(on_date) if on_date else frappe.utils.getdate()
    return [[DOCTYPE, "start_date", "<=", str(day)], [DOCTYPE, "end_date", ">=", str(day)]]
