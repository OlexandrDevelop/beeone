# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Checkbox ReceiptImporter (ROZ-032): the answers of Checkbox in the neutral form of the platform, no network.

Single source of truth: docs/роздріб/перерахування.md, docs/роздріб/фіскальні-пристрої.md.
The exchange format is the one accepted in tasks/роздріб/ROZ-032-prov-checkbox-importer.md.
"""

from frappe.beeone.providers.fiscal import CARD, CASH, RETURN, SELL, FiscalError, ReceiptImporter
from frappe.utils import cint

TYPES = {"SELL": SELL, "RETURN": RETURN}
PAYMENTS = {"CASH": CASH, "CASHLESS": CARD}


class CheckboxImporter(ReceiptImporter):
    name = "checkbox"

    def normalize_receipt(self, raw: dict) -> dict:
        receipt_id = raw.get("id")
        kind = TYPES.get(raw.get("type"))
        if kind is None:
            raise FiscalError(f"Receipt {receipt_id}: unknown type {raw.get('type')}")
        payments = {CASH: 0, CARD: 0}
        for payment in raw.get("payments") or []:
            key = PAYMENTS.get(payment.get("type"))
            if key is None:
                raise FiscalError(f"Receipt {receipt_id}: unknown payment {payment.get('type')}")
            payments[key] += cint(payment.get("value"))
        goods = [
            {"code": (line.get("good") or {}).get("code"), "quantity": cint(line.get("quantity")), "price": cint(line.get("price"))}
            for line in raw.get("goods") or []
        ]
        return {
            "id": receipt_id,
            "kind": kind,
            "shift": (raw.get("shift") or {}).get("id"),
            "fiscal_code": raw.get("fiscal_code"),
            "fiscal_datetime": raw.get("fiscal_date"),
            "total": cint(raw.get("total_sum")),
            "payments": payments,
            "goods": goods,
        }

    def normalize_z_report(self, raw: dict) -> dict:
        shift = raw.get("shift") or {}
        out = {
            "id": raw.get("id"),
            "serial": raw.get("serial"),
            "opened_at": shift.get("opened_at"),
            "closed_at": shift.get("closed_at"),
            "sell_cash": 0,
            "sell_card": 0,
            "return_cash": 0,
            "return_card": 0,
        }
        for payment in raw.get("payments") or []:
            key = PAYMENTS.get(payment.get("type"))
            if key is None:
                raise FiscalError(f"Z report {raw.get('id')}: unknown payment {payment.get('type')}")
            out[f"sell_{key}"] += cint(payment.get("sell_sum"))
            out[f"return_{key}"] += cint(payment.get("return_sum"))
        return out
