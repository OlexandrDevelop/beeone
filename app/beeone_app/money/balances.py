# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Control of negative balances of the register «Cash Balance» (GRO-300)."""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core import balances as core_balances

REGISTER = "Cash Balance"
# the kind is a part of the key: a cash box and a bank account may have the same number (docs/гроші/регістр-грошові-кошти.md:32 —
# the balance is controlled by the cash box / account)
KEY_DIMENSIONS = ("organization", "cash_kind", "cash_account", "currency")
RESOURCE = "amount_currency"
RIGHT = "Проводити з від'ємними залишками грошей"
RIGHT_ROLE = "Керівник"


def allow():
    """The right «Проводити з від'ємними залишками грошей» is held by the role «Керівник» (Frappe has no inheritance)."""
    return RIGHT_ROLE in frappe.get_roles()


def _account_label(row, key):
    """«Каса К1» / «Рахунок Р1»: the kind of the account and its title."""
    kind = row.get("cash_kind")
    account_type = row.get("cash_account_type")
    account = key[2]
    name = account
    if account_type and account:
        meta = frappe.get_meta(account_type)
        title = meta.title_field and frappe.db.get_value(account_type, account, meta.title_field)
        name = title or account
    if not kind:
        kind = "bank" if account_type and "bank" in account_type.lower() else "cash"
    return f"{_('Рахунок') if kind == 'bank' else _('Каса')} {name}"


def check_cash_balance(doc, movements, unposting_message=None):
    """Check the keys (organization, cash_account, currency) changed by `doc`; `movements` are its rows for the register.

    Only `amount_currency` is controlled; `amount` is not. Only keys whose net `amount_currency` is an expense are
    checked (a receipt is always fine). The register is already written when the check runs, so the balance before
    the document is the balance after it plus the expense of the document. On cancelling a posting the sign flips; `unposting_message` (with {0} = the account) then replaces the text of the refusal.
    """
    unposting = doc.docstatus == 2
    changes = {}
    sample = {}
    for row in movements or []:
        key = tuple((row.get(d) or None) for d in KEY_DIMENSIONS)
        changes[key] = changes.get(key, 0.0) + flt(row.get(RESOURCE))
        sample.setdefault(key, row)

    for key, net in changes.items():
        net = -net if unposting else net
        expense = flt(-net, 2)
        if expense <= 0:
            continue
        filters = {d: v for d, v in zip(KEY_DIMENSIONS, key, strict=True) if v}
        rows = core_balances.current_balance(REGISTER, filters=filters, lock=True, resources=[RESOURCE])
        after = sum(flt(r.get(RESOURCE)) for r in rows)
        if after >= 0:
            continue
        template = unposting_message if unposting and unposting_message else _("Недостатньо коштів у {0}: залишок {1} {3}, потрібно {2} {3}")
        message = template.format(
            _account_label(sample[key], key),
            f"{flt(after + expense, 2):.2f}",
            f"{expense:.2f}",
            key[3],
        )
        # an unposting with its own text is refused whatever the right: the money of the receiver is already spent
        core_balances.check_negative(REGISTER, KEY_DIMENSIONS, RESOURCE, message, allow=None if template is unposting_message else allow, keys=[filters])
