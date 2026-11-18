# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Vchasno.Kasa ReceiptImporter (ROZ-034): the answers of Vchasno.Kasa in the neutral form of the platform, no network.

Single source of truth: docs/роздріб/перерахування.md, docs/роздріб/фіскальні-пристрої.md.
The exchange format is the one given in tasks/роздріб/ROZ-034-prov-vchasno-importer.md.
"""

from frappe.beeone.providers.fiscal import CARD, CASH, RETURN, SELL, FiscalError, ReceiptImporter
from frappe.utils import cint

TYPES = {1: SELL, 2: RETURN}
PAYMENTS = {0: CASH, 1: CARD}


class VchasnoImporter(ReceiptImporter):
    name = "vchasno_kasa"

    def normalize_receipt(self, raw: dict) -> dict:
        receipt_id = raw.get("id")
        kind = TYPES.get(raw.get("doctype"))
        if kind is None:
            raise FiscalError(f"Receipt {receipt_id}: unknown type {raw.get('doctype')}")
        payments = {CASH: 0, CARD: 0}
        for payment in raw.get("pays") or []:
            key = PAYMENTS.get(payment.get("type"))
            if key is None:
                raise FiscalError(f"Receipt {receipt_id}: unknown payment {payment.get('type')}")
            payments[key] += cint(payment.get("sum"))
        goods = [
            {"code": row.get("code"), "quantity": cint(row.get("cnt")), "price": cint(row.get("price"))}
            for row in raw.get("rows") or []
        ]
        return {
            "id": receipt_id,
            "kind": kind,
            "shift": raw.get("shift_id"),
            "fiscal_code": raw.get("fiscal_code"),
            "fiscal_datetime": raw.get("fiscal_datetime"),
            "total": cint(raw.get("sum")),
            "payments": payments,
            "goods": goods,
        }

    def normalize_z_report(self, raw: dict) -> dict:
        sell = raw.get("sell") or {}
        back = raw.get("return") or {}
        return {
            "id": raw.get("id"),
            "serial": raw.get("serial"),
            "opened_at": raw.get("opened_at"),
            "closed_at": raw.get("closed_at"),
            "sell_cash": cint(sell.get("cash")),
            "sell_card": cint(sell.get("card")),
            "return_cash": cint(back.get("cash")),
            "return_card": cint(back.get("card")),
        }
