# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Lease Agreement catalog (MAI-014).

Lease agreements where the organization is the lessee (docs/майно/договори-оренди.md).
Structure only: conditional mandatory fields are declared in the DocType
(mandatory_depends_on); checks, the schedule calculation (A1, MAI-016) is in lease_math.py.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate

from beeone_app.assets import enums
from beeone_app.core.catalog import HiveFirmCatalog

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
        self.check_contract()
        self.check_asset()
        self.check_terms()
        self.check_schedule()
        self.check_kind_locked()
        self.check_deletion_mark()
        self.recalculate_schedule()

    def check_contract(self):
        """The contract belongs to the lessor, one contract — one lease; the organization is the contract's one."""
        if not self.contract:
            return
        values = frappe.db.get_value(
            "Counterparty Contract", self.contract, ["counterparty", "organization"], as_dict=True
        )
        if not values:
            return
        if values.counterparty != self.counterparty:
            frappe.throw(_("Договір {0} не належить орендодавцю {1}").format(self.contract, self.counterparty))
        other = frappe.db.get_value(DOCTYPE, {"contract": self.contract, "name": ["!=", self.name or ""]}, "name")
        if other:
            frappe.throw(_("Для договору {0} вже є договір оренди {1}").format(self.contract, other))
        self.organization = values.organization

    def check_asset(self):
        """The asset is not accepted yet (when chosen now) and is used by one lease only."""
        if not self.asset:
            return
        before = self.get_doc_before_save()
        if not before or before.asset != self.asset:
            if frappe.db.get_value("Fixed Asset", self.asset, "asset_state") != "not_accepted":
                frappe.throw(_("Майно {0} уже прийнято до обліку").format(self.asset))
        other = frappe.db.get_value(DOCTYPE, {"asset": self.asset, "name": ["!=", self.name or ""]}, "name")
        if other:
            frappe.throw(_("Майно {0} уже використано в договорі оренди {1}").format(self.asset, other))

    def check_terms(self):
        if self.start_date and self.end_date and getdate(self.end_date) < getdate(self.start_date):
            frappe.throw(_("Кінець оренди раніше початку"))
        if self.lease_kind == "operating":
            if flt(self.off_balance_value) <= 0:
                frappe.throw(_("Не вказано вартість об'єкта для позабалансового обліку"))
            if flt(self.monthly_rent) <= 0:
                frappe.throw(_("Не вказано орендну плату"))
            if not self.income_expense_item:
                frappe.throw(_("Не вказано статтю доходів і витрат"))
        else:
            if flt(self.fair_value) < 0:
                frappe.throw(_("Справедлива вартість не може бути від'ємною"))
            if not 0 <= flt(self.discount_rate) <= 100:
                frappe.throw(_("Ставка дисконтування від 0 до 100 %"))

    def check_schedule(self):
        """Rows: date within (start_date; end_date], no repeated dates, amount > 0, rows of posted periods unchanged."""
        if self.lease_kind != "finance":
            return
        seen = set()
        start = getdate(self.start_date) if self.start_date else None
        end = getdate(self.end_date) if self.end_date else None
        for row in self.schedule or []:
            if row.payment_date:
                day = getdate(row.payment_date)
                if (start and day <= start) or (end and day > end):
                    frappe.throw(_("Рядок {0}: дата поза строком оренди").format(row.idx))
                if day in seen:
                    frappe.throw(_("Рядок {0}: дата повторюється").format(row.idx))
                seen.add(day)
            if flt(row.amount) <= 0:
                frappe.throw(_("Рядок {0}: сума має бути більше нуля").format(row.idx))
        self.check_locked_rows()

    def check_locked_rows(self):
        before = self.get_doc_before_save()
        if not before or not before.schedule:
            return
        from beeone_app.assets import lease_state

        received = any(kind == "receipt" for kind, _row in lease_state.events(self.name))
        current = {(str(getdate(r.payment_date)), flt(r.amount)) for r in self.schedule if r.payment_date}
        for row in before.schedule:
            locked = received or lease_state.accrued_in_month(self.name, row.payment_date)
            if locked and (str(getdate(row.payment_date)), flt(row.amount)) not in current:
                frappe.throw(
                    _("Рядок {0}: за датою проведено нарахування або отримання, рядок змінити не можна").format(row.idx)
                )

    def check_kind_locked(self):
        before = self.get_doc_before_save()
        if not before or before.lease_kind == self.lease_kind:
            return
        if self.has_posted_documents():
            frappe.throw(_("За договором є проведені документи: вид оренди змінити не можна"))

    def has_posted_documents(self):
        from beeone_app.assets import lease_state

        if lease_state.events(self.name):
            return True
        return bool(
            frappe.db.sql(
                """select 1 from "tabRent Accrual" a
                join "tabRent Accrual Row" r on r.parent = a.name and r.parenttype = 'Rent Accrual'
                where r.lease = %s and a.docstatus = 1 limit 1""",
                (self.name,),
            )
        )

    def check_deletion_mark(self):
        if not self.deletion_mark:
            return
        before = self.get_doc_before_save()
        if before and before.deletion_mark:
            return
        from beeone_app.assets import lease_state

        if lease_state.open_receipt(self.name):
            frappe.throw(_("Майно за договором не повернено"))

    def recalculate_schedule(self):
        """Algorithm A1 (beeone_app.assets.lease_math) for a finance lease."""
        from beeone_app.assets.doctype.lease_agreement.lease_agreement_form import recalculate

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
    from beeone_app.assets import lease_state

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
