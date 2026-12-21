# Predefined elements cannot be deleted: the platform check runs before delete.
DOC_EVENTS = {
    "Customer Order State": {
        "on_trash": "frappe.beeone.catalog.on_before_delete",
        "before_insert": "beeone_app.sales.doctype.customer_order_state.customer_order_state_form.assign_code",
    },
    # The head of the company may post with a negative balance (PRD-008); Frappe has no role inheritance.
    "User": {"validate": "beeone_app.sales.platform.grant_head_posting_roles"},
    # unposting in a closed period is refused with the Ukrainian text (PRD-093)
    "Service Act": {"before_cancel": "beeone_app.sales.doctype.service_act.service_act_post_checks.check_unpost"},
    # unposting in a closed period is refused with the Ukrainian text (PRD-044)
    "Sales Invoice for Payment": {
        "before_cancel": "beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_post_checks.check_unpost"
    },
}

# A posted Customer Order and Sales Invoice for Payment are edited in place (П17); its changes are logged.
POSTED_EDITABLE = ["Customer Order", "Sales Invoice for Payment", "Sales Shipment", "Service Act", "Customer Return", "Commission Agent Report"]
CHANGE_LOG = ["Customer Order", "Sales Invoice for Payment", "Sales Shipment", "Service Act", "Customer Return", "Commission Agent Report"]

_MANAGERS = ["Менеджер з продажу", "Керівник"]

# State machine of the Customer Order by groups of `Customer Order State.state_group` (PRD-033).
STATUS_MACHINES = {
    "Customer Order": {
        "field": "order_state",
        "transitions": {
            ("open", "in_progress"): {"command": "Взяти в роботу", "roles": _MANAGERS},
            ("in_progress", "completed"): {"command": "Завершити", "roles": _MANAGERS},
            ("open", "canceled"): {"command": "Скасувати", "roles": _MANAGERS},
            ("in_progress", "canceled"): {"command": "Скасувати", "roles": _MANAGERS},
            ("canceled", "open"): {"command": "Відкрити знову", "roles": _MANAGERS},
            ("completed", "in_progress"): {"command": "Повернути в роботу", "roles": ["Керівник"]},
        },
    },
}

# Create on the basis of a posted Customer Order (PRD-034).
_BASIS_MODULE = "beeone_app.sales.doctype.customer_order.customer_order_basis"
BASIS = [
    {
        "source": "Customer Order",
        "target": target,
        "label": label,
        "method": f"{_BASIS_MODULE}.{method}",
        "args": {"source_name": "{name}"},
        "submitted": True,
    }
    for target, label, method in (
        ("Sales Invoice for Payment", "Рахунок на оплату", "make_sales_invoice"),
        ("Sales Shipment", "Видаткова накладна", "make_sales_shipment"),
        ("Service Act", "Акт виконаних робіт", "make_service_act"),
    )
]

# Create on the basis of an Event (PRD-071): the counterparty and its main contract «З покупцем».
BASIS.append(
    {
        "source": "CRM Event",
        "target": "Sales Shipment",
        "label": "Видаткова накладна",
        "method": "beeone_app.sales.doctype.sales_shipment.sales_shipment_basis.make_sales_shipment_from_event",
        "args": {"source_name": "{name}"},
        "submitted": False,
    }
)

DESK = {
    "sales": [
        "Vehicle",
        "Driver",
        {"doctype": "Customer Order", "subsection": "Замовлення покупців"},
        {"doctype": "Sales Invoice for Payment", "subsection": "Рахунки на оплату"},
        {"doctype": "Sales Shipment", "subsection": "Відвантаження і акти"},
        {"doctype": "Service Act", "subsection": "Відвантаження і акти"},
        {"doctype": "Customer Return", "subsection": "Повернення від покупців"},
        {"doctype": "Commission Agent Report", "subsection": "Відвантаження і акти"},
        "Customer Orders Analysis",
        "Sales Documents Journal",
        {"doctype": "Sales Manager Workplace", "type": "page", "target": "sales-manager-workplace", "subsection": "Замовлення покупців"},
        {"doctype": "Gross Profit Report", "subsection": "Звіти", "column": "reps"},
    ],
}

# The right «Зміна цін у документах продажу» is a role of its own (PRD-006).
SALES_PRICE_EDITOR_ROLE = "Sales Price Editor"

# Rights of the Sales Shipment (PRD-008): posting with a negative balance, and over the credit limit.
NEGATIVE_STOCK_POSTER_ROLE = "Negative Stock Poster"
CREDIT_LIMIT_OVERRIDE_ROLE = "Credit Limit Override"
HEAD_ROLE = "Керівник"


def ensure_sales_roles():
    """Create the role of the right to change prices in sales documents when it is missing."""
    import frappe

    for role in (SALES_PRICE_EDITOR_ROLE, NEGATIVE_STOCK_POSTER_ROLE, CREDIT_LIMIT_OVERRIDE_ROLE):
        if not frappe.db.exists("Role", role):
            frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
                ignore_permissions=True
            )


def grant_head_posting_roles(doc, method=None):
    """A user with the role «Керівник» also gets the right to post with a negative balance."""
    import frappe

    roles = {row.role for row in doc.get("roles") or []}
    if HEAD_ROLE in roles and NEGATIVE_STOCK_POSTER_ROLE not in roles:
        if not frappe.db.exists("Role", NEGATIVE_STOCK_POSTER_ROLE):
            ensure_sales_roles()
        doc.append("roles", {"role": NEGATIVE_STOCK_POSTER_ROLE})


def ensure_customer_order_state_catalog():
    """Ensure the Customer Order State catalog metadata is registered."""
    import frappe

    catalog_doctype = "Customer Order State"
    matches = frappe.get_all(
        "Catalog",
        filters={"catalog_doctype": catalog_doctype},
        pluck="name",
    )
    if len(matches) > 1:
        raise RuntimeError(f"Multiple Catalog records found for {catalog_doctype}")

    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if catalog.has_groups or catalog.predefined_field != "predefined_id":
            raise RuntimeError(
                f"Catalog {catalog.name} has incompatible configuration; "
                "expected has_groups=0 and predefined_field='predefined_id'"
            )
        return

    frappe.get_doc(
        {
            "doctype": "Catalog",
            "catalog_doctype": catalog_doctype,
            "has_groups": 0,
            "predefined_field": "predefined_id",
        }
    ).insert(ignore_permissions=True)

# Sales analysis report (PRD-013).
DESK["sales"].append("Sales Report")

# Create a Customer Order on the basis of an invoice, an event and a converted lead (PRD-036).
_FROM_BASIS_MODULE = "beeone_app.sales.doctype.customer_order.customer_order_from_basis"
BASIS += [
    {
        "source": source,
        "target": "Customer Order",
        "label": "Замовлення покупця",
        "method": f"{_FROM_BASIS_MODULE}.{method}",
        "args": {"source_name": "{name}"},
        "submitted": submitted,
        **extra,
    }
    for source, method, submitted, extra in (
        ("Sales Invoice for Payment", "make_customer_order_from_invoice", True, {}),
        ("CRM Event", "make_customer_order_from_event", False, {}),
        ("Lead", "make_customer_order_from_lead", False, {"when": "counterparty"}),
    )
]

# unposting of a Service Act with a tax invoice is refused (PRD-096); the platform merges only between modules
DOC_EVENTS["Service Act"]["before_cancel"] = [
    DOC_EVENTS["Service Act"]["before_cancel"],
    "beeone_app.sales.doctype.service_act.service_act_vat_checks.check_unpost",
]

# Create on the basis of a posted Service Act: Tax Invoice (only a taxable act), Cash Receipt, Bank Receipt (PRD-097).
_ACT_BASIS_MODULE = "beeone_app.sales.doctype.service_act.service_act_basis"
BASIS += [
    {
        "source": "Service Act",
        "target": target,
        "label": label,
        "method": f"{_ACT_BASIS_MODULE}.{method}",
        "args": {"source_name": "{name}"},
        "submitted": True,
        **extra,
    }
    for target, label, method, extra in (
        ("Tax Invoice", "Податкова накладна", "make_tax_invoice", {"when": {"vat_taxation": ["taxable"]}}),
        ("Cash Receipt", "Надходження в касу", "make_cash_receipt", {}),
        ("Bank Receipt", "Надходження на рахунок", "make_bank_receipt", {}),
    )
]

# Create on the basis of a posted Customer Order: documents of other subsystems (PRD-035); only the Event is available
# for a canceled order, the Time Sheet Entry also not for a completed one (checked by the functions).
_BASIS_OTHER_MODULE = "beeone_app.sales.doctype.customer_order.customer_order_basis_other"
BASIS += [
    {
        "source": "Customer Order",
        "target": target,
        "label": label,
        "method": f"{_BASIS_OTHER_MODULE}.{method}",
        "args": {"source_name": "{name}"},
        "submitted": True,
        **extra,
    }
    for target, label, method, extra in (
        ("Supplier Order", "Замовлення постачальнику", "make_supplier_order", {}),
        ("Production Order", "Замовлення на виробництво", "make_production_order", {}),
        ("Tax Invoice", "Податкова накладна на аванс", "make_tax_invoice", {}),
        ("CRM Event", "Подія", "make_event", {}),
        ("Time Sheet Entry", "Облік робочого часу", "make_time_sheet_entry", {}),
        ("Piecework Order", "Відрядний наряд", "make_piecework_order", {"when": {"operation_kind": ["work_order"]}}),
    )
]

# Create on the basis of a posted Sales Invoice for Payment, an Event and a converted Lead (PRD-047).
_INVOICE_BASIS = "beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_basis"
BASIS += [
    {
        "source": source,
        "target": target,
        "label": label,
        "method": f"{_INVOICE_BASIS}.{method}",
        "args": {"source_name": "{name}"},
        "submitted": submitted,
        **extra,
    }
    for source, target, label, method, submitted, extra in (
        ("Sales Invoice for Payment", "Cash Receipt", "Надходження в касу", "make_cash_receipt", True, {}),
        ("Sales Invoice for Payment", "Bank Receipt", "Надходження на рахунок", "make_bank_receipt", True, {}),
        ("Sales Invoice for Payment", "Card Payment", "Операція з платіжною карткою", "make_card_payment", True, {}),
        ("Sales Invoice for Payment", "Sales Shipment", "Видаткова накладна", "make_sales_shipment", True, {}),
        ("Sales Invoice for Payment", "Service Act", "Акт виконаних робіт", "make_service_act", True, {}),  # T-2760
        ("CRM Event", "Sales Invoice for Payment", "Рахунок на оплату", "make_invoice_from_event", False, {}),
        ("Lead", "Sales Invoice for Payment", "Рахунок на оплату", "make_invoice_from_lead", False, {"when": "counterparty"}),
    )
]

# Colors of the calculated statuses of the Sales Invoice for Payment list (PRD-046); the statuses are not a state catalog.
STATUS_COLORS = {
    "Sales Invoice for Payment": {
        "Не оплачений": "gray",
        "Частково оплачений": "yellow",
        "Оплачений": "green",
        "Прострочений": "red",
        "Недійсний": "gray strikethrough",
        "Не проведено": "light-gray",
    },
}

# Create on the basis of a posted Sales Shipment: Tax Invoice (taxable sale), Cash Receipt, Bank Receipt (PRD-073).
# The Warehouse Issue Order is registered by `beeone_app/inventory/platform.py` (SKL-072).
_SHIPMENT_BASIS_DOCS = "beeone_app.sales.doctype.sales_shipment.sales_shipment_basis_docs"
BASIS += [
    {
        "source": "Sales Shipment",
        "target": target,
        "label": label,
        "method": f"{_SHIPMENT_BASIS_DOCS}.{method}",
        "args": {"source_name": "{name}"},
        "submitted": True,
        "when": when,
    }
    for target, label, method, when in (
        (
            "Tax Invoice",
            "Податкова накладна",
            "make_tax_invoice",
            {"vat_taxation": ["taxable"], "operation_kind": ["sale"]},
        ),
        ("Cash Receipt", "Надходження в касу", "make_cash_receipt", {"operation_kind": ["sale"]}),
        ("Bank Receipt", "Надходження на рахунок", "make_bank_receipt", {"operation_kind": ["sale"]}),
    )
]

# PRD-070: unposting of a Sales Shipment with a posted tax invoice / commission agent report is refused
DOC_EVENTS.setdefault("Sales Shipment", {})["before_cancel"] = [
    "beeone_app.sales.doctype.sales_shipment.sales_shipment_edit_checks.check_unpost"
]

# Create on the basis of a posted Sales Shipment: Customer Return, Commission Agent Report, Asset Disposal (PRD-072).
_SHIPMENT_BASIS_OUT = "beeone_app.sales.doctype.sales_shipment.sales_shipment_basis_out"
BASIS += [
    {
        "source": "Sales Shipment",
        "target": target,
        "label": label,
        "method": f"{_SHIPMENT_BASIS_OUT}.{method}",
        "args": {"source_name": "{name}"},
        "submitted": True,
        "when": when,
    }
    for target, label, method, when in (
        ("Customer Return", "Повернення від покупця", "make_customer_return", {"operation_kind": ["sale"]}),
        (
            "Commission Agent Report",
            "Звіт комісіонера",
            "make_commission_report",
            {"operation_kind": ["commission_transfer"]},
        ),
        ("Asset Disposal", "Списання майна", "make_asset_disposal", {"operation_kind": ["sale"]}),
    )
]


def print_main_formats():
    """Main print form of a sales document: the print menu opens it first (docs/продажі/видаткова-накладна.md:636, рахунок-на-оплату.md:384)."""
    return {"Sales Shipment": "sales_shipment", "Sales Invoice for Payment": "Invoice for Payment"}


_print_main_formats_before_t2776 = print_main_formats


def print_main_formats():
    """Use the invoice's own QR template (T-2776), retaining the other main forms."""
    formats = _print_main_formats_before_t2776()
    formats["Sales Invoice for Payment"] = "sales_invoice_for_payment_form"
    # the forms «… (1С)» added by T-3065 must not take the first place by the name (company/printing.py: main_format)
    formats.update({"Customer Order": "Замовлення покупця (1С)", "Customer Return": "Повернення від покупця (1С)",
        "Reconciliation Act": "Акт звірки (1С)"})
    return formats


# ---------------------------------------------------------------- T-2788: delivery services, express waybills, «Відправки»
# docs/доставка/. The code lives in beeone_app/delivery; the DocTypes belong to this module.
POSTED_EDITABLE.append("Express Waybill")
CHANGE_LOG.append("Express Waybill")
DESK["sales"] += [
    {"doctype": "Delivery Workplace", "type": "page", "target": "delivery-workplace", "subsection": "Доставка", "functional_option": "use_delivery"},
    {"doctype": "Express Waybill", "subsection": "Доставка", "functional_option": "use_delivery"},
    {"doctype": "Delivery Registry", "subsection": "Доставка", "functional_option": "use_delivery"},
    {"doctype": "Delivery Cash On Delivery Report", "subsection": "Доставка", "column": "reps", "functional_option": "use_delivery"},
]

PERMISSIONS = {
    **globals().get("PERMISSIONS", {}),
    "has_permission": {
        **globals().get("PERMISSIONS", {}).get("has_permission", {}),
        "Express Waybill": "beeone_app.sales.doctype.express_waybill.express_waybill.has_permission",
    },
    "permission_query_conditions": {
        **globals().get("PERMISSIONS", {}).get("permission_query_conditions", {}),
        "Express Waybill": "beeone_app.sales.doctype.express_waybill.express_waybill.permission_query_conditions",
    },
}

# the schedule: the statuses every 30 minutes (the nightly gap is filtered in the job), the directories at 03:00
SCHEDULED_JOBS = [
    *globals().get("SCHEDULED_JOBS", []),
    {"cron": "*/30 * * * *", "method": "beeone_app.delivery.statuses.poll_all"},
    {"cron": "0 3 * * *", "method": "beeone_app.delivery.directories.nightly_refresh"},
]

BASIS += [
    {
        "source": "Sales Shipment",
        "target": "Express Waybill",
        "label": "Експрес-накладна",
        "method": "beeone_app.delivery.basis.make_waybill_from_shipment",
        "args": {"source_name": "{name}"},
        "submitted": True,
        "when": {"operation_kind": ["sale"]},
    },
    {
        "source": "Customer Order",
        "target": "Express Waybill",
        "label": "Експрес-накладна",
        "method": "beeone_app.delivery.basis.make_waybill_from_order",
        "args": {"source_name": "{name}"},
        "submitted": False,
    },
    {
        "source": "Express Waybill",
        "target": "Customer Return",
        "label": "Повернення від покупця",
        "method": "beeone_app.delivery.basis.make_customer_return_from_waybill",
        "args": {"source_name": "{name}"},
        "submitted": False,
        "when": {"state": ["refused", "returned"]},
    },
]

# the sender of the delivery service sees the sales (the section «Доставка») and the settlements (the transfer of the cash on delivery)
ROLE_DESKS = {**globals().get("ROLE_DESKS", {}), "Менеджер доставки": ["dashboard", "sales", "finance_treasury"]}
