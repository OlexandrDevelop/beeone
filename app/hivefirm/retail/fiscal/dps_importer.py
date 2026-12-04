# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""ReceiptImporter of the DPS software cash register, PRRO (ROZ-036): receipts and Z reports into the neutral form.

Single source of truth: docs/роздріб/перерахування.md, docs/роздріб/фіскальні-пристрої.md.
Registered as `registry.IMPORTERS["dps_prro"]`. It does not call the network: the answer of the service is a parameter.
Money is in minor units, quantity in thousandths, as in the contract; the values are passed through as integers.
"""

from frappe.beeone.providers.fiscal import CARD, CASH, RETURN, SELL, FiscalError, ReceiptImporter
from frappe.utils import cint

DOC_TYPES = {"Sale": SELL, "Return": RETURN}
PAY_TYPES = {"Cash": CASH, "Card": CARD}


class DpsImporter(ReceiptImporter):
    name = "dps_prro"

    def normalize_receipt(self, raw):
        receipt_id = raw.get("Id")
        doc_type = raw.get("DocType")
        if doc_type not in DOC_TYPES:
            raise FiscalError(f"Receipt {receipt_id}: unknown type {doc_type}")
        payments = {CASH: 0, CARD: 0}
        for pay in raw.get("Pay") or []:
            kind = PAY_TYPES.get(pay.get("Type"))
            if kind is None:
                raise FiscalError(f"Receipt {receipt_id}: unknown payment {pay.get('Type')}")
            payments[kind] += cint(pay.get("Sum"))
        return {
            "id": receipt_id,
            "kind": DOC_TYPES[doc_type],
            "shift": raw.get("ShiftId"),
            "fiscal_code": raw.get("FiscalCode"),
            "fiscal_datetime": raw.get("FiscalDate"),
            "total": cint(raw.get("Total")),
            "payments": payments,
            "goods": [
                {"code": row.get("Code"), "quantity": cint(row.get("Qty")), "price": cint(row.get("Price"))}
                for row in raw.get("Rows") or []
            ],
        }

    def normalize_z_report(self, raw):
        return {
            "id": raw.get("ZNumber"),
            "serial": raw.get("SerialNumber"),
            "opened_at": raw.get("OpenedAt"),
            "closed_at": raw.get("ClosedAt"),
            "sell_cash": cint(raw.get("SellCash")),
            "sell_card": cint(raw.get("SellCard")),
            "return_cash": cint(raw.get("ReturnCash")),
            "return_card": cint(raw.get("ReturnCard")),
        }
