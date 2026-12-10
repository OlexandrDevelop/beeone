# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Page «Масове налаштування умов оплати» (T-2779).

Source of truth: docs/взаєморозрахунки/масове-налаштування-умов-оплати.md. The contracts are chosen by the counterparty,
the segment, the kind, the settlement currency and the organization; one step assigns the payment terms and adds or
changes the credit line in the chosen currency. `preview` shows what changes and writes nothing; `apply` saves every
contract separately (an error of one does not stop the others), with every check of the contract.
"""

import json

import frappe
from frappe import _

from beeone_app.counterparties import credit_lines

ALLOWED_ROLES = {"System Manager", "Адміністратор", "Керівник"}
SELECTION = ("counterparty", "segment", "contract_kind", "settlement_currency", "organization")
LINE_VALUES = ("credit_limit", "control_overdue", "allowed_overdue_days", "control_mode", "valid_from", "valid_to")
CONTRACT = "Counterparty Contract"


def _check_permission():
    if frappe.session.user != "Administrator" and not ALLOWED_ROLES & set(frappe.get_roles()):
        frappe.throw(_("Немає прав на масове налаштування умов оплати"), frappe.PermissionError)


def _parse(value) -> dict:
    if isinstance(value, str):
        value = json.loads(value or "{}")
    return frappe._dict(value or {})


def _contracts(selection) -> list:
    if not any(selection.get(field) for field in SELECTION):
        frappe.throw(_("Задайте хоча б один відбір договорів"))
    filters = {"deletion_mark": 0}
    for field in ("counterparty", "contract_kind", "settlement_currency", "organization"):
        if selection.get(field):
            filters[field] = selection[field]
    if selection.get("segment"):
        members = frappe.get_all(
            "Counterparty Segment Member", filters={"parent": selection.segment, "parenttype": "Counterparty Segment"},
            pluck="counterparty",
        )
        if not members:
            return []
        if selection.get("counterparty") and selection.counterparty not in members:
            return []
        filters.setdefault("counterparty", ["in", members])
    return frappe.get_list(
        CONTRACT, filters=filters, fields=["name", "contract_name", "counterparty", "payment_terms"],
        order_by="counterparty asc, contract_name asc", limit_page_length=0,
    )


def _changes(changes) -> frappe._dict:
    changes = frappe._dict(changes)
    if not changes.get("payment_terms") and not changes.get("currency"):
        frappe.throw(_("Виберіть умови оплати або валюту кредитної лінії"))
    if changes.get("payment_terms") and frappe.db.get_value("Payment Terms", changes.payment_terms, "deletion_mark"):
        frappe.throw(_("Умови оплати „{0}“ позначені на видалення").format(changes.payment_terms))
    if changes.get("currency"):
        changes.control_mode = changes.get("control_mode") or credit_lines.default_mode()
        changes.control_overdue = int(changes.get("control_overdue") or 0)
        changes.allowed_overdue_days = int(changes.get("allowed_overdue_days") or 0)
        changes.credit_limit = float(changes.get("credit_limit") or 0)
        changes.valid_from = changes.get("valid_from") or None
        changes.valid_to = changes.get("valid_to") or None
    return changes


def _title(doctype, name, field):
    return (frappe.db.get_value(doctype, name, field) if name else None) or name or "—"


def _describe(contract, changes) -> list[str]:
    """The texts of what changes in the contract («без змін» when nothing)."""
    result = []
    if changes.get("payment_terms") and contract.payment_terms != changes.payment_terms:
        result.append(
            _("Умови оплати: {0} → {1}").format(
                _title("Payment Terms", contract.payment_terms, "terms_name"), _title("Payment Terms", changes.payment_terms, "terms_name")
            )
        )
    if changes.get("currency"):
        line = frappe.db.get_value(
            credit_lines.LINE_DOCTYPE,
            {"parent": contract.name, "parenttype": CONTRACT, "parentfield": credit_lines.TABLE, "currency": changes.currency},
            list(LINE_VALUES), as_dict=True,
        )
        new = _("ліміт {0}, режим {1}, прострочення {2}").format(
            changes.credit_limit, _(changes.control_mode), changes.allowed_overdue_days if changes.control_overdue else "—"
        )
        if not line:
            result.append(_("Кредитна лінія {0}: додати ({1})").format(changes.currency, new))
        elif any(_same(line.get(field), changes.get(field)) is False for field in LINE_VALUES):
            old = _("ліміт {0}, режим {1}, прострочення {2}").format(
                line.credit_limit, _(line.control_mode or ""), line.allowed_overdue_days if line.control_overdue else "—"
            )
            result.append(_("Кредитна лінія {0}: змінити {1} → {2}").format(changes.currency, old, new))
    return result


def _same(old, new) -> bool:
    if isinstance(new, (int, float)) or isinstance(old, (int, float)):
        return float(old or 0) == float(new or 0)
    return str(old or "") == str(new or "")


@frappe.whitelist()
def preview(selection=None, changes=None) -> list[dict]:
    """What changes per contract of the selection; nothing is written."""
    _check_permission()
    changes = _changes(_parse(changes))
    rows = []
    for contract in _contracts(_parse(selection)):
        texts = _describe(contract, changes)
        rows.append(
            {
                "contract": contract.name,
                "contract_name": contract.contract_name or contract.name,
                "counterparty": contract.counterparty,
                "changes": texts or [_("без змін")],
                "changed": int(bool(texts)),
            }
        )
    return rows


def _apply_one(name, changes) -> bool:
    doc = frappe.get_doc(CONTRACT, name)
    doc.check_permission("write")
    if changes.get("currency"):
        from beeone_app.counterparties.doctype.counterparty_contract.counterparty_contract_form import can_change_credit_limit

        if not can_change_credit_limit() and frappe.session.user != "Administrator":
            frappe.throw(_("Немає права змінювати кредитні лінії договору „{0}“").format(doc.contract_name or name))
    if not _describe(frappe._dict(name=name, payment_terms=doc.payment_terms), changes):
        return False
    if changes.get("payment_terms"):
        doc.payment_terms = changes.payment_terms
    if changes.get("currency"):
        line = next((row for row in doc.get(credit_lines.TABLE) or [] if row.currency == changes.currency), None)
        if not line:
            line = doc.append(credit_lines.TABLE, {"currency": changes.currency})
        for field in LINE_VALUES:
            line.set(field, changes.get(field))
    doc.save()
    return True


@frappe.whitelist()
def apply(selection=None, changes=None) -> dict:
    """Save every contract of the selection separately; {changed, unchanged, errors: [{contract, message}]}."""
    _check_permission()
    changes = _changes(_parse(changes))
    result = {"changed": [], "unchanged": [], "errors": []}
    for contract in _contracts(_parse(selection)):
        savepoint = "payment_terms_bulk_setup"
        frappe.db.savepoint(savepoint)
        try:
            changed = _apply_one(contract.name, changes)
        except Exception as error:
            frappe.db.rollback(save_point=savepoint)
            frappe.clear_messages()
            result["errors"].append({"contract": contract.name, "message": str(error)})
            continue
        result["changed" if changed else "unchanged"].append(contract.name)
    return result
