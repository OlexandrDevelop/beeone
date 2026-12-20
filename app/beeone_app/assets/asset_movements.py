# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Movements of the asset documents: Asset Acquisition, Asset Transfer, Asset Disposal (MAI-005, MAI-007, MAI-008).

Source of truth: docs/майно/прийняття-до-обліку.md, переміщення-майна.md, списання-майна.md («Рухи по регістрах»), the
management entries УП-ПОМ-1…4 and УП-СМ-1, 2 of docs/фінанси/регістр-управлінський.md. Asset Count writes no register
(docs/майно/інвентаризація-майна.md).

A receipt of the register has a positive resource, an expense a negative one (the stock expense is a negative resource,
T-2264). «Asset Depreciation Params» is a periodic information register without a registrar: the acquisition writes its
records directly and removes them on unposting. The accounting entries (ПОМ-1…4, СМ-1…6 of
docs/бухоблік/проводки-документів.md) are defined in one place, beeone_app/ledger/postings/assets.py (T-2816).
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import flt, getdate

ACQUISITION = "Asset Acquisition"
TRANSFER = "Asset Transfer"
DISPOSAL = "Asset Disposal"
TABLE = "assets"

ASSET_BALANCE = "Asset Balance"
STOCK = "Stock"
IN_WAREHOUSES = "Stock In Warehouses"
INCOME_EXPENSE = "Income Expense"
MANAGEMENT_ENTRY = "Management Entry"
PARAMS = "Asset Depreciation Params"

FROM_INVENTORY = "from_inventory"
FROM_INVESTMENTS = "from_investments"
SURPLUS = "surplus"

REGISTERS = {
    ACQUISITION: [ASSET_BALANCE, STOCK, IN_WAREHOUSES, INCOME_EXPENSE, MANAGEMENT_ENTRY],
    TRANSFER: [ASSET_BALANCE],
    DISPOSAL: [ASSET_BALANCE, INCOME_EXPENSE, MANAGEMENT_ENTRY],
}

ZERO = Decimal("0")
CENT = Decimal("0.01")
STOCK_ITEM_TYPES = ("stock",)


def ensure_movement_registers(doctype):
    """Declare the registers the document writes (idempotent; keeps the registers already declared, needs the registers)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    wanted_registers = REGISTERS[doctype]
    present = [name for name in wanted_registers if frappe.db.exists("Register", name)]
    current = meta.movement_registers(doctype)
    wanted = [name for name in wanted_registers if name in present] + [n for n in current if n not in wanted_registers]
    if current == wanted or ASSET_BALANCE not in present:
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(doctype, wanted)


def money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def rows_of(doc):
    return list(doc.get(TABLE) or [])


def first_of_month(value):
    return getdate(value).replace(day=1)


# ---------------------------------------------------------------- the register «Майно»


def _balance(doc, organization, asset, department, responsible) -> tuple[Decimal, Decimal, Decimal]:
    """(cost, depreciation, qty) of the asset in the department with the person up to the moment of the document,
    without the records of this document."""
    row = frappe.db.sql(
        """select coalesce(sum(cost), 0), coalesce(sum(depreciation), 0), coalesce(sum(qty), 0)
        from "tabAsset Balance"
        where organization = %s and asset = %s and department is not distinct from %s
            and responsible is not distinct from %s and posting_date <= %s
            and not (registrar_type = %s and registrar = %s)""",
        (organization, asset, department or None, responsible or None, getdate(doc.posting_date), doc.doctype, doc.name),
    )[0]
    return Decimal(str(row[0])), Decimal(str(row[1])), Decimal(str(row[2]))


def current_dimensions(doc, asset):
    """(department, responsible) of the asset in the register at the moment of the document: the latest record of the
    other documents."""
    found = frappe.db.sql(
        """select department, responsible from "tabAsset Balance"
        where organization = %s and asset = %s and posting_date <= %s and not (registrar_type = %s and registrar = %s)
        group by department, responsible having sum(qty) > 0
        order by max(posting_date) desc, max(posting_time) desc limit 1""",
        (doc.organization, asset, getdate(doc.posting_date), doc.doctype, doc.name),
    )
    return (found[0][0], found[0][1]) if found else (None, None)


def _not_in_department(asset, department):
    title = frappe.db.get_value("Business Unit", department, "title") if department else None
    frappe.throw(
        _("Актив „{0}“ не числиться в підрозділі „{1}“").format(asset, title or department or "—"),
        frappe.ValidationError,
    )


def _asset_row(doc, no, asset, department, responsible, cost, depreciation, qty, direction):
    sign = 1 if direction == "receipt" else -1
    return {
        "organization": doc.organization,
        "asset": asset,
        "department": department or None,
        "responsible": responsible or None,
        "cost": sign * float(cost),
        "depreciation": sign * float(depreciation),
        "qty": sign * float(qty),
        "direction": direction,
        "line_no": no,
    }


# ---------------------------------------------------------------- acquisition


def _stock_factor(item, uom) -> float:
    from beeone_app.inventory.picker import unit_factor

    return unit_factor(item, uom, frappe.db.get_value("Item", item, "stock_uom"))


def acquisition_movements(doc) -> dict:
    rows = rows_of(doc)
    balance, stock, in_warehouses = [], [], []
    stock_costs = stock_issue_costs(doc)
    for no, row in enumerate(rows, 1):
        balance.append(
            _asset_row(doc, no, row.asset, doc.get("department"), doc.get("responsible"), money(row.cost),
                money(row.get("opening_depreciation")), 1, "receipt")
        )
        if doc.operation_kind != FROM_INVENTORY or not row.get("item"):
            continue
        if frappe.db.get_value("Item", row.item, "item_type") not in STOCK_ITEM_TYPES:
            continue
        qty = flt(row.get("qty")) * _stock_factor(row.item, row.get("uom"))
        if not qty:
            continue
        dims = {"organization": doc.organization, "warehouse": doc.warehouse, "item": row.item,
            "item_variant": row.get("item_variant") or None, "batch": None, "line_no": no}
        stock.append({**dims, "customer_order": None, "production_order": None, "qty": -qty,
            "amount": -float(stock_costs.get(no, ZERO)), "direction": "expense"})
        in_warehouses.append({**dims, "bin": None, "qty": -qty, "direction": "expense"})
    return {
        ASSET_BALANCE: balance,
        STOCK: stock,
        IN_WAREHOUSES: in_warehouses,
        INCOME_EXPENSE: _surplus_income(doc, rows),
        MANAGEMENT_ENTRY: _acquisition_management(doc, rows),
    }


def _surplus_income(doc, rows) -> list[dict]:
    """The surplus found by the inventory is an income of the month (УП-ПОМ-3 Кт 60): an income of «Доходи і витрати» by the
    item `surplus_income` (T-2842), so that 60 and the register agree."""
    if doc.operation_kind != SURPLUS:
        return []
    item = frappe.db.get_value("Income Expense Item", {"predefined_id": "surplus_income"}, "name")
    result = []
    for row in rows:
        cost = float(money(row.cost))
        if cost and item:
            result.append({"organization": doc.organization, "department": None, "business_line": _business_line(row), "income_expense_item": item,
                "income": cost, "expense": 0, "direction": "receipt"})
    return result


def stock_issue_costs(doc) -> dict:
    """{line number: cost of the stock the row takes out} — the cost of the register «Запаси» by the cost method of the
    policy (FIFO by layers or the average of the month), the rows of one position costed cumulatively (T-2827). Only
    for «Із запасів» and the rows with a stock item."""
    from datetime import datetime, time

    from beeone_app.inventory.costing import issue_cost

    result: dict = {}
    if doc.get("operation_kind") != FROM_INVENTORY or not doc.get("warehouse"):
        return result
    day = getdate(doc.posting_date)
    clock = doc.get("posting_time") or time()
    moment = datetime.combine(day, clock if isinstance(clock, time) else frappe.utils.get_time(clock))
    taken: dict = {}
    for no, row in enumerate(rows_of(doc), 1):
        if not row.get("item") or frappe.db.get_value("Item", row.item, "item_type") not in STOCK_ITEM_TYPES:
            continue
        qty = flt(row.get("qty")) * _stock_factor(row.item, row.get("uom"))
        if not qty:
            continue
        variant = row.get("item_variant") or ""
        key = (row.item, variant)
        before = taken.get(key, 0.0)
        taken[key] = before + qty

        def cost(total, row=row, variant=variant):
            return issue_cost(doc.organization, doc.warehouse, row.item, total, moment, variant) if total else 0.0

        result[no] = money(cost(taken[key]) - cost(before))
    return result


def check_acquisition_cost(doc):
    """«Вартість у рядку {n} не збігається…»: the cost of the asset is the cost of the stock taken out («Із запасів»)
    or the debit balance of 152 / 153 / 154 of the asset («З капітальних інвестицій»; checked when the organization
    keeps accounting, as in the modernization) — it is not typed in blindly (T-2827). The documents carried over from 1С
    keep their values."""
    if frappe.flags.in_migration_utp:
        return
    if doc.get("operation_kind") == FROM_INVENTORY:
        for no, cost in stock_issue_costs(doc).items():
            row = rows_of(doc)[no - 1]
            if money(row.get("cost")) != cost:
                frappe.throw(
                    _("Вартість у рядку {0} ({1}) не збігається з собівартістю запасів ({2})").format(no, money(row.get("cost")), cost),
                    frappe.ValidationError,
                )
    elif doc.get("operation_kind") == FROM_INVESTMENTS:
        from beeone_app.assets.doctype.asset_modernization.asset_modernization import has_ledger, investment_balance

        day = getdate(doc.posting_date)
        if not has_ledger(doc.organization, day):
            return
        for no, row in enumerate(rows_of(doc), 1):
            balance = money(investment_balance(doc.organization, row.asset, day))
            if money(row.get("cost")) != balance:
                frappe.throw(
                    _("Вартість у рядку {0} ({1}) не збігається із залишком капітальних інвестицій 152 / 153 / 154 ({2})").format(
                        no, money(row.get("cost")), balance
                    ),
                    frappe.ValidationError,
                )


def check_acquisition_rows(doc):
    """On saving: Σ cost into `total_cost`; the cost is above zero, the opening depreciation is not above the cost; the
    method of the row is allowed for the group of the asset (T-2827)."""
    from beeone_app.assets.doctype.fixed_asset.fixed_asset import REDUCING_BALANCE_MESSAGE, check_method_allowed

    total = ZERO
    for no, row in enumerate(rows_of(doc), 1):
        cost = money(row.get("cost"))
        if cost <= ZERO:
            frappe.throw(_("Первісна вартість у рядку {0} має бути більшою за нуль").format(no), frappe.ValidationError)
        if money(row.get("opening_depreciation")) > cost:
            frappe.throw(_("Накопичений знос у рядку {0} не може перевищувати первісну вартість").format(no), frappe.ValidationError)
        asset = frappe.db.get_value(
            "Fixed Asset", row.get("asset"), ["asset_group", "depreciation_method", "liquidation_value"], as_dict=True
        ) if row.get("asset") else None
        if asset:
            method = row.get("depreciation_method") or asset.depreciation_method
            check_method_allowed(asset.asset_group, method)
            if method == "reducing_balance" and not (flt(row.get("liquidation_value")) or flt(asset.liquidation_value)) > 0:
                frappe.throw(_(REDUCING_BALANCE_MESSAGE), frappe.ValidationError)
        if row.get("asset"):
            from beeone_app.assets import norms

            norms.warn(row.get("asset"), cost, doc.get("posting_date") or frappe.utils.nowdate())
        total += cost
    doc.total_cost = float(total)
    doc.total_opening_depreciation = float(sum((money(r.get("opening_depreciation")) for r in rows_of(doc)), ZERO))


def check_not_accepted(doc):
    """«Актив „{а}“ вже прийнято до обліку»: the state is not «Не прийнято до обліку», or the asset repeats in the rows."""
    seen = set()
    for row in rows_of(doc):
        title = frappe.db.get_value("Fixed Asset", row.asset, "title") or row.asset
        state = frappe.db.get_value("Fixed Asset", row.asset, "asset_state")
        if row.asset in seen or (state and state != "not_accepted"):
            frappe.throw(_("Актив „{0}“ вже прийнято до обліку").format(title), frappe.ValidationError)
        seen.add(row.asset)
    check_acquisition_cost(doc)


def check_acquisition_stock(doc, movements):
    """«Недостатньо запасу „{н}“ на складі»: the stock written off by the acquisition may not go below zero (the rule of
    the register «Запаси»: only the holder of «Negative Stock Poster» posts into the minus)."""
    from beeone_app.core.balances import check_negative
    from beeone_app.inventory import balances

    if doc.docstatus == 2:
        return
    expenses = {}
    for row in (movements or {}).get(STOCK) or []:
        key = tuple((row.get(d) or None) for d in balances.KEY_DIMENSIONS)
        expenses[key] = expenses.get(key, 0.0) - flt(row.get("qty"))
    for values, expense in expenses.items():
        if expense <= 0:
            continue
        key = dict(zip(balances.KEY_DIMENSIONS, values, strict=True))
        item = frappe.db.get_value("Item", key["item"], "item_name") or key["item"]
        warehouse = frappe.db.get_value("Business Unit", key["warehouse"], "title") or key["warehouse"]
        message = _("Недостатньо запасу „{0}“ на складі „{1}“: потрібно {2}, є {3}").format(
            item, warehouse, balances._number(expense), balances._number(balances._balance_before(key, expense))
        )
        check_negative(STOCK, balances.KEY_DIMENSIONS, "qty", message, allow=balances._allow_negative,
            keys=[{d: v for d, v in key.items() if v}])


def _acquisition_management(doc, rows) -> list[dict]:
    """УП-ПОМ-1…4: Дт 40 Кт 20.1 (from stock) / 45 (capital investments) / 60 (surplus); Дт 00 Кт 41 for the opening depreciation."""
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

    chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
    result = []
    for row in rows:
        cost = float(money(row.cost))
        if cost:
            if doc.operation_kind == FROM_INVENTORY and row.get("item"):
                qty = flt(row.get("qty")) * _stock_factor(row.item, row.get("uom"))
                result.append(_entry(doc, chart, "40", "20.1", cost, "Введення в експлуатацію із запасів",
                    debit_values=(row.asset,), credit_values=(doc.warehouse, row.item), quantity_debit=1, quantity_credit=qty))
            elif doc.operation_kind == SURPLUS:
                item = frappe.db.get_value("Income Expense Item", {"predefined_id": "surplus_income"}, "name")
                result.append(_entry(doc, chart, "40", "60", cost, "Лишок майна за інвентаризацією",
                    debit_values=(row.asset,), credit_values=(item, _business_line(row)), quantity_debit=1))
            else:
                result.append(_entry(doc, chart, "40", "45", cost, "Введення в експлуатацію",
                    debit_values=(row.asset,), quantity_debit=1))
        depreciation = float(money(row.get("opening_depreciation")))
        if depreciation:
            result.append(_entry(doc, chart, "00", "41", depreciation, "Знос раніше введеного майна",
                credit_values=(row.asset,)))
    return result


def _business_line(row=None, doc=None):
    return (row.get("business_line") if row else None) or (doc.get("business_line") if doc else None) or frappe.db.get_single_value(
        "BeeOne Settings", "default_business_line"
    )


def write_params(doc):
    """Records of «Параметри амортизації» of the accepted assets: valid from the first day of the month of the document."""
    valid_from = first_of_month(doc.posting_date)
    default_line = frappe.db.get_single_value("BeeOne Settings", "default_business_line")
    default_item = frappe.db.get_value("Income Expense Item", {"predefined_id": "depreciation"}, "name")
    for row in rows_of(doc):
        asset = frappe.db.get_value(
            "Fixed Asset", row.asset, ["depreciation_method", "useful_life_months", "liquidation_value"], as_dict=True
        )
        remove_params(doc.organization, row.asset, valid_from)
        frappe.get_doc(
            {
                "doctype": PARAMS,
                "valid_from": valid_from,
                "organization": doc.organization,
                "asset": row.asset,
                "depreciation_method": row.get("depreciation_method") or asset.depreciation_method,
                "useful_life_months": row.get("useful_life_months") or asset.useful_life_months,
                "liquidation_value": flt(row.get("liquidation_value")) or flt(asset.liquidation_value),
                "department": doc.get("department"),
                "income_expense_item": row.get("income_expense_item") or default_item,
                "business_line": row.get("business_line") or default_line,
            }
        ).insert(ignore_permissions=True)


def remove_params(organization, asset, valid_from):
    for name in frappe.get_all(
        PARAMS, filters={"organization": organization, "asset": asset, "valid_from": valid_from}, pluck="name"
    ):
        frappe.delete_doc(PARAMS, name, ignore_permissions=True, force=True)


def remove_all_params(doc):
    valid_from = first_of_month(doc.posting_date)
    for row in rows_of(doc):
        remove_params(doc.organization, row.asset, valid_from)


def set_state(doc, state):
    for row in rows_of(doc):
        frappe.db.set_value("Fixed Asset", row.asset, "asset_state", state, update_modified=False)


def check_no_dependent_documents(doc):
    """«За активом „{а}“ є документи, скасування неможливе»: a later transfer, disposal or depreciation exists."""
    for row in rows_of(doc):
        dependent = frappe.db.sql(
            """select 1 from "tabAsset Transfer Item" i join "tabAsset Transfer" d on d.name = i.parent
                where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s
            union all
            select 1 from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
                where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s
            union all
            select 1 from "tabDepreciation Row" i join "tabDepreciation" d on d.name = i.parent
                where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s limit 1""",
            {"o": doc.organization, "a": row.asset},
        )
        if dependent:
            frappe.throw(_("За активом „{0}“ є документи, скасування неможливе").format(row.asset), frappe.ValidationError)


# ---------------------------------------------------------------- transfer


def transfer_movements(doc) -> dict:
    result = []
    for no, row in enumerate(rows_of(doc), 1):
        department_from, responsible_from = row.get("department_from"), row.get("responsible_from")
        if not department_from and not responsible_from:
            department_from, responsible_from = current_dimensions(doc, row.asset)
        cost, depreciation, qty = _balance(doc, doc.organization, row.asset, department_from, responsible_from)
        if qty <= 0:
            _not_in_department(row.asset, department_from)
        department_to = row.get("department_to") or doc.get("department_to")
        responsible_to = row.get("responsible_to") or doc.get("responsible_to")
        if (department_from or None) == (department_to or None) and (responsible_from or None) == (responsible_to or None):
            frappe.throw(_("Нічого не змінюється в рядку {0}").format(no), frappe.ValidationError)
        result.append(_asset_row(doc, no, row.asset, department_from, responsible_from, cost, depreciation, qty, "expense"))
        result.append(_asset_row(doc, no, row.asset, department_to, responsible_to, cost, depreciation, qty, "receipt"))
    return {ASSET_BALANCE: result}


def _next_month(doc):
    from frappe.utils import add_months

    return add_months(first_of_month(doc.posting_date), 1)


def _transfer_marker(doc) -> str:
    return f"{TRANSFER} {doc.name}"


def write_transfer_params(doc):
    """T-2827: the cost of the depreciation moves to the new department from the next month — a record of «Параметри
    амортизації» from the first day of the next month with the slice of the asset and the department of the receiver
    (the accrual reads the department from the parameters). The comment marks the record by the document; when a record
    of that month exists already its department is replaced and the previous one is kept in the comment."""
    from beeone_app.assets.doctype.depreciation.depreciation import parameters

    valid_from = _next_month(doc)
    marker = _transfer_marker(doc)
    for row in rows_of(doc):
        department_to = row.get("department_to") or doc.get("department_to")
        if not department_to:
            continue
        current = frappe.db.get_all(
            PARAMS,
            filters={"organization": doc.organization, "asset": row.asset, "valid_from": ["<=", valid_from]},
            fields=["name", "valid_from", "department", "comment", "non_production", "suspended", "restart_term"],
            order_by="valid_from desc", limit_page_length=1,
        )
        if not current:
            continue
        current = current[0]
        if current.valid_from == valid_from:
            frappe.db.set_value(PARAMS, current.name, {
                "department": department_to,
                "comment": f"{marker}|{current.department or ''}|{current.comment or ''}",
            })
            continue
        values = {k: v for k, v in parameters(doc.organization, row.asset, valid_from).items() if v is not None}
        values.update(department=department_to, comment=marker, non_production=current.non_production,
            suspended=current.suspended)
        frappe.get_doc({"doctype": PARAMS, "valid_from": valid_from, "organization": doc.organization,
            "asset": row.asset, **values}).insert(ignore_permissions=True)


def remove_transfer_params(doc):
    marker = _transfer_marker(doc)
    for row in rows_of(doc):
        for record in frappe.db.get_all(PARAMS, filters={"organization": doc.organization, "asset": row.asset,
                "valid_from": _next_month(doc), "comment": ["like", f"{marker}%"]}, fields=["name", "comment"]):
            if record.comment == marker:
                frappe.delete_doc(PARAMS, record.name, ignore_permissions=True, force=True)
            else:
                _marker, department, comment = (record.comment.split("|", 2) + ["", ""])[:3]
                frappe.db.set_value(PARAMS, record.name, {"department": department or None, "comment": comment or None})


def check_transfer_changes(doc):
    """«Нічого не змінюється в рядку {n}»: a row whose sender (department, person) is known and equals the receiver."""
    for no, row in enumerate(rows_of(doc), 1):
        department_from, responsible_from = row.get("department_from"), row.get("responsible_from")
        if not department_from and not responsible_from:
            continue  # the sender is the place in the register, found at the posting
        department_to = row.get("department_to") or doc.get("department_to")
        responsible_to = row.get("responsible_to") or doc.get("responsible_to")
        if (department_from or None) == (department_to or None) and (responsible_from or None) == (responsible_to or None):
            frappe.throw(_("Нічого не змінюється в рядку {0}").format(no), frappe.ValidationError)


def check_no_later_documents(doc):
    """«За активом „{а}“ є пізніші документи»: the asset was moved or disposed of after this transfer."""
    for row in rows_of(doc):
        later = frappe.db.sql(
            """select 1 from "tabAsset Transfer Item" i join "tabAsset Transfer" d on d.name = i.parent
                where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s and d.name != %(n)s
                    and (d.posting_date, d.posting_time) > (%(date)s, %(time)s)
            union all
            select 1 from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
                where d.docstatus = 1 and d.organization = %(o)s and i.asset = %(a)s
                    and (d.posting_date, d.posting_time) > (%(date)s, %(time)s) limit 1""",
            {"o": doc.organization, "a": row.asset, "n": doc.name, "date": getdate(doc.posting_date),
                "time": doc.get("posting_time") or "00:00:00"},
        )
        if later:
            frappe.throw(_("За активом „{0}“ є пізніші документи").format(row.asset), frappe.ValidationError)


# ---------------------------------------------------------------- disposal


def disposal_values(doc, asset) -> dict:
    """«Майно» of the row from the register at the moment of the document (without its own records, T-2816):
    department, person, cost, accumulated depreciation, qty, «Дознос при вибутті» (А2) and the residual value."""
    department, responsible = current_dimensions(doc, asset)
    cost, before, qty = _balance(doc, doc.organization, asset, department, responsible)
    final = final_depreciation(doc, asset, cost, before) if qty > 0 else ZERO
    return {"department": department, "responsible": responsible, "cost": cost, "depreciation_before": before,
        "qty": qty, "final_depreciation": final, "residual_value": cost - before - final}


def final_depreciation(doc, asset, cost, before) -> Decimal:
    """А2 «Дознос при вибутті»: the depreciation of the month of the disposal, unless the accrual of that month already
    holds the asset (it is in `before` then), and for «50 % + 50 %» the second half (cost − liquidation) / 2. The amount
    never exceeds cost − before."""
    from beeone_app.assets.doctype.depreciation import depreciation

    month = first_of_month(doc.posting_date)
    params = depreciation.parameters(doc.organization, asset, month)
    amount = ZERO
    if not _accrued_in_month(doc, asset, month):
        values = depreciation.asset_row(doc.organization, asset, month, exclude_disposal=doc.name)
        amount = money(values["amount"]) if values else ZERO
    if params.get("depreciation_method") == "once_50_50":
        amount += money((cost - money(params.get("liquidation_value"))) / 2)
    elif params.get("depreciation_method") == "once_100":
        # T-3022: ПОМ-4 wrote the whole wear at the acceptance, the register gets it with the accrual of the next month —
        # a disposal before it takes the rest (cost − liquidation − wear) as its «Дознос», so СМ-1 clears 132 and СМ-2
        # writes off only the liquidation value
        amount = cost - money(params.get("liquidation_value")) - before
    return max(min(amount, cost - before), ZERO)


def _accrued_in_month(doc, asset, month) -> bool:
    return bool(frappe.db.sql(
        """select 1 from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
        where d.docstatus = 1 and d.organization = %s and d.period_month = %s and r.asset = %s and r.amount > 0 limit 1""",
        (doc.organization, month, asset),
    ))


def fill_disposal_rows(doc):
    """«Майно»: department, cost, depreciation, «Дознос при вибутті» and the residual value are calculated from the
    register on the date of the document (read-only columns; a row of an asset that is not in the organization keeps
    zeros, the posting refuses it)."""
    if not doc.get("organization") or not doc.get("posting_date"):
        return
    for row in rows_of(doc):
        if not row.get("asset"):
            continue
        values = disposal_values(doc, row.asset)
        if values["qty"] <= 0:
            row.update({"cost": 0, "depreciation_before": 0, "final_depreciation": 0, "residual_value": 0})
            continue
        row.update({
            "department": values["department"] or row.get("department"),
            "cost": float(values["cost"]),
            "depreciation_before": float(values["depreciation_before"]),
            "final_depreciation": float(values["final_depreciation"]),
            "residual_value": float(values["residual_value"]),
        })


def check_disposal_rows(doc):
    """On saving: the asset is filled and does not repeat; 0 ≤ «Дознос» ≤ cost − depreciation; residual ≥ 0; the culprit
    of a shortage (the compensation Дт 375 Кт 716, as for the stock, T-2816)."""
    seen = set()
    for no, row in enumerate(rows_of(doc), 1):
        if not row.get("asset"):
            frappe.throw(_("Не заповнено поле „{0}“").format(_("Майно")), frappe.ValidationError)
        if row.asset in seen:
            frappe.throw(_("Актив „{0}“ вже є в документі").format(row.asset), frappe.ValidationError)
        seen.add(row.asset)
        cost, before, final = money(row.get("cost")), money(row.get("depreciation_before")), money(row.get("final_depreciation"))
        if final < ZERO or final > cost - before:
            frappe.throw(_("Дознос перевищує залишкову вартість у рядку {0}").format(no), frappe.ValidationError)
        if money(row.get("residual_value")) < ZERO:
            frappe.throw(_("Залишкова вартість у рядку {0} не може бути від’ємною").format(no), frappe.ValidationError)
    if doc.get("culprit") and doc.get("operation_kind") != "shortage":
        frappe.throw(_("Винну особу можна вказати лише для нестачі"), frappe.ValidationError)


def check_disposal_on_post(doc):
    """«Перевірки при записі і проведенні» of docs/майно/списання-майна.md checked at the posting (T-2816)."""
    rows = rows_of(doc)
    if not rows:
        frappe.throw(_("Не заповнено майно"), frappe.ValidationError)
    if doc.get("culprit"):
        if money(doc.get("compensation_amount")) <= ZERO:
            frappe.throw(_("Вкажіть суму відшкодування"), frappe.ValidationError)
        if not frappe.db.get_value("Individual", doc.culprit, "counterparty"):
            title = frappe.db.get_value("Individual", doc.culprit, "full_name") or doc.culprit
            frappe.throw(_("У фізичної особи „{0}“ не вказано контрагента").format(title), frappe.ValidationError)
    moment = (getdate(doc.posting_date), str(doc.get("posting_time") or "00:00:00"))
    for row in rows:
        title = frappe.db.get_value("Fixed Asset", row.asset, "title") or row.asset
        values = disposal_values(doc, row.asset)
        if values["qty"] <= 0:
            frappe.throw(_("Актив „{0}“ не числиться в організації").format(title), frappe.ValidationError)
        if _later_depreciation(doc, row.asset, moment):
            frappe.throw(_("За активом „{0}“ нараховано амортизацію за пізніший період").format(title), frappe.ValidationError)
        if _later_movement(doc, row.asset, moment):
            frappe.throw(_("Актив „{0}“ має пізніші документи").format(title), frappe.ValidationError)
        for field in ("cost", "depreciation_before", "final_depreciation", "residual_value"):
            if money(row.get(field)) != money(values[field]):
                frappe.throw(_("Дані активу „{0}“ змінилися, оновіть рядок").format(title), frappe.ValidationError)
        if row.get("department") and values["department"] and row.department != values["department"]:
            frappe.throw(_("Місцезнаходження активу „{0}“ змінилося").format(title), frappe.ValidationError)


def _later_depreciation(doc, asset, moment) -> bool:
    """A posted accrual of the asset for a month after the disposal, or one of its month dated after the disposal."""
    return bool(frappe.db.sql(
        """select 1 from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
        where d.docstatus = 1 and d.organization = %s and r.asset = %s and r.amount > 0
            and (d.period_month > %s or (d.posting_date, d.posting_time) > (%s, %s)) limit 1""",
        (doc.organization, asset, first_of_month(doc.posting_date), *moment),
    ))


def _later_movement(doc, asset, moment) -> bool:
    return bool(frappe.db.sql(
        """select 1 from "tabAsset Balance"
        where organization = %s and asset = %s and (posting_date, posting_time) > (%s, %s)
            and not (registrar_type = %s and registrar = %s) limit 1""",
        (doc.organization, asset, *moment, doc.doctype, doc.name or ""),
    ))


def disposal_movements(doc) -> dict:
    balance, expense = [], {}
    rows = rows_of(doc)
    for no, row in enumerate(rows, 1):
        department, responsible = current_dimensions(doc, row.asset)
        if row.get("department") and not department:
            department = row.department
        _cost, _depreciation, qty = _balance(doc, doc.organization, row.asset, department, responsible)
        if qty <= 0:
            _not_in_department(row.asset, department)
        final = money(row.get("final_depreciation"))
        before = money(row.get("depreciation_before"))
        if final:
            balance.append(_asset_row(doc, no, row.asset, department, responsible, ZERO, final, 0, "receipt"))
        balance.append(_asset_row(doc, no, row.asset, department, responsible, money(row.cost), before + final, 1, "expense"))
        department_cost = row.get("department") or department
        for item, amount in ((_residual_item(doc), money(row.get("residual_value"))), (_depreciation_item(doc, row.asset), final)):
            if amount > 0:
                key = (department_cost, item, doc.get("business_line") or _business_line())
                expense[key] = expense.get(key, ZERO) + amount
    income = [
        {"organization": doc.organization, "department": department, "business_line": line, "income_expense_item": item,
            "income": 0, "expense": float(amount), "direction": "expense"}
        for (department, item, line), amount in expense.items()
    ]
    return {ASSET_BALANCE: balance, INCOME_EXPENSE: income, MANAGEMENT_ENTRY: _disposal_management(doc, rows)}


def _residual_item(doc):
    if doc.get("income_expense_item"):
        return doc.income_expense_item
    predefined = "cost_of_assets_sold" if doc.operation_kind == "sale" else "asset_write_off"
    return frappe.db.get_value("Income Expense Item", {"predefined_id": predefined}, "name")


def _depreciation_item(doc=None, asset=None):
    """The expense item of «Дознос при вибутті»: the item of the depreciation parameters of the asset, else «Амортизація»."""
    if doc is not None and asset:
        from beeone_app.assets.doctype.depreciation.depreciation import parameters

        item = parameters(doc.organization, asset, first_of_month(doc.posting_date)).get("income_expense_item")
        if item:
            return item
    return frappe.db.get_value("Income Expense Item", {"predefined_id": "depreciation"}, "name")


def _disposal_management(doc, rows) -> list[dict]:
    """УП-СМ-1: Дт 41 Кт 40 — the depreciation; УП-СМ-2: Дт 70 Кт 40 — the residual value."""
    from beeone_app.company.doctype.opening_balance_entry.opening_balance_ledger import _entry

    chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
    result = []
    for row in rows:
        quantity = 1
        depreciation = float(money(row.get("depreciation_before")) + money(row.get("final_depreciation")))
        if depreciation:
            result.append(_entry(doc, chart, "41", "40", depreciation, "Списання зносу",
                debit_values=(row.asset,), credit_values=(row.asset,), quantity_credit=quantity))
            quantity = 0
        residual = float(money(row.get("residual_value")))
        if residual:
            department = row.get("department") or current_dimensions(doc, row.asset)[0]
            result.append(_entry(doc, chart, "70", "40", residual, "Списання залишкової вартості",
                debit_values=(_residual_item(doc), doc.get("business_line") or _business_line(), department),
                credit_values=(row.asset,), quantity_credit=quantity))
    return result
