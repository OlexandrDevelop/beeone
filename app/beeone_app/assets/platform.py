# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Platform registration for the assets subsystem."""

import frappe

import beeone_app.assets.doctype.fixed_asset.fixed_asset  # noqa: F401  (registers the parent_asset choice)

DESK = {
    "assets": [
        {"doctype": "Fixed Asset", "subsection": "Необоротні активи", "functional_option": "use_fixed_assets"},
        {"doctype": "Asset Balance", "subsection": "Необоротні активи", "column": "reps", "functional_option": "use_fixed_assets"},
        {"doctype": "Special Wear In Use", "subsection": "Спецодяг", "column": "reps", "functional_option": "use_fixed_assets"},
        {"doctype": "Special Wear Issue", "subsection": "Спецодяг", "functional_option": "use_fixed_assets"},
        {"doctype": "Asset Depreciation Params", "subsection": "Амортизація", "functional_option": "use_fixed_assets"},
        {"doctype": "Lease Agreement", "subsection": "Оренда", "functional_option": "use_fixed_assets"},
        {"doctype": "Special Wear Monthly Writeoff", "subsection": "Спецодяг", "functional_option": "use_fixed_assets"},
    ],
}


def ensure_fixed_asset_catalog():
    """Register the Fixed Asset catalog: groups, no owner hierarchy (MAI-002)."""
    matches = frappe.get_all("Catalog", filters={"catalog_doctype": "Fixed Asset"}, pluck="name")
    if len(matches) > 1:
        raise RuntimeError("Multiple Catalog records found for Fixed Asset")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if not catalog.has_groups or catalog.has_owner_hierarchy:
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; "
                "expected has_groups=1 and has_owner_hierarchy=0"
            )
        return
    frappe.get_doc(
        {"doctype": "Catalog", "catalog_doctype": "Fixed Asset", "has_groups": 1, "has_owner_hierarchy": 0}
    ).insert(ignore_permissions=True)

POSTED_EDITABLE: list[str] = ["Depreciation"]

# MAI-027: Rent Accrual (docs/майно/нарахування-оренди.md)
POSTED_EDITABLE.append("Rent Accrual")
DESK["assets"].append({"doctype": "Rent Accrual", "subsection": "Оренда", "functional_option": "use_fixed_assets"})

# MAI-032: Lease Interest Accrual (docs/майно/нарахування-за-фінансовою-орендою.md)
POSTED_EDITABLE.append("Lease Interest Accrual")
DESK["assets"].append({"doctype": "Lease Interest Accrual", "subsection": "Оренда", "functional_option": "use_fixed_assets"})

POSTED_EDITABLE.append("Special Wear Issue")
# MAI-041: Special Wear Return (docs/майно/повернення-спецодягу.md)
POSTED_EDITABLE.append("Special Wear Return")
DESK["assets"].append({"doctype": "Special Wear Return", "subsection": "Спецодяг", "functional_option": "use_fixed_assets"})
# MAI-045: Special Wear Writeoff (docs/майно/списання-спецодягу.md)
POSTED_EDITABLE.append("Special Wear Writeoff")
DESK["assets"].append({"doctype": "Special Wear Writeoff", "subsection": "Спецодяг", "functional_option": "use_fixed_assets"})

# MAI-022: create on the basis of a Lease Agreement and of a posted Leased Asset Receipt
_RECEIPT_BASIS = "beeone_app.assets.doctype.leased_asset_receipt.leased_asset_receipt"
BASIS = globals().get("BASIS", [])
BASIS += [
    {
        "source": source,
        "target": target,
        "label": label,
        "method": f"{_RECEIPT_BASIS}.{method}",
        "args": {"source_name": "{name}"},
        "submitted": submitted,
        **extra,
    }
    for source, target, label, method, submitted, extra in (
        ("Lease Agreement", "Leased Asset Receipt", "Отримання майна в оренду", "make_receipt_from_lease", False, {}),
        (
            "Leased Asset Receipt",
            "Asset Acquisition",
            "Прийняти до обліку",
            "make_asset_acquisition",
            True,
            {"when": {"operation_kind": ["finance"]}},
        ),
        (
            "Leased Asset Receipt",
            "Leased Asset Return",
            "Повернення орендованого майна",
            "make_return",
            True,
            {"when": {"operation_kind": ["operating"]}},
        ),
    )
]


# MAI-077: create an Asset Modernization from the asset card (command «Модернізація»)
import frappe  # noqa: E402


@frappe.whitelist()
def make_modernization(source_name):
    """Fixed Asset card → Asset Modernization: the asset and the organization from the «Майно» register."""
    frappe.has_permission("Asset Modernization", "create", throw=True)
    organization = frappe.db.sql(
        """select organization from "tabAsset Balance" where asset = %s
        group by organization having sum(qty) > 0
        order by max(posting_date) desc, max(posting_time) desc limit 1""",
        source_name,
    )
    doc = frappe.new_doc("Asset Modernization")
    doc.asset = source_name
    if organization:
        doc.organization = organization[0][0]
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    return doc


BASIS += [
    {
        "source": "Fixed Asset",
        "target": "Asset Modernization",
        "label": "Модернізація",
        "method": "beeone_app.assets.platform.make_modernization",
        "args": {"source_name": "{name}"},
        "submitted": False,
    }
]


# MAI-079: create an Asset Revaluation from the asset card (command «Переоцінка»)
@frappe.whitelist()
def make_revaluation(source_name):
    """Fixed Asset card → Asset Revaluation: the asset and the organization from the «Майно» register."""
    frappe.has_permission("Asset Revaluation", "create", throw=True)
    organization = frappe.db.sql(
        """select organization from "tabAsset Balance" where asset = %s
        group by organization having sum(qty) > 0
        order by max(posting_date) desc, max(posting_time) desc limit 1""",
        source_name,
    )
    doc = frappe.new_doc("Asset Revaluation")
    doc.asset = source_name
    if organization:
        doc.organization = organization[0][0]
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    return doc


BASIS += [
    {
        "source": "Fixed Asset",
        "target": "Asset Revaluation",
        "label": "Переоцінка",
        "method": "beeone_app.assets.platform.make_revaluation",
        "args": {"source_name": "{name}"},
        "submitted": False,
    }
]


# MAI-081: Lease Agreement → Lease Interest Accrual; posted Lease Interest Accrual → Bank Payment «Інші розрахунки з контрагентами»
# (lessor, contract, account 531, `amount` of the schedule row). Source: docs/майно/нарахування-за-фінансовою-орендою.md.
@frappe.whitelist()
def make_lease_interest_accrual(source_name):
    """Finance Lease Agreement → draft Lease Interest Accrual: organization, contract, next unaccrued schedule date."""
    from beeone_app.assets.doctype.lease_interest_accrual import lease_interest_accrual_form as form

    frappe.has_permission("Lease Interest Accrual", "create", throw=True)
    lease = frappe.db.get_value("Lease Agreement", source_name, ["organization", "lease_kind"], as_dict=True)
    if not lease:
        frappe.throw(frappe._("Договір оренди {0} не знайдено").format(source_name))
    if lease.lease_kind != form.FINANCE:
        frappe.throw(frappe._("Договір {0}: потрібен вид оренди „Фінансова оренда“").format(source_name))
    doc = frappe.new_doc("Lease Interest Accrual")
    doc.organization = lease.organization
    doc.lease = source_name
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    form.fill_from_schedule(doc)
    doc.income_expense_item = form._interest_item()
    doc.business_line = form._main_business_line()
    return doc


@frappe.whitelist()
def make_lease_payment(source_name):
    """A posted Lease Interest Accrual → draft Bank Payment «Інші розрахунки з контрагентами»: lessor, contract, 531, schedule `amount`."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import get_rate, main_bank_account
    from beeone_app.money.settlement_account import cash_flow_item_by_account

    accrual = frappe.get_doc("Lease Interest Accrual", source_name)
    if accrual.docstatus != 1:
        frappe.throw(frappe._("Документ-підстава не проведений"))
    frappe.has_permission("Bank Payment", "create", throw=True)
    lease = frappe.db.get_value("Lease Agreement", accrual.lease, ["counterparty", "contract"], as_dict=True)
    amount = frappe.db.get_value(
        "Lease Schedule Row", {"parent": accrual.lease, "parenttype": "Lease Agreement", "payment_date": accrual.schedule_date}, "amount"
    )
    account = frappe.db.get_value("Ledger Account", {"code": "531"}, "name")
    doc = frappe.new_doc("Bank Payment")
    doc.operation_kind = "other_settlements"
    doc.organization = accrual.organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.counterparty = lease.counterparty
    doc.ledger_account = account
    doc.other_contract = lease.contract
    doc.document_amount = frappe.utils.flt(amount, 2)
    doc.cash_flow_item = cash_flow_item_by_account(account)
    doc.bank_account = main_bank_account(accrual.organization)
    doc.currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") if doc.bank_account else None
    found = get_rate(doc.currency, doc.posting_date)
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found
    doc.payment_purpose = f"Лізинговий платіж за договором {accrual.lease}"[:250]
    return doc.as_dict()


BASIS += [
    {
        "source": "Lease Agreement",
        "target": "Lease Interest Accrual",
        "label": "Нарахування за фінансовою орендою",
        "method": "beeone_app.assets.platform.make_lease_interest_accrual",
        "args": {"source_name": "{name}"},
        "submitted": False,
        "when": {"lease_kind": ["finance"]},
    },
    {
        "source": "Lease Interest Accrual",
        "target": "Bank Payment",
        "label": "Списання з рахунку (лізинговий платіж)",
        "method": "beeone_app.assets.platform.make_lease_payment",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
]


# MAI-031: posted Rent Accrual → Incoming Tax Invoice (lessor, settlement document = the accrual, net and VAT of the row)
# and → Bank Payment «Оплата постачальнику» (lessor, contract, amount of the row). The first row of the accrual is carried.
# Source: docs/майно/нарахування-оренди.md «Введення на підставі».
def _first_rent_row(source_name):
    accrual = frappe.get_doc("Rent Accrual", source_name)
    if accrual.docstatus != 1:
        frappe.throw(frappe._("Документ-підстава не проведений"))
    if not accrual.leases:
        frappe.throw(frappe._("У документі {0} немає рядків").format(source_name))
    return accrual, accrual.leases[0]


@frappe.whitelist()
def make_rent_incoming_tax_invoice(source_name):
    """A posted Rent Accrual → draft Incoming Tax Invoice: lessor, contract, the accrual as the settlement document, net and VAT."""
    accrual, row = _first_rent_row(source_name)
    frappe.has_permission("Incoming Tax Invoice", "create", throw=True)
    lease = frappe.db.get_value("Lease Agreement", row.lease, ["contract", "vat_rate"], as_dict=True)
    doc = frappe.new_doc("Incoming Tax Invoice")
    doc.operation_kind = "invoice"
    doc.organization = accrual.organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.counterparty = row.counterparty
    doc.contract = lease.contract
    doc.purchase_document_type = "Rent Accrual"
    doc.purchase_document = accrual.name
    doc.currency = frappe.db.get_value("Currency", {"name": "UAH"}, "name") or "UAH"
    doc.append(
        "items",
        {
            "item_description": frappe._("Оренда за договором {0}").format(row.lease)[:140],
            "qty": 1,
            "price": frappe.utils.flt(row.amount_net, 2),
            "vat_rate": lease.vat_rate,
            "base": frappe.utils.flt(row.amount_net, 2),
            "vat_amount": frappe.utils.flt(row.vat_amount, 2),
        },
    )
    return doc


@frappe.whitelist()
def make_rent_payment(source_name):
    """A posted Rent Accrual → draft Bank Payment «Оплата постачальнику»: lessor, contract, amount of the row."""
    from beeone_app.money.doctype.bank_payment import bank_payment_form as bank

    accrual, row = _first_rent_row(source_name)
    frappe.has_permission("Bank Payment", "create", throw=True)
    doc = frappe.new_doc("Bank Payment")
    doc.operation_kind = "supplier_payment"
    doc.organization = accrual.organization
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.counterparty = row.counterparty
    doc.bank_account = bank.main_bank_account(doc.organization)
    contract = frappe.db.get_value("Lease Agreement", row.lease, "contract")
    doc.append("payment_details", {"contract": contract, "payment_amount": frappe.utils.flt(row.amount, 2)})
    bank._apply_account(doc)
    doc.payment_purpose = f"Оплата оренди за договором {row.lease}"[:250]
    bank.calculate_totals(doc)
    return doc.as_dict()


BASIS += [
    {
        "source": "Rent Accrual",
        "target": "Incoming Tax Invoice",
        "label": "Вхідна податкова накладна",
        "method": "beeone_app.assets.platform.make_rent_incoming_tax_invoice",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
    {
        "source": "Rent Accrual",
        "target": "Bank Payment",
        "label": "Списання з рахунку (оплата постачальнику)",
        "method": "beeone_app.assets.platform.make_rent_payment",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
]


# MAI-044: Special Wear Issue → Special Wear Return / Special Wear Writeoff (warehouse, holder, rows still in use).
# Source: docs/майно/повернення-спецодягу.md, docs/майно/списання-спецодягу.md (Введення на підставі).
def _special_wear_remainder(issue):
    """The items of the posted issue still in use at its holder: [(item, quantity)], from the lots of the issue."""
    rows = frappe.db.sql(
        """select item, sum(quantity) from "tabSpecial Wear In Use"
        where issue_line like %s and organization = %s
          and coalesce(employee, '') = %s and coalesce(department, '') = %s
        group by item having sum(quantity) > 0.0005
        order by min(line_no), item""",
        (
            issue.name.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + ":%",
            issue.organization,
            issue.employee or "",
            issue.department or "",
        ),
    )
    return rows


def _special_wear_target(source_name, target, with_warehouse):
    issue = frappe.get_doc("Special Wear Issue", source_name)
    if issue.docstatus != 1:
        frappe.throw(frappe._("Документ-підстава не проведений"))
    frappe.has_permission(target, "create", throw=True)
    doc = frappe.new_doc(target)
    doc.organization = issue.organization
    if with_warehouse:
        doc.warehouse = issue.warehouse
    doc.employee = issue.employee
    doc.department = issue.department
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    for item, quantity in _special_wear_remainder(issue):
        doc.append("items", {"item": item, "quantity": quantity})
    return doc


@frappe.whitelist()
def make_special_wear_return(source_name):
    """A posted Special Wear Issue → draft Special Wear Return: warehouse, holder, rows with the quantity still in use."""
    return _special_wear_target(source_name, "Special Wear Return", True)


@frappe.whitelist()
def make_special_wear_writeoff(source_name):
    """A posted Special Wear Issue → draft Special Wear Writeoff: holder, rows with the quantity still in use."""
    return _special_wear_target(source_name, "Special Wear Writeoff", False)


BASIS += [
    {
        "source": "Special Wear Issue",
        "target": "Special Wear Return",
        "label": "Повернення спецодягу",
        "method": "beeone_app.assets.platform.make_special_wear_return",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
    {
        "source": "Special Wear Issue",
        "target": "Special Wear Writeoff",
        "label": "Списання спецодягу",
        "method": "beeone_app.assets.platform.make_special_wear_writeoff",
        "args": {"source_name": "{name}"},
        "submitted": True,
    },
]


# MAY-03-4: create on the basis of a posted Asset Count (docs/майно/інвентаризація-майна.md, «Введення на підставі»):
# a shortage → Asset Disposal «Нестача при інвентаризації», a surplus → Asset Acquisition «Оприбуткування лишку»,
# a mismatch of the department / person → Asset Transfer (only the rows with a mismatch).
def _count_rows(source_name, sign):
    count = frappe.get_doc("Asset Count", source_name)
    rows = [row for row in count.get("assets") or [] if (frappe.utils.flt(row.deviation_qty) < 0) == (sign < 0) and frappe.utils.flt(row.deviation_qty)]
    return count, rows


def _new_from_count(doctype, count):
    frappe.has_permission(doctype, "create", throw=True)
    doc = frappe.new_doc(doctype)
    doc.organization = count.organization
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    return doc


@frappe.whitelist()
def make_disposal_from_count(source_name):
    """Asset Count → draft Asset Disposal (shortage): the rows with a shortage, cost and depreciation from the register."""
    from beeone_app.assets import asset_movements as movements

    count, rows = _count_rows(source_name, -1)
    doc = _new_from_count("Asset Disposal", count)
    doc.operation_kind = "shortage"
    doc.asset_count = count.name
    doc.income_expense_item = frappe.db.get_value("Income Expense Item", {"predefined_id": "shortage"}, "name")
    doc.business_line = frappe.db.get_single_value("BeeOne Settings", "default_business_line")
    for row in rows:
        cost, depreciation, _qty = movements._balance(doc, count.organization, row.asset, row.department, row.responsible)
        doc.append("assets", {
            "asset": row.asset,
            "department": row.department,
            "cost": float(cost),
            "depreciation_before": float(depreciation),
            "final_depreciation": 0,
            "residual_value": float(cost - depreciation),
        })
    return doc


@frappe.whitelist()
def make_acquisition_from_count(source_name):
    """Asset Count → draft Asset Acquisition (surplus): the rows with a surplus; the cost is entered at the acquisition."""
    count, rows = _count_rows(source_name, 1)
    doc = _new_from_count("Asset Acquisition", count)
    doc.operation_kind = "surplus"
    doc.department = count.department
    doc.responsible = count.responsible
    for row in rows:
        doc.append("assets", {"asset": row.asset, "cost": 0, "commissioning_date": doc.posting_date})
    return doc


@frappe.whitelist()
def make_transfer_from_count(source_name):
    """Asset Count → draft Asset Transfer: the assets whose department / person differs from the register."""
    count = frappe.get_doc("Asset Count", source_name)
    doc = _new_from_count("Asset Transfer", count)
    for row in count.get("assets") or []:
        if not frappe.utils.flt(row.actual_qty):
            continue
        if (row.department or None) != (count.department or None) or (row.responsible or None) != (count.responsible or None):
            doc.append("assets", {
                "asset": row.asset,
                "department_from": row.department,
                "responsible_from": row.responsible,
                "department_to": count.department,
                "responsible_to": count.responsible,
            })
    return doc


BASIS += [
    {
        "source": "Asset Count",
        "target": target,
        "label": label,
        "method": f"beeone_app.assets.platform.{method}",
        "args": {"source_name": "{name}"},
        "submitted": True,
    }
    for target, label, method in (
        ("Asset Disposal", "Списання майна", "make_disposal_from_count"),
        ("Asset Acquisition", "Прийняття до обліку майна", "make_acquisition_from_count"),
        ("Asset Transfer", "Переміщення майна", "make_transfer_from_count"),
    )
]

# T-2548: the operations with fixed assets and their reports were reachable only through «Ввести на підставі»
for _doctype, _sub, _col in (
    ("Asset Acquisition", "Необоротні активи", None),
    ("Asset Transfer", "Необоротні активи", None),
    ("Asset Modernization", "Необоротні активи", None),
    ("Asset Revaluation", "Необоротні активи", None),
    ("Asset Impairment", "Необоротні активи", None),
    ("Depreciation", "Амортизація", None),
    ("Asset Disposal", "Необоротні активи", None),
    ("Asset Count", "Необоротні активи", None),
    ("Leased Asset Receipt", "Оренда", None),
    ("Leased Asset Return", "Оренда", None),
    ("Asset Register Report", "Необоротні активи", "reps"),
    ("Fixed Asset Card", "Необоротні активи", "reps"),
    ("Lease Obligations Report", "Оренда", "reps"),
    ("Special Wear In Use Report", "Спецодяг", "reps"),
):
    DESK["assets"].append(
        {"doctype": _doctype, "subsection": _sub, "functional_option": "use_fixed_assets", **({"column": _col} if _col else {})}
    )


# T-2549 (docs/майно/необоротні-активи.md «Форми»): the commands «Прийняти до обліку» and «Списати» of the asset card
def _asset_place(asset):
    """(organization, department) where the asset is now by the «Майно» register; (None, None) when it is nowhere."""
    rows = frappe.db.sql(
        """select organization, department from "tabAsset Balance" where asset = %s
        group by organization, department having sum(qty) > 0
        order by max(posting_date) desc, max(posting_time) desc limit 1""",
        asset,
    )
    return rows[0] if rows else (None, None)


@frappe.whitelist()
def make_acquisition_from_asset(source_name):
    """Fixed Asset card → draft Asset Acquisition «з капітальних інвестицій» with the asset and its default depreciation."""
    frappe.has_permission("Asset Acquisition", "create", throw=True)
    asset = frappe.get_doc("Fixed Asset", source_name)
    if asset.get("is_group"):
        frappe.throw(frappe._("Група активів не приймається до обліку"))
    if asset.get("asset_state") != "not_accepted" or _asset_place(source_name)[0]:
        frappe.throw(frappe._("Актив „{0}“ уже прийнято до обліку").format(asset.get("title") or source_name))
    doc = frappe.new_doc("Asset Acquisition")
    doc.operation_kind = "from_investments"
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.append("assets", {
        "asset": source_name,
        "qty": 1,
        "commissioning_date": doc.posting_date,
        "depreciation_method": asset.get("depreciation_method") or "straight_line",
        "useful_life_months": asset.get("useful_life_months"),
        "liquidation_value": asset.get("liquidation_value"),
    })
    return doc


@frappe.whitelist()
def make_disposal_from_asset(source_name):
    """Fixed Asset card → draft Asset Disposal «Списання» of the asset from its organization and department."""
    frappe.has_permission("Asset Disposal", "create", throw=True)
    organization, department = _asset_place(source_name)
    if not organization:
        title = frappe.db.get_value("Fixed Asset", source_name, "title") or source_name
        frappe.throw(frappe._("Актив „{0}“ не прийнято до обліку або вже списано").format(title))
    doc = frappe.new_doc("Asset Disposal")
    doc.operation_kind = "write_off"
    doc.organization = organization
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.append("assets", {"asset": source_name, "department": department})
    return doc


BASIS += [
    {
        "source": "Fixed Asset",
        "target": "Asset Acquisition",
        "label": "Прийняти до обліку",
        "method": "beeone_app.assets.platform.make_acquisition_from_asset",
        "args": {"source_name": "{name}"},
        "submitted": False,
        "when": {"asset_state": ["not_accepted"]},
    },
    {
        "source": "Fixed Asset",
        "target": "Asset Disposal",
        "label": "Списати",
        "method": "beeone_app.assets.platform.make_disposal_from_asset",
        "args": {"source_name": "{name}"},
        "submitted": False,
        "when": {"asset_state": ["in_use"]},
    },
]


# T-3068: the main print form of an asset document is the form of 1C UTP 1.2.76.1 (docs/компанія/друковані-форми-1с.md).
def print_main_formats():
    return {
        "Asset Acquisition": "Форма ОЗ-1 (1С)",
        "Asset Transfer": "Форма ОЗ-1 (упр. облік) (1С)",
        "Asset Disposal": "Форма ОЗ-3(упр. облік) (1С)",
        "Asset Modernization": "Форма ОЗ-2(упр. облік) (1С)",
        "Special Wear Issue": "Відомість МШ-2 (1С)",
        "Special Wear Writeoff": "Відомість МШ-8 (1С)",
        "Asset Count": "Інвентаризаційний опис (1С)",
    }
