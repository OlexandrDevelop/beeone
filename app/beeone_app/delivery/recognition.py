# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Recognition of the transfers of a delivery service in the bank statement (docs/доставка/гроші-і-проводки.md,
«Розпізнавання у банківській виписці»; step 3.4 of the bank exchange).

The payer is the service (its intermediary counterparty), the numbers of the waybills are taken from the purpose by the pattern
`\\b(?:20|59)\\d{12}\\b` — not by the words of the template of Nova Poshta. The amount of the line A must be at most the Σ cod
S of the found waybills and at most 5 % below it (`delivery_reconcile_tolerance`); the difference is the commission, split
in proportion to the amounts by the method of the largest remainder, to the kopeck.
"""

import re
from decimal import ROUND_DOWN, Decimal

import frappe
from frappe.utils import flt

from beeone_app.delivery import constants as k

NUMBER = re.compile(k.WAYBILL_NUMBER_RE)
KIND = "from_delivery_service"


def extract_numbers(purpose):
    """The numbers of the waybills of a purpose (a break or a space inside a number is removed first), no duplicates."""
    text = re.sub(r"(?<=\d)[\s\-]+(?=\d)", "", purpose or "")
    return list(dict.fromkeys(NUMBER.findall(text)))


def split_by_cents(total, weights):
    """The total split in proportion to the weights, the rest of the kopecks to the largest remainders."""
    cents = int((Decimal(str(total)) * 100).to_integral_value())
    weights = [Decimal(str(w)) for w in weights]
    whole = sum(weights)
    if not whole or not cents:
        return [0.0] * len(weights)
    raw = [Decimal(cents) * w / whole for w in weights]
    parts = [int(r.to_integral_value(rounding=ROUND_DOWN)) for r in raw]
    order = sorted(range(len(raw)), key=lambda i: (raw[i] - parts[i], -i), reverse=True)
    for i in order[: cents - sum(parts)]:
        parts[i] += 1
    return [p / 100 for p in parts]


def find_provider(line, organization):
    """The enabled service whose intermediary pays the line: by the code (ЄДРПОУ), by the IBAN, by the counterparty."""
    code = (line.get("counterparty_code") or "").strip()
    iban = re.sub(r"\s+", "", line.get("counterparty_iban") or "").upper()
    for provider in frappe.get_all(k.PROVIDER, filters={"enabled": 1, "counterparty": ["is", "set"]}, fields=["name", "counterparty"]):
        edrpou = frappe.db.get_value("Counterparty", provider.counterparty, "edrpou")
        if code and edrpou and code == edrpou:
            return provider
        if line.get("counterparty") and line.counterparty == provider.counterparty:
            return provider
        if iban and frappe.db.exists("Bank Account", {"owner_type": "counterparty", "owner": provider.counterparty, "iban": iban}):
            return provider
    return None


def recognize(line, organization):
    """-> None (not a transfer of a service) or {"provider", "counterparty", "contract", "rows", "ok", "note", "found", "difference"}."""
    from beeone_app.company.settings import is_enabled

    if not is_enabled(k.OPTION) or flt(line.get("amount")) <= 0 or not organization:
        return None
    provider = find_provider(line, organization)
    if not provider:
        return None
    numbers = extract_numbers(line.get("payment_purpose"))
    found, notes = [], []
    for number in numbers:
        waybill = frappe.db.get_value(
            k.WAYBILL, {"number": number, "organization": organization, "provider": provider.name, "state": k.RECEIVED, "cod_enabled": 1, "docstatus": 1},
            ["name", "cod_amount", "setting"], as_dict=True)
        from beeone_app.delivery.settlement import debt_of

        if not waybill or debt_of(waybill.name) <= 0:
            notes.append(f"ЕН {number} не знайдено / уже закрито")
            continue
        found.append(waybill)
    result = {"provider": provider.name, "counterparty": provider.counterparty, "rows": [], "ok": False, "note": "; ".join(notes), "found": 0,
              "difference": 0, "contract": None}
    if found:
        setting = frappe.db.get_value(k.SETTING, found[0].setting, ["contract"], as_dict=True)
        result["contract"] = setting.contract if setting else None
    total = round(sum(flt(w.cod_amount) for w in found), 2)
    amount = flt(line.amount)
    result["found"] = total
    if not found:
        result["note"] = (result["note"] + "; " if result["note"] else "") + "Номерів ЕН у призначенні платежу не знайдено"
        return result
    difference = round(total - amount, 2)
    result["difference"] = difference
    if difference < -0.005 or difference > total * k.RECONCILE_TOLERANCE + 0.005:
        result["note"] = (result["note"] + "; " if result["note"] else "") + (
            f"Знайдено ЕН: {', '.join(frappe.db.get_value(k.WAYBILL, w.name, 'number') for w in found)}; сума {total}, платіж {amount}, різниця {difference}")
        result["candidates"] = [w.name for w in found]
        return result
    commissions = split_by_cents(difference, [flt(w.cod_amount) for w in found])
    for waybill, commission in zip(found, commissions):
        cod = flt(waybill.cod_amount)
        result["rows"].append({"waybill": waybill.name, "number": frappe.db.get_value(k.WAYBILL, waybill.name, "number"), "cod_amount": cod,
                               "commission": commission, "delivery_fee": 0, "net_amount": round(cod - commission, 2)})
    result["ok"] = True
    return result


def fill_receipt(doc, line):
    """The header and the breakdown of a «Надходження на рахунок» created from a recognized line."""
    organization = frappe.db.get_value("Bank Account", line.bank_account, "owner")
    result = recognize(line, organization)
    if not result or not result["ok"]:
        frappe.throw("Переказ служби доставки не розпізнано: розподіліть суму вручну в документі")
    doc.delivery_provider, doc.delivery_contract, doc.counterparty = result["provider"], result["contract"], result["counterparty"]
    doc.set("delivery_breakdown", [])
    for row in result["rows"]:
        doc.append("delivery_breakdown", row)
    return result
