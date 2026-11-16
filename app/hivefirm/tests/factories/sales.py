# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Фабрики тестових даних для підсистеми продажів."""

from hivefirm.tests.factories import make_tag

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None


def make_customer_order_state(**values):
    """Створює Customer Order State з унікальним кодом і назвою."""
    tag = make_tag(6)
    defaults = {
        "doctype": "Customer Order State",
        "code": tag[:9],
        "title": f"Customer order state {tag}",
        "state_group": "open",
        "color": None,
        "sort_order": 0,
        "for_work_orders": 0,
        "comment": None,
        "deletion_mark": 0,
        "predefined_id": None,
    }
    defaults.update(values)

    if frappe and hasattr(frappe, "get_doc"):
        doc = frappe.get_doc(defaults)
        if hasattr(frappe, "db") and frappe.db:
            doc.insert(ignore_permissions=True)
        return doc

    from hivefirm.sales.doctype.customer_order_state.customer_order_state import CustomerOrderState

    return CustomerOrderState(defaults)


def _order_line(item, qty=2, price=10):
    """A line of a Customer Order table: the item's own unit and VAT rate, amounts counted by А2 (price without VAT)."""
    rate = frappe.db.get_value("VAT Rate", item.vat_rate, "rate") or 0
    amount = round(qty * price, 2)
    vat_amount = round(amount * rate / 100, 2)
    return {
        "item": item.name,
        "qty": qty,
        "uom_doctype": "UOM",
        "uom": item.stock_uom,
        "conversion_factor": 1,
        "price": price,
        "amount": amount,
        "vat_rate": item.vat_rate,
        "vat_amount": vat_amount,
        "total": round(amount + vat_amount, 2),
    }


def make_customer_order(**values):
    """Create a valid Customer Order: organization, customer with a «with customer» contract, accounting currency,
    state, department and one inventory row; `operation_kind="work_order"` adds a row to `works` and `performers`."""
    from hivefirm.tests.factories.company import make_business_unit, make_currency, make_organization
    from hivefirm.tests.factories.counterparties import make_counterparty, make_counterparty_contract
    from hivefirm.tests.factories.payroll import make_employee
    from hivefirm.tests.factories.products import make_item

    organization = values.get("organization") or make_organization().name
    counterparty = values.get("counterparty") or make_counterparty().name
    currency = values.get("currency") or make_currency("UAH").name
    if "contract" in values:
        contract = values["contract"]
    else:
        contract = make_counterparty_contract(
            counterparty=counterparty,
            organization=organization,
            contract_kind="with_customer",
            settlement_currency=currency,
        ).name
    defaults = {
        "doctype": "Customer Order",
        "operation_kind": "sale",
        "posting_date": "2026-06-15",
        "organization": organization,
        "counterparty": counterparty,
        "contract": contract,
        "currency": currency,
        "exchange_rate": 1,
        "exchange_multiplicity": 1,
        "vat_taxation": "taxable",
        "order_state": values.get("order_state") or make_customer_order_state().name,
        "department": values.get("department") or make_business_unit(unit_type="department").name,
    }
    if values.get("operation_kind") == "work_order":
        service = make_item(item_type="service")
        material = make_item()
        defaults.update(
            work_start="2026-06-15 09:00:00",
            work_end="2026-06-15 11:00:00",
            works=[{**_order_line(service), "duration_hours": 2}],
            materials=[{**_order_line(material), "source_kind": "own"}],
            performers=[
                {
                    "employee": make_employee().name,
                    "line_start": "2026-06-15 09:00:00",
                    "line_end": "2026-06-15 11:00:00",
                    "hours": 2,
                }
            ],
        )
    else:
        defaults["inventory"] = [_order_line(make_item())]
    defaults.update(values)
    doc = frappe.get_doc(defaults)
    doc.insert(ignore_permissions=True)
    return doc
