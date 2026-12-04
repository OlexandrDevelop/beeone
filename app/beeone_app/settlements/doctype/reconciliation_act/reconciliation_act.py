# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Reconciliation Act document (VZR-005): numbering, «Заповнити» (А1) and the totals.

Not posted: it writes no register movements, it reads «Розрахунки з покупцями» and «Розрахунки з постачальниками».
Source of truth: docs/взаєморозрахунки/акт-звірки.md («Підсумки документа», А1).
A debit of ours is a growth of the debt of the counterparty to us (a shipment to a customer; a payment / an advance to a
supplier), a credit — a decrease (a payment from a customer; a receipt from a supplier). So in the register of customers a debt
counts with «+» and an advance with «−»; in the register of suppliers a debt counts with «−» and an advance with «+».
"""

import frappe
from frappe import _
from frappe.utils import flt, formatdate, getdate

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "АЗВ"
# register -> sign of a debt and of an advance in the balance «покупці мінус постачальники»
REGISTERS = {
    "Customer Settlements": {"debt": 1, "advance": -1},
    "Supplier Settlements": {"debt": -1, "advance": 1},
}


class ReconciliationAct(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def get_title(self):
        return f"Акт звірки {self.name} від {formatdate(self.posting_date, 'dd.mm.yyyy')}"

    def validate(self):
        if self.period_from and self.period_to and getdate(self.period_from) > getdate(self.period_to):
            frappe.throw(_("Початок періоду пізніше кінця"))
        self.recalculate()

    def recalculate(self):
        """`our_opening` by the registers, `our_closing` and `difference` by the rows."""
        if self.get("counterparty") and self.get("period_from") and not frappe.flags.get("in_migration_utp"):
            # the acts of the 1С history keep the opening balance of 1С
            self.our_opening = opening_balance(self)
        debit = sum(flt(r.get("our_debit")) for r in self.get("our_records") or [])
        credit = sum(flt(r.get("our_credit")) for r in self.get("our_records") or [])
        self.our_closing = round(flt(self.get("our_opening")) + debit - credit, 2)
        self.difference = round(self.our_closing + flt(self.get("their_closing")), 2)


def _amount_field(doc) -> str:
    """The currency of the reconciliation: the accounting one — `amount`, the one of the contract — `amount_currency`."""
    from beeone_app.company.settings import get_setting

    currency = doc.get("currency")
    return "amount" if not currency or currency == get_setting("accounting_currency") else "amount_currency"


def _conditions(doc, extra):
    conditions, values = ["`organization` = %(organization)s", "`counterparty` = %(counterparty)s"], {
        "organization": doc.organization,
        "counterparty": doc.counterparty,
    }
    if doc.get("contract"):
        conditions.append("`contract` = %(contract)s")
        values["contract"] = doc.contract
    conditions.append(extra)
    return " and ".join(conditions), values


def opening_balance(doc) -> float:
    """The balance of the settlements (customers minus suppliers) before `period_from`."""
    field = _amount_field(doc)
    total = 0.0
    for register, signs in REGISTERS.items():
        where, values = _conditions(doc, "`posting_date` < %(from)s")
        values["from"] = getdate(doc.period_from)
        for settlement_type, amount in frappe.db.sql(
            f"select `settlement_type`, coalesce(sum(`{field}`), 0) from `tab{register}` where {where} group by `settlement_type`", values
        ):
            total += signs.get(settlement_type or "debt", signs["debt"]) * flt(amount)
    return round(total, 2)


def turnover_rows(doc) -> list[dict]:
    """[{date, document_type, document, description, our_debit, our_credit}] — the net turnover of every registrar in the period."""
    field = _amount_field(doc)
    by_registrar: dict[tuple, dict] = {}
    for register, signs in REGISTERS.items():
        where, values = _conditions(doc, "`posting_date` >= %(from)s and `posting_date` <= %(to)s")
        values.update({"from": getdate(doc.period_from), "to": getdate(doc.period_to)})
        for registrar_type, registrar, day, time, settlement_type, amount in frappe.db.sql(
            f"select `registrar_type`, `registrar`, `posting_date`, `posting_time`, `settlement_type`, `{field}` from `tab{register}` where {where}",
            values,
        ):
            row = by_registrar.setdefault((registrar_type, registrar), {"date": day, "time": str(time or ""), "net": 0.0})
            row["net"] += signs.get(settlement_type or "debt", signs["debt"]) * flt(amount)
    rows = []
    for (registrar_type, registrar), info in sorted(by_registrar.items(), key=lambda kv: (kv[1]["date"], kv[1]["time"], kv[0][1] or "")):
        net = round(info["net"], 2)
        if not net or not registrar:
            continue
        rows.append(
            {
                "operation_date": info["date"],
                "document_type": registrar_type,
                "document": registrar,
                "description": f"{_(registrar_type)} № {registrar} від {formatdate(info['date'], 'dd.mm.yyyy')}",
                "our_debit": net if net > 0 else 0,
                "our_credit": -net if net < 0 else 0,
            }
        )
    return rows


@frappe.whitelist()
def fill(doc):
    """The command «Заповнити» (А1): the rows «Дані обліку» and the totals of the given (maybe unsaved) act."""
    doc = frappe.get_doc(frappe.parse_json(doc)) if not isinstance(doc, frappe.model.document.Document) else doc
    for fieldname in ("organization", "counterparty", "period_from", "period_to"):
        if not doc.get(fieldname):
            frappe.throw(_("Не заповнено поле „{0}“").format(_(doc.meta.get_label(fieldname))), frappe.MandatoryError)
    if getdate(doc.period_from) > getdate(doc.period_to):
        frappe.throw(_("Початок періоду пізніше кінця"))
    doc.set("our_records", [])
    for values in turnover_rows(doc):
        doc.append("our_records", values)
    doc.recalculate()
    return {
        "our_records": [row.as_dict() for row in doc.our_records],
        "our_opening": doc.our_opening,
        "our_closing": doc.our_closing,
        "difference": doc.difference,
    }
