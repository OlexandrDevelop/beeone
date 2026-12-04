# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Debt Offset: behaviour of the tables «Заборгованість покупців» (customer_debts) and «Заборгованість постачальників»
(supplier_debts) — contract, order, settlement document, settlement type, mirror contract, amounts, totals, and the
commands «Заповнити заборгованість» / «Підібрати документи» (VZR-022).

Source of truth: docs/взаєморозрахунки/взаємозалік.md (sections «ТЧ Заборгованість покупців і ТЧ Заборгованість
постачальників», «Алгоритми › А1»). The limit 0 < amount ≤ balance, equality of the sides and the exchange
difference are VZR-024; the tables `debt_transfers` and `advance_rows` are VZR-023.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, totals
from beeone_app.settlements.doctype.debt_offset.debt_offset_amounts import (
    DEBT_TABLES,
    ORDER_FIELDS,
    balance_of,
    moment_of,
    recalc_document_amount,
    recalc_row,
)
from beeone_app.settlements.doctype.debt_offset.debt_offset_registry import save_check

DOCTYPE = "Debt Offset"

# table -> side description
SIDES = {
    "customer_debts": {
        "ledger": "customer",
        "register": "Customer Settlements",
        "order": "customer_order",
        "order_doctype": "Customer Order",
        "kind": "with_customer",
        "opposite": "with_supplier",
    },
    "supplier_debts": {
        "ledger": "supplier",
        "register": "Supplier Settlements",
        "order": "supplier_order",
        "order_doctype": "Supplier Order",
        "kind": "with_supplier",
        "opposite": "with_customer",
    },
}
DEFAULT_TYPE = "debt"


def _get(doc, key, default=None):
    if isinstance(doc, dict):
        value = doc.get(key, default)
    else:
        value = doc.get(key)
    return default if value is None else value


def _set(doc, key, value):
    if isinstance(doc, dict):
        doc[key] = value
    else:
        doc.set(key, value)


def _table_of(doc, row):
    """The debt table the row belongs to."""
    for table in DEBT_TABLES:
        if any(item is row for item in _get(doc, table, []) or []):
            return table
    parent = _get(row, "parentfield")
    return parent if parent in SIDES else "customer_debts"


def _contract_info(contract):
    if not contract:
        return {}
    return frappe.db.get_value(
        "Counterparty Contract", contract, ["settlement_mode", "settlement_currency", "contract_kind"], as_dict=True
    ) or {}


def _mode(row):
    return _contract_info(_get(row, "contract")).get("settlement_mode")


def side_party(doc, table):
    """The counterparty whose contracts a table settles: in «Зустрічні вимоги» the supplier side may be another
    counterparty (`second_counterparty`, e.g. the supplier card of the same company — 1С «Корректировка долга» between a
    debtor and a creditor); otherwise the header counterparty."""
    if (
        table == "supplier_debts"
        and _get(doc, "operation_kind") == "counter_claims"
        and _get(doc, "second_counterparty")
    ):
        return _get(doc, "second_counterparty")
    return _get(doc, "counterparty")


def _key(doc, table, row, with_document=True, with_order=True, with_contract=True):
    side = SIDES[table]
    key = {
        "organization": _get(doc, "organization"),
        "counterparty": side_party(doc, table),
        "settlement_type": _get(row, "settlement_type") or DEFAULT_TYPE,
    }
    if with_contract:
        key["contract"] = _get(row, "contract")
    if with_order:
        key[side["order"]] = _get(row, side["order"])
    if with_document:
        key["settlement_document_type"] = _get(row, "settlement_document_type")
        key["settlement_document"] = _get(row, "settlement_document")
    return key


def _balance(doc, table, key):
    return balance_of(SIDES[table]["register"], key, moment_of(doc), exclude_doc=_get(doc, "name"))


def _refresh_amounts(doc, row):
    """A1 for the row and the total of the document."""
    recalc_row(doc, row)
    recalc_document_amount(doc)


def _set_amount(doc, table, row, balance):
    _set(row, "settlement_amount", balance)
    _refresh_amounts(doc, row)


# ---------------------------------------------------------------- defaults of a new row


def _single_contract(doc, table, counterparty, organization, kind):
    filters = {"counterparty": counterparty, "contract_kind": kind, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    found = frappe.get_all("Counterparty Contract", filters=filters, pluck="name", limit=2)
    return found[0] if len(found) == 1 else None


def init_row(doc, row, table=None):
    """«При створенні рядка»: the only contract of the kind, `settlement_type` = debt, the mirror contract."""
    table = table or _table_of(doc, row)
    side = SIDES[table]
    if not _get(row, "settlement_type"):
        _set(row, "settlement_type", DEFAULT_TYPE)
    if not _get(row, "contract") and side_party(doc, table):
        contract = _single_contract(doc, table, side_party(doc, table), _get(doc, "organization"), side["kind"])
        if contract:
            _set(row, "contract", contract)
            _set_amount(doc, table, row, _balance(doc, table, _key(doc, table, row, False, False)))
    if _get(doc, "operation_kind") == "inter_organization" and not _get(row, "mirror_contract"):
        mirror = _single_contract(
            doc, table, _get(doc, "second_counterparty"), _get(doc, "second_organization"), side["opposite"]
        )
        if mirror:
            _set(row, "mirror_contract", mirror)


def _make_init(table):
    def handler(doc, row=None):
        if row is not None and not _get(row, "contract"):
            init_row(doc, row, table)

    return handler


# ---------------------------------------------------------------- on change


def _on_contract(table):
    side = SIDES[table]

    def handler(doc, row=None):
        if row is None:
            return
        for fieldname in (side["order"], "settlement_document_type", "settlement_document"):
            _set(row, fieldname, None)
        if _get(doc, "operation_kind") == "inter_organization":
            _set(row, "mirror_contract", None)
        balance = _balance(doc, table, _key(doc, table, row, False, False)) if _get(row, "contract") else 0
        _set_amount(doc, table, row, balance)

    return handler


def _on_order(table):
    side = SIDES[table]

    def handler(doc, row=None):
        if row is None:
            return
        order = _get(row, side["order"])
        if not order:
            return
        contract = frappe.db.get_value(side["order_doctype"], order, "contract")
        if contract:
            _set(row, "contract", contract)
        _set(row, "settlement_document_type", None)
        _set(row, "settlement_document", None)
        _set_amount(doc, table, row, _balance(doc, table, _key(doc, table, row, False)))

    return handler


def _register_row_of(doc, table, row):
    """The register record of the settlement document of the row (contract and order of its dimension)."""
    side = SIDES[table]
    filters = {
        "settlement_document": _get(row, "settlement_document"),
        "settlement_type": _get(row, "settlement_type") or DEFAULT_TYPE,
        "organization": _get(doc, "organization"),
        "counterparty": side_party(doc, table),
    }
    if _get(row, "settlement_document_type"):
        filters["settlement_document_type"] = _get(row, "settlement_document_type")
    rows = frappe.get_all(side["register"], filters=filters, fields=["contract", side["order"]], limit=1)
    return rows[0] if rows else None


def _on_document(table):
    side = SIDES[table]

    def handler(doc, row=None):
        if row is None or not _get(row, "settlement_document"):
            return
        found = _register_row_of(doc, table, row)
        if found:
            _set(row, "contract", found.get("contract"))
            _set(row, side["order"], found.get(side["order"]))
        balance = _balance(doc, table, _key(doc, table, row))
        if not balance:
            frappe.throw(_("За документом {0} немає заборгованості").format(_document_title(row)))
        _set_amount(doc, table, row, balance)
        check_duplicates(doc)

    return handler


def _on_type(table):
    side = SIDES[table]

    def handler(doc, row=None):
        if row is None:
            return
        _set(row, "settlement_document_type", None)
        _set(row, "settlement_document", None)
        balance = _balance(doc, table, _key(doc, table, row, False)) if _get(row, "contract") else 0
        _set_amount(doc, table, row, balance)

    return handler


def _on_amount(table):
    def handler(doc, row=None):
        if row is not None:
            _refresh_amounts(doc, row)

    return handler


for _table in DEBT_TABLES:
    on_change(DOCTYPE, f"{_table}.idx")(_make_init(_table))
    on_change(DOCTYPE, f"{_table}.contract")(_on_contract(_table))
    on_change(DOCTYPE, f"{_table}.{SIDES[_table]['order']}")(_on_order(_table))
    on_change(DOCTYPE, f"{_table}.settlement_document")(_on_document(_table))
    on_change(DOCTYPE, f"{_table}.settlement_type")(_on_type(_table))
    on_change(DOCTYPE, f"{_table}.settlement_amount")(_on_amount(_table))


@totals(DOCTYPE)
def calc_debt_offset_totals(doc):
    """`document_amount` after every change of a row."""
    recalc_document_amount(doc)


# ---------------------------------------------------------------- choices


def _contract_filters(doc, table, counterparty, organization, kind):
    filters = {"deletion_mark": 0, "contract_kind": kind}
    if counterparty:
        filters["counterparty"] = counterparty
    if organization:
        filters["organization"] = organization
    return filters


def contract_choice(table):
    def fn(doc, row=None):
        return _contract_filters(
            doc, table, side_party(doc, table), _get(doc, "organization"), SIDES[table]["kind"]
        )

    return fn


def mirror_choice(table):
    def fn(doc, row=None):
        return _contract_filters(
            doc, table, _get(doc, "second_counterparty"), _get(doc, "second_organization"), SIDES[table]["opposite"]
        )

    return fn


def _orders_with_balance(doc, table, row):
    """Names of the orders of the contract that have a non-zero settlement balance on the date of the document."""
    side = SIDES[table]
    order = side["order"]
    conditions = ["`organization` = %(organization)s", "`counterparty` = %(counterparty)s", f"`{order}` is not null",
                  f"`{order}` != ''"]
    values = {"organization": _get(doc, "organization"), "counterparty": side_party(doc, table)}
    if row is not None and _get(row, "contract"):
        conditions.append("`contract` = %(contract)s")
        values["contract"] = _get(row, "contract")
    day = moment_of(doc)
    conditions.append("(`posting_date` < %(day)s or (`posting_date` = %(day)s and `posting_time` <= %(time)s))")
    values.update(day=day.date(), time=day.time().strftime("%H:%M:%S"))
    rows = frappe.db.sql(
        f"select `{order}` from `tab{side['register']}` where {' and '.join(conditions)} "
        f"group by `{order}` having sum(`amount_currency`) != 0",
        values,
    )
    return [r[0] for r in rows]


def order_choice(table):
    side = SIDES[table]

    def fn(doc, row=None):
        filters = {"docstatus": 1}
        if side_party(doc, table):
            filters["counterparty"] = side_party(doc, table)
        if row is not None and _get(row, "contract"):
            filters["contract"] = _get(row, "contract")
        filters["name"] = ["in", _orders_with_balance(doc, table, row) or [""]]
        return filters

    return fn


for _table in DEBT_TABLES:
    choice(DOCTYPE, f"{_table}.contract", message="Договір „{значення}“ не належить контрагенту / організації / виду")(
        contract_choice(_table)
    )
    choice(DOCTYPE, f"{_table}.mirror_contract", message="Договір „{значення}“ не належить контрагенту / організації")(
        mirror_choice(_table)
    )
    choice(DOCTYPE, f"{_table}.{SIDES[_table]['order']}", message="Замовлення не належить договору")(
        order_choice(_table)
    )


# ---------------------------------------------------------------- settlement documents


def _document_title(row):
    return f"{_(_get(row, 'settlement_document_type') or '')} {_get(row, 'settlement_document')}".strip()


def settlement_documents(doc, table, row=None, contract=None, settlement_type=None):
    """Documents with a non-zero register balance by the settlement type on the date of the document
    (the choice of `settlement_document`): [{contract, order, settlement_document_type, settlement_document,
    posting_date, balance}], in date order."""
    side = SIDES[table]
    order = side["order"]
    contract = contract or (_get(row, "contract") if row is not None else None)
    settlement_type = settlement_type or (_get(row, "settlement_type") if row is not None else None) or DEFAULT_TYPE
    conditions = [
        "`organization` = %(organization)s",
        "`counterparty` = %(counterparty)s",
        "`settlement_type` = %(settlement_type)s",
        "`settlement_document` is not null",
        "`settlement_document` != ''",
        "(`posting_date` < %(day)s or (`posting_date` = %(day)s and `posting_time` <= %(time)s))",
    ]
    moment = moment_of(doc)
    values = {
        "organization": _get(doc, "organization"),
        "counterparty": side_party(doc, table),
        "settlement_type": settlement_type,
        "day": moment.date(),
        "time": moment.time().strftime("%H:%M:%S"),
    }
    if contract:
        conditions.append("`contract` = %(contract)s")
        values["contract"] = contract
    if _get(doc, "name"):
        conditions.append("(`registrar` IS NULL OR `registrar` != %(own)s OR `registrar_type` != %(own_type)s)")
        values.update(own=_get(doc, "name"), own_type=DOCTYPE)
    found = frappe.db.sql(
        f"select `contract`, `{order}`, `settlement_document_type`, `settlement_document`, min(`posting_date`), "
        f"sum(`amount_currency`) from `tab{side['register']}` where {' and '.join(conditions)} "
        f"group by `contract`, `{order}`, `settlement_document_type`, `settlement_document` "
        f"having sum(`amount_currency`) > 0 order by min(`posting_date`), min(`posting_time`), `settlement_document`",
        values,
    )
    return [
        {
            "contract": r[0],
            "order": r[1],
            "settlement_document_type": r[2],
            "settlement_document": r[3],
            "posting_date": r[4],
            "balance": flt(r[5]),
            "settlement_type": settlement_type,
        }
        for r in found
    ]


def pick_documents(doc, ledger_kind):
    """«Підібрати документи»: documents with a debt balance of the counterparty for the dialog.
    `ledger_kind` is `customer` or `supplier`."""
    table = "customer_debts" if ledger_kind == "customer" else "supplier_debts"
    items = []
    for contract in _debt_contracts(doc, table):
        if contract["settlement_mode"] == "by_documents":
            items.extend(settlement_documents(doc, table, contract=contract["name"]))
    return items


def _debt_contracts(doc, table):
    filters = {
        "counterparty": side_party(doc, table),
        "contract_kind": SIDES[table]["kind"],
        "deletion_mark": 0,
    }
    if _get(doc, "organization"):
        filters["organization"] = _get(doc, "organization")
    return frappe.get_all(
        "Counterparty Contract", filters=filters, fields=["name", "settlement_mode"], order_by="creation, name"
    )


def _append(doc, table, values):
    if isinstance(doc, dict):
        values = {**values, "idx": len(doc.setdefault(table, [])) + 1}
        doc[table].append(values)
        return values
    return doc.append(table, values)


def fill_debts(doc):
    """«Заповнити заборгованість»: rows of the contracts of the counterparty with a non-zero debt balance;
    `by_documents` — a row per document in date order, `by_contract` — a row per contract."""
    if not _get(doc, "counterparty"):
        return
    side_tables = DEBT_TABLES
    for table in side_tables:
        side = SIDES[table]
        for contract in _debt_contracts(doc, table):
            if contract["settlement_mode"] == "by_documents":
                for item in settlement_documents(doc, table, contract=contract["name"], settlement_type=DEFAULT_TYPE):
                    row = _append(
                        doc,
                        table,
                        {
                            "contract": item["contract"],
                            side["order"]: item["order"],
                            "settlement_document_type": item["settlement_document_type"],
                            "settlement_document": item["settlement_document"],
                            "settlement_type": DEFAULT_TYPE,
                            "settlement_amount": item["balance"],
                        },
                    )
                    _init_mirror(doc, table, row)
                    _refresh_amounts(doc, row)
            else:
                key = {
                    "organization": _get(doc, "organization"),
                    "counterparty": side_party(doc, table),
                    "contract": contract["name"],
                    "settlement_type": DEFAULT_TYPE,
                }
                balance = _balance(doc, table, key)
                if balance > 0:
                    row = _append(
                        doc,
                        table,
                        {"contract": contract["name"], "settlement_type": DEFAULT_TYPE, "settlement_amount": balance},
                    )
                    _init_mirror(doc, table, row)
                    _refresh_amounts(doc, row)


def _init_mirror(doc, table, row):
    if _get(doc, "operation_kind") != "inter_organization":
        return
    mirror = _single_contract(
        doc, table, _get(doc, "second_counterparty"), _get(doc, "second_organization"), SIDES[table]["opposite"]
    )
    if mirror:
        _set(row, "mirror_contract", mirror)


# ---------------------------------------------------------------- availability


def field_state(doc, row, field):
    """Availability of a row field: {"read_only": bool, "hidden": bool}."""
    from beeone_app.company.settings import is_enabled

    mode = _mode(row)
    read_only = hidden = False
    if field == "contract":
        hidden = not is_enabled("use_contracts")
    elif field in ("customer_order", "supplier_order"):
        hidden = mode != "by_documents"
    elif field == "settlement_document":
        hidden = mode != "by_documents"
    elif field == "mirror_contract":
        hidden = _get(doc, "operation_kind") != "inter_organization"
    elif field in ("idx", "amount"):
        read_only = True
    return {"read_only": read_only, "hidden": hidden}


# ---------------------------------------------------------------- server checks


def check_duplicates(doc):
    """The pair (settlement document, settlement type) does not repeat inside a table."""
    for table in DEBT_TABLES:
        seen = set()
        for index, row in enumerate(_get(doc, table, []) or [], start=1):
            document = _get(row, "settlement_document")
            if not document:
                continue
            pair = (_get(row, "settlement_document_type"), document, _get(row, "settlement_type") or DEFAULT_TYPE)
            if pair in seen:
                frappe.throw(_("Рядок {0} дублює документ розрахунків").format(_get(row, "idx") or index))
            seen.add(pair)


def check_rows(doc):
    """Contract and settlement document are filled by the mode of the contract; the document has a debt."""
    for table in DEBT_TABLES:
        for index, row in enumerate(_get(doc, table, []) or [], start=1):
            number = _get(row, "idx") or index
            if not _get(row, "contract"):
                frappe.throw(_("У рядку {0} не вибрано договір").format(number))
            mode = _mode(row)
            if mode == "by_documents" and not _get(row, "settlement_document"):
                frappe.throw(_("Не заповнено поле „Документ розрахунків“"), frappe.MandatoryError)
            if mode == "by_contract" and _get(row, "settlement_document"):
                _set(row, "settlement_document", None)
                _set(row, "settlement_document_type", None)
            if _get(row, "settlement_document") and not _balance(doc, table, _key(doc, table, row)):
                frappe.throw(_("За документом {0} немає заборгованості").format(_document_title(row)))
    check_duplicates(doc)


@save_check
def check_debt_rows(doc):
    check_rows(doc)
