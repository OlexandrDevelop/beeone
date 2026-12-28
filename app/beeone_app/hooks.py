import beeone_app.core.platform as _hf_platform
import beeone_app.core.translations as _hf_translations

app_name = "beeone_app"
app_title = "BeeOne"
app_publisher = "BeeOne"
app_description = "BeeOne — облік підприємства"
app_email = "dev@beeone.tech"
app_license = "mit"

# версія продукту BeeOne — одна для інтерфейсу, образу й програми на ПК (T-2727)
product_title = "BeeOne"
product_version = __import__("beeone_app").__version__

required_apps = ["frappe"]

# the required BeeOne Settings constants of a clean test site (dev/stack.sh reset)
before_tests = "beeone_app.tests.bootstrap.before_tests"

after_install = [
    "beeone_app.core.install.after_install",
    "beeone_app.company.data.ensure_predefined_business_units",
    "beeone_app.company.setup.attribute_sets.ensure_common_sets",
]


def ensure_document_movements(document_type, registers):
    """Declare the registers a document writes (Document Movements); idempotent, keeps the order of `registers`."""
    import frappe
    from frappe.beeone.registers import meta

    if frappe.db.exists("Document Movements", document_type):
        doc = frappe.get_doc("Document Movements", document_type)
        if [row.register for row in doc.registers] == registers:
            return
        doc.set("registers", [{"register": register} for register in registers])
        doc.save(ignore_permissions=True)
    else:
        frappe.get_doc(
            {
                "doctype": "Document Movements",
                "document_type": document_type,
                "registers": [{"register": register} for register in registers],
            }
        ).insert(ignore_permissions=True)
    meta.clear_cache()


def run_after_migrate():
    """Run core synchronization, then register Sales catalog metadata."""
    _hf_platform.after_migrate()

    # every register and every document's register list (Document Movements)
    from beeone_app.core.registration import ensure_all

    ensure_all()

    from beeone_app.company.platform import ensure_numbering_setting

    ensure_numbering_setting()

    from beeone_app.company.numbering_defaults import apply_default_prefixes

    apply_default_prefixes()

    from beeone_app.company.data import ensure_predefined_business_units

    ensure_predefined_business_units()

    from beeone_app.company.platform import ensure_currency_rate_register

    ensure_currency_rate_register()

    from beeone_app.company.tax_parameters import seed_single_tax_parameters

    seed_single_tax_parameters()

    from beeone_app.assets.platform import ensure_fixed_asset_catalog

    ensure_fixed_asset_catalog()

    from beeone_app.inventory.platform import (
        ensure_bin_manager_role,
        ensure_stock_count_poster_role,
        ensure_storage_bin_catalog,
    )

    ensure_bin_manager_role()
    ensure_stock_count_poster_role()
    ensure_storage_bin_catalog()

    # totals and indexes of the stock registers (SKL-018): the Register records of an existing site are updated
    from beeone_app.inventory.doctype.consignment_stock import consignment_stock
    from beeone_app.inventory.doctype.serial_numbers_stock import serial_numbers_stock
    from beeone_app.inventory.doctype.stock_in_warehouses import stock_in_warehouses
    from beeone_app.inventory.doctype.stock_to_receive import stock_to_receive
    from beeone_app.inventory.doctype.stock_to_ship import stock_to_ship

    for module in (stock_in_warehouses, stock_to_receive, stock_to_ship, consignment_stock, serial_numbers_stock):
        module.ensure_register()

    # totals and indexes of the register «Stock» (SKL-017)
    from beeone_app.inventory.doctype.stock import stock as stock_register

    stock_register.ensure_register()

    from beeone_app.sales.doctype.customer_orders_register import customer_orders_register

    customer_orders_register.ensure_register()

    # registers written by the Customer Order (PRD-031): both exist now
    from beeone_app.sales.doctype.customer_order.customer_order_registers import ensure_movement_registers

    ensure_movement_registers()

    from beeone_app.sales.doctype.invoices_for_payment_register import invoices_for_payment_register

    invoices_for_payment_register.ensure_register()

    from beeone_app.vat.doctype.vat_first_event import vat_first_event

    vat_first_event.ensure_register()

    from beeone_app.sales.platform import ensure_customer_order_state_catalog

    ensure_customer_order_state_catalog()

    from beeone_app.sales.platform import ensure_sales_roles

    ensure_sales_roles()

    from beeone_app.payroll.platform import ensure_payroll_roles

    ensure_payroll_roles()

    from beeone_app.payroll.doctype.planned_earnings import planned_earnings

    planned_earnings.ensure_register()

    from beeone_app.counterparties.platform import ensure_counterparty_contract_catalog

    ensure_counterparty_contract_catalog()

    from beeone_app.sales.setup.customer_order_states import ensure_predefined_states

    ensure_predefined_states()

    from beeone_app.purchases.setup.supplier_order_states import ensure_predefined_states as ensure_supplier_order_states

    ensure_supplier_order_states()

    from beeone_app.products.data_uom import ensure_predefined

    ensure_predefined()

    from beeone_app.payroll.setup.earning_kinds import ensure_predefined_kinds

    ensure_predefined_kinds()

    from beeone_app.payroll.setup.work_schedules import ensure_predefined_schedule

    ensure_predefined_schedule()

    from beeone_app.counterparties.data import ensure_predefined as ensure_predefined_counterparties

    ensure_predefined_counterparties()

    from beeone_app.finance.management_ledger import ensure_management_ledger

    ensure_management_ledger()

    from beeone_app.money.doctype.bank_exchange_run.bank_exchange_run import ensure_exchange_log_permissions

    ensure_exchange_log_permissions()

    from beeone_app.budgeting.setup import ensure_scenario_catalog

    ensure_scenario_catalog()

    # register written by the Hire Transfer Dismissal (ZAR-025)
    from beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal import ensure_movement_registers

    ensure_movement_registers()


after_migrate = "beeone_app.hooks.run_after_migrate"

boot_session = "beeone_app.core.platform.boot_session"

app_include_js = ["/assets/beeone_app/js/beeone_forms.js", "/assets/beeone_app/js/beeone_units.js", "/assets/beeone_app/js/beeone_form_layout.js", "/assets/beeone_app/js/beeone_settings_client.js", "/assets/beeone_app/js/beeone_print.js", "/assets/beeone_app/js/beeone_attributes.js", "/assets/beeone_app/js/beeone_options.js"]

# BeeOne hooks mapped through beeone_app.core.platform
beeone_posted_editable = _hf_platform.get_posted_editable()
# the 1C model: a cancel (unposting) of a document returns it to a draft, there is no cancelled state
beeone_cancel_to_draft = ["*"]
# КЕП ДСТУ 4145 through the signing service services/sign (docs/інтеграції/підпис-кеп.md)
beeone_signature_providers = {"dstu_server": "beeone_app.tax_reporting.integrations.sign_service.DstuServerSignature"}
beeone_status_machines = "beeone_app.core.platform.get_status_machines"
# the item of the document lines is searched (where it is ordered, shipped, received): its links get an index
beeone_indexed_link_doctypes = ["Item"]
beeone_change_log_doctypes = _hf_platform.get_change_log()
beeone_sections = "beeone_app.core.platform.get_beeone_sections"
beeone_role_desks = "beeone_app.core.platform.get_beeone_role_desks"
beeone_accounting_totals = _hf_platform.get_accounting_totals()
beeone_translation_files = _hf_translations.get_translation_files()
beeone_validators = _hf_platform.get_beeone_validators()
beeone_formats = _hf_platform.get_beeone_formats()
beeone_exchange_handlers = _hf_platform.get_exchange_handlers()
amount_in_words = _hf_platform.get_amount_in_words_hooks()
basis_map = _hf_platform.get_basis_map()

doc_events = _hf_platform.get_doc_events()
# operational / non-operational posting as in 1C:УНФ: the balances at the moment of the document and after it
for _event, _handler in (
    ("before_cancel", "beeone_app.core.posting_control.remember_keys"),
    ("before_repost", "beeone_app.core.posting_control.remember_keys"),
    ("on_submit", "beeone_app.core.posting_control.check_in_time"),
    ("on_cancel", "beeone_app.core.posting_control.check_in_time"),
    ("on_repost", "beeone_app.core.posting_control.check_in_time"),
    # T-2739: номер документа унікальний у межах виду й року, як у 1С
    ("validate", "beeone_app.core.numbering.check_number"),
    # одиниця рядка — базова або упаковка номенклатури рядка, хоч хто заповнив рядок (форма, API, введення на підставі)
    ("before_validate", "beeone_app.products.units.validate_units"),
):
    _handlers = doc_events.setdefault("*", {}).setdefault(_event, [])
    if isinstance(_handlers, str):
        _handlers = doc_events["*"][_event] = [_handlers]
    _handlers.append(_handler)
# the shared copies of the catalogs «Номенклатура» / «Контрагенти» are renewed by a posting and by a change of their elements
for _event in ("on_submit", "on_cancel", "on_repost", "on_update", "on_trash", "after_rename"):
    _handlers = doc_events.setdefault("*", {}).setdefault(_event, [])
    if isinstance(_handlers, str):
        _handlers = doc_events["*"][_event] = [_handlers]
    _handlers.append("beeone_app.core.catalog_cache.on_change")
# T-2751: the cached map of Link fields (company.utils.link_fields) follows a change of meta after its commit
for _doctype in ("DocType", "Custom Field", "Property Setter"):
    for _event in ("on_update", "on_trash"):
        _handlers = doc_events.setdefault(_doctype, {}).setdefault(_event, [])
        if isinstance(_handlers, str):
            _handlers = doc_events[_doctype][_event] = [_handlers]
        _handlers.append("beeone_app.company.utils.drop_link_fields")
beeone_operational_posting = ["beeone_app.core.posting_control.operational_doctypes"]
extend_doctype_class = _hf_platform.get_extend_classes()

has_permission = {
    "Bank Account": "beeone_app.company.doctype.bank_account.bank_account.has_permission",
    "POS Register": "beeone_app.retail.doctype.pos_register.pos_register.has_permission",
    "Fixed Asset": "beeone_app.assets.doctype.fixed_asset.fixed_asset.has_permission",
    "Serial Number": "beeone_app.products.doctype.serial_number.serial_number.has_permission",
    "Employee": "beeone_app.payroll.doctype.employee.employee.has_permission",
    "Time Sheet Entry": "beeone_app.services.doctype.time_sheet_entry.time_sheet_entry.has_permission",
    "Cash Payment": "beeone_app.money.doctype.cash_payment.cash_payment.has_permission",
    "Cash Receipt": "beeone_app.money.doctype.cash_receipt.cash_receipt.has_permission",
    "Card Payment": "beeone_app.money.doctype.card_payment.card_payment.has_permission",
    "Bank Statement Line": "beeone_app.money.doctype.bank_statement_line.bank_statement_line.has_permission",
    "User Default": "beeone_app.company.doctype.user_default.user_default.has_permission",
    "Print Form Setting": "beeone_app.company.doctype.print_form_setting.print_form_setting.has_permission",
    "Stock": "beeone_app.inventory.doctype.stock.stock.has_permission",
    "Stock Cost Layer": "beeone_app.finance.doctype.stock_cost_layer.stock_cost_layer.has_permission",
    "Work In Progress": "beeone_app.manufacturing.doctype.work_in_progress.work_in_progress.has_permission",
    "Stock In Warehouses": "beeone_app.inventory.doctype.stock_in_warehouses.stock_in_warehouses.has_permission",
    "Stock To Ship": "beeone_app.inventory.doctype.stock_to_ship.stock_to_ship.has_permission",
    "Customer Orders Register": "beeone_app.sales.doctype.customer_orders_register.customer_orders_register.has_permission",
    "Purchases Register": "beeone_app.purchases.doctype.purchases_register.purchases_register.has_permission",
    "Sales Register": "beeone_app.sales.doctype.sales_register.sales_register.has_permission",
    "Invoices for Payment Register": "beeone_app.sales.doctype.invoices_for_payment_register.invoices_for_payment_register.has_permission",
    "Stock To Receive": "beeone_app.inventory.doctype.stock_to_receive.stock_to_receive.has_permission",
    "Consignment Stock": "beeone_app.inventory.doctype.consignment_stock.consignment_stock.has_permission",
    "Serial Numbers Stock": "beeone_app.inventory.doctype.serial_numbers_stock.serial_numbers_stock.has_permission",
    "Customer Settlements": "beeone_app.settlements.doctype.customer_settlements.customer_settlements.has_permission",
    "VAT First Event": "beeone_app.vat.doctype.vat_first_event.vat_first_event.has_permission",
    "Supplier Settlements": "beeone_app.settlements.doctype.supplier_settlements.supplier_settlements.has_permission",
    "Cash Balance": "beeone_app.money.doctype.cash_balance.cash_balance.has_permission",
    "Asset Balance": "beeone_app.assets.doctype.asset_balance.asset_balance.has_permission",
    "Asset Depreciation Params": "beeone_app.assets.doctype.asset_depreciation_params.asset_depreciation_params.has_permission",
    "POS Cash Register": "beeone_app.retail.doctype.pos_cash_register.pos_cash_register.has_permission",
    "Advance Holder Settlements": "beeone_app.money.doctype.advance_holder_settlements.advance_holder_settlements.has_permission",
    "Payroll Settlements": "beeone_app.payroll.doctype.payroll_settlements.payroll_settlements.has_permission",
    "Payroll Register": "beeone_app.payroll.doctype.payroll_register.payroll_register.has_permission",
    "Payment Calendar": "beeone_app.money.doctype.payment_calendar.payment_calendar.has_permission",
    "Income Expense": "beeone_app.finance.doctype.income_expense.income_expense.has_permission",
    "Financial Result": "beeone_app.finance.doctype.financial_result.financial_result.has_permission",
    "Income Expense Cash Basis": "beeone_app.finance.doctype.income_expense_cash_basis.income_expense_cash_basis.has_permission",
    "Tax Book Entry": "beeone_app.tax_reporting.doctype.tax_book_entry.tax_book_entry.has_permission",
    "Budget Settlement": "beeone_app.tax_reporting.doctype.budget_settlement.budget_settlement.has_permission",
    "Budget Register": "beeone_app.budgeting.doctype.budget_register.budget_register.has_permission",
    "Regulated Report": "beeone_app.tax_reporting.doctype.regulated_report.regulated_report.has_permission",
    "SSC Self Calculation": "beeone_app.tax_reporting.doctype.ssc_self_calculation.ssc_self_calculation.has_permission",
    "Item Price": "beeone_app.pricing.doctype.item_price.item_price.has_permission",
    "POS Receipt": "beeone_app.retail.doctype.pos_receipt.pos_receipt.has_permission",
    "POS Return": "beeone_app.retail.doctype.pos_return.pos_return.has_permission",
    "Retail Sales Report Doc": "beeone_app.retail.doctype.retail_sales_report_doc.retail_sales_report_doc.has_permission",
    "Access Group": "beeone_app.administration.doctype.access_group.access_group.has_permission",
    "Counterparty Item Price": "beeone_app.pricing.doctype.counterparty_item_price.counterparty_item_price.has_permission",
    "CRM Event": "beeone_app.crm.doctype.crm_event.crm_event.has_permission",
    "Lead": "beeone_app.crm.doctype.lead.lead.has_permission",
    "Management Entry": "beeone_app.finance.doctype.management_entry.management_entry.has_permission",
    "Management Totals": "beeone_app.finance.doctype.management_totals.management_totals.has_permission",
    "Page": "beeone_app.money.page.bank_exchange.bank_exchange.has_permission",
    "Exchange Log": "beeone_app.money.doctype.bank_exchange_run.bank_exchange_run.has_permission_exchange_log",
    "Payment Request": "beeone_app.money.list.payment_request_has_permission",
    "Ledger Entry": "beeone_app.ledger.doctype.ledger_entry.ledger_entry.has_permission",
}
permission_query_conditions = {
    "POS Register": "beeone_app.retail.doctype.pos_register.pos_register.permission_query_conditions",
    "Fiscal Device Setting": "beeone_app.retail.doctype.fiscal_device_setting.fiscal_device_setting.permission_query_conditions",
    "Fixed Asset": "beeone_app.assets.doctype.fixed_asset.fixed_asset.permission_query_conditions",
    "Serial Number": "beeone_app.products.doctype.serial_number.serial_number.permission_query_conditions",
    "Employee": "beeone_app.payroll.doctype.employee.employee.permission_query_conditions",
    "Time Sheet Entry": "beeone_app.services.doctype.time_sheet_entry.time_sheet_entry.permission_query_conditions",
    "Cash Payment": "beeone_app.money.doctype.cash_payment.cash_payment.permission_query_conditions",
    "Cash Receipt": "beeone_app.money.doctype.cash_receipt.cash_receipt.permission_query_conditions",
    "Card Payment": "beeone_app.money.doctype.card_payment.card_payment.permission_query_conditions",
    "Bank Statement Line": "beeone_app.money.doctype.bank_statement_line.bank_statement_line.permission_query_conditions",
    "User Default": "beeone_app.company.doctype.user_default.user_default.permission_query_conditions",
    "Print Form Setting": "beeone_app.company.doctype.print_form_setting.print_form_setting.permission_query_conditions",
    "Stock": "beeone_app.inventory.doctype.stock.stock.permission_query_conditions",
    "Stock Cost Layer": "beeone_app.finance.doctype.stock_cost_layer.stock_cost_layer.permission_query_conditions",
    "Work In Progress": "beeone_app.manufacturing.doctype.work_in_progress.work_in_progress.permission_query_conditions",
    "Stock In Warehouses": "beeone_app.inventory.doctype.stock_in_warehouses.stock_in_warehouses.permission_query_conditions",
    "Stock To Ship": "beeone_app.inventory.doctype.stock_to_ship.stock_to_ship.permission_query_conditions",
    "Customer Orders Register": "beeone_app.sales.doctype.customer_orders_register.customer_orders_register.permission_query_conditions",
    "Purchases Register": "beeone_app.purchases.doctype.purchases_register.purchases_register.permission_query_conditions",
    "Sales Register": "beeone_app.sales.doctype.sales_register.sales_register.permission_query_conditions",
    "Invoices for Payment Register": "beeone_app.sales.doctype.invoices_for_payment_register.invoices_for_payment_register.permission_query_conditions",
    "Stock To Receive": "beeone_app.inventory.doctype.stock_to_receive.stock_to_receive.permission_query_conditions",
    "Consignment Stock": "beeone_app.inventory.doctype.consignment_stock.consignment_stock.permission_query_conditions",
    "Serial Numbers Stock": "beeone_app.inventory.doctype.serial_numbers_stock.serial_numbers_stock.permission_query_conditions",
    "Customer Settlements": "beeone_app.settlements.doctype.customer_settlements.customer_settlements.permission_query_conditions",
    "VAT First Event": "beeone_app.vat.doctype.vat_first_event.vat_first_event.permission_query_conditions",
    "Supplier Settlements": "beeone_app.settlements.doctype.supplier_settlements.supplier_settlements.permission_query_conditions",
    "Cash Balance": "beeone_app.money.doctype.cash_balance.cash_balance.permission_query_conditions",
    "Asset Balance": "beeone_app.assets.doctype.asset_balance.asset_balance.permission_query_conditions",
    "Asset Depreciation Params": "beeone_app.assets.doctype.asset_depreciation_params.asset_depreciation_params.permission_query_conditions",
    "POS Cash Register": "beeone_app.retail.doctype.pos_cash_register.pos_cash_register.permission_query_conditions",
    "Advance Holder Settlements": "beeone_app.money.doctype.advance_holder_settlements.advance_holder_settlements.permission_query_conditions",
    "Payroll Settlements": "beeone_app.payroll.doctype.payroll_settlements.payroll_settlements.permission_query_conditions",
    "Payroll Register": "beeone_app.payroll.doctype.payroll_register.payroll_register.permission_query_conditions",
    "Payment Calendar": "beeone_app.money.doctype.payment_calendar.payment_calendar.permission_query_conditions",
    "Income Expense": "beeone_app.finance.doctype.income_expense.income_expense.permission_query_conditions",
    "Financial Result": "beeone_app.finance.doctype.financial_result.financial_result.permission_query_conditions",
    "Income Expense Cash Basis": "beeone_app.finance.doctype.income_expense_cash_basis.income_expense_cash_basis.permission_query_conditions",
    "Tax Book Entry": "beeone_app.tax_reporting.doctype.tax_book_entry.tax_book_entry.permission_query_conditions",
    "Budget Settlement": "beeone_app.tax_reporting.doctype.budget_settlement.budget_settlement.permission_query_conditions",
    "Budget Register": "beeone_app.budgeting.doctype.budget_register.budget_register.permission_query_conditions",
    "Regulated Report": "beeone_app.tax_reporting.doctype.regulated_report.regulated_report.permission_query_conditions",
    "SSC Self Calculation": "beeone_app.tax_reporting.doctype.ssc_self_calculation.ssc_self_calculation.permission_query_conditions",
    "POS Receipt": "beeone_app.retail.doctype.pos_receipt.pos_receipt.permission_query_conditions",
    "POS Return": "beeone_app.retail.doctype.pos_return.pos_return.permission_query_conditions",
    "Retail Sales Report Doc": "beeone_app.retail.doctype.retail_sales_report_doc.retail_sales_report_doc.permission_query_conditions",
    "Access Group": "beeone_app.administration.doctype.access_group.access_group.permission_query_conditions",
    "CRM Event": "beeone_app.crm.doctype.crm_event.crm_event.permission_query_conditions",
    "Lead": "beeone_app.crm.doctype.lead.lead.permission_query_conditions",
    "Management Entry": "beeone_app.finance.doctype.management_entry.management_entry.permission_query_conditions",
    "Management Totals": "beeone_app.finance.doctype.management_totals.management_totals.permission_query_conditions",
    "Payment Request": "beeone_app.money.list.payment_request_query_conditions",
    "Ledger Entry": "beeone_app.ledger.doctype.ledger_entry.ledger_entry.permission_query_conditions",
}

# User selection must use application privacy and system-account filters.
standard_queries = {"User": "beeone_app.company.user_ext.user_query"}

# Every Employee picker (Link fields, grids, list filters, selection windows): working employees first, dismissed
# ones after them, greyed, with «звільнено з ДД.ММ.РРРР»; they stay selectable. The order "state desc" is
# working > not_hired > dismissed (docs/зарплата/співробітники.md).
link_search_inactive = {
    "Employee": {"order_by": "state desc", "notes": "beeone_app.payroll.employee_history.dismissed_notes"},
}

# BeeOne form template (groups in a grid, command bar, table parts, totals) for every DocType of the app.
beeone_form_apps = ["beeone_app"]

scheduler_events = {
    "cron": {
        "* * * * *": [
            "beeone_app.retail.tasks.auto_close_shifts",
        ],
    },
    "daily": [
        "beeone_app.payroll.employee_history.refresh_all_current_fields",
    ],
    # the receipts of ДПС of the sent reports and tax invoices (docs/звітність/подання-звітності.md)
    "hourly": [
        "beeone_app.tax_reporting.e_filing.refresh_pending",
    ],
}

# Permission hooks declared by the modules in PERMISSIONS (platform.py); an explicit entry above wins.
for _kind, _hooks in (
    ("has_permission", has_permission),
    ("permission_query_conditions", permission_query_conditions),
):
    for _doctype, _handler in _hf_platform.get_permissions(_kind).items():
        _hooks.setdefault(_doctype, _handler)

# KOM-216: context builder of the print form «Відомість введених залишків» for its Jinja template
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.company.print_format.opening_balances_sheet.opening_balances_sheet.opening_balances_sheet_context",
    ],
}

# KOM-111: option allow_posted_edit switches the platform posted_edit mechanism off
beeone_posted_edit_checks = "beeone_app.company.settings.posted_edit_check"

# FND-007: scheduled jobs declared by the modules in SCHEDULED_JOBS (platform.py)
for _job in _hf_platform.get_scheduled_jobs():
    _methods = scheduler_events.setdefault("cron", {}).setdefault(_job["cron"], [])
    if _job["method"] not in _methods:
        _methods.append(_job["method"])
# KOM-041: the command «Створити контрагента банку» lives in bank_list.js; load it on the Bank form too
doctype_js = {**globals().get("doctype_js", {}), "Bank": "company/doctype/bank/bank_list.js"}

# KOM-160: User form and list scripts
doctype_js = {**globals().get("doctype_js", {}), "User": "company/user_form.js"}
doctype_list_js = {**globals().get("doctype_list_js", {}), "User": "company/user_list.js"}

# KOM-068: Organization picker (title and code, no marked ones, User Permission applied)
standard_queries = {**globals().get("standard_queries", {}), "Organization": "beeone_app.company.doctype.organization.organization.search_link"}

# KOM-085: Cash Box picker (title; organization and currency of the document; marked and foreign ones hidden)
standard_queries = {**globals().get("standard_queries", {}), "Cash Box": "beeone_app.company.doctype.cash_box.cash_box.search_link"}

# KOM-096: Bank Account picker (owner and currency of the document; closed and marked ones hidden)
standard_queries = {**globals().get("standard_queries", {}), "Bank Account": "beeone_app.company.doctype.bank_account.bank_account.search_link"}

# PRD-099: the act list and form scripts (service_act_list.js loads on the form too)
doctype_js = {**globals().get("doctype_js", {}), "Service Act": "sales/doctype/service_act/service_act_list.js"}

# ZAR-028: context builders of the print forms of Hire Transfer Dismissal (orders П-1, П-5, П-4)
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.payroll.print_format.hr_orders.hire_order_context",
        "beeone_app.payroll.print_format.hr_orders.transfer_order_context",
        "beeone_app.payroll.print_format.hr_orders.dismissal_order_context",
    ],
}

# ZAR-029: posting of Hire Transfer Dismissal needs the right «Проведення кадрових документів»
has_permission = {**globals().get("has_permission", {}), "Hire Transfer Dismissal": "beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_list.has_permission"}
# KOM-076: Business Unit picker (title and code; elements or groups; unit_types filter; marked ones hidden)
standard_queries = {**globals().get("standard_queries", {}), "Business Unit": "beeone_app.company.doctype.business_unit.business_unit.search_link"}


# PRD-074: context builder of the print forms «Видаткова накладна» and «Рахунок-фактура» of Sales Shipment
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.sales.print_format.sales_shipment.context.build_context",
        # VYR-021: rows of the print form «Звіт про використання давальницької сировини»
        "beeone_app.manufacturing.print_format.toller_report.context.toller_report_lines",
    ],
}

# KOM-176: Print Format list/editor and Print Form Setting list/form scripts
doctype_list_js = {**globals().get("doctype_list_js", {}), "Print Format": "company/print_format_list.js", "Print Form Setting": "company/doctype/print_form_setting/print_form_setting.js"}
doctype_js = {**globals().get("doctype_js", {}), "Print Format": "company/print_format_form.js", "Print Form Setting": "company/doctype/print_form_setting/print_form_setting.js"}

# KNT-061: print context of the Counterparty Dossier
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.counterparties.dossier.counterparty_dossier_context",
    ],
}

# ZAR-074: context builders of the print forms of Payroll Accrual («Розрахункова відомість», «Зведення по видах»)
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.payroll.print_format.payroll_prints.payroll_sheet_context",
        "beeone_app.payroll.print_format.payroll_prints.payroll_summary_context",
    ],
}

# ZAR-075: posting of Payroll Accrual needs the right «Проведення нарахування зарплати»
has_permission = {**globals().get("has_permission", {}), "Payroll Accrual": "beeone_app.payroll.doctype.payroll_accrual.payroll_accrual_list.has_permission"}

# ZAR-085: context builders of the print forms of Payroll Statement («Платіжна відомість», «Список для банку»)
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.payroll.print_format.statement_prints.payroll_statement_context",
        "beeone_app.payroll.print_format.statement_prints.payroll_bank_list_context",
    ],
}

# GRO-135: context of the print form «Видатковий касовий ордер (КО-2)»
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.money.print.cash_payment_order_context",
    ],
}

# ZAR-043: print context of the Timesheet П-12 form
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.payroll.print_format.timesheet_print.timesheet_print.timesheet_print_context",
    ],
}

# KOM-144: Additional Attribute Kind picker («title (scope)», scope of the opener, no disabled)
standard_queries = {**globals().get("standard_queries", {}), "Additional Attribute Kind": "beeone_app.company.doctype.additional_attribute_kind.additional_attribute_kind.search_link"}

# GRO-116: context of the print form «Прибутковий касовий ордер (КО-1)»
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.money.print_format.cash_receipt_order.cash_receipt_order.cash_receipt_order_context",
    ],
}

# GRO-117: context of the print form «Квитанція до ПКО»
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.money.print_format.cash_receipt_slip.cash_receipt_slip.cash_receipt_slip_context",
    ],
}

# the number format «# ###,##» of beeone_formats on a new site (T-2784); an existing site gets it from patches/t2784_number_format
after_install = [*after_install, "beeone_app.core.localization.apply_number_format", "beeone_app.core.localization.apply_date_format"]

# predefined Report Kinds on a new site (ZVT-031); an existing site gets them from patches/t2284_report_kinds
after_install = [*after_install, "beeone_app.tax_reporting.data.report_kinds.ensure_predefined"]

# VZR-031: register «Зворотна тара» — nobody changes it by hand, rows are limited by organizations
has_permission = {**globals().get("has_permission", {}), "Returnable Packaging": "beeone_app.settlements.doctype.returnable_packaging.returnable_packaging.has_permission"}
permission_query_conditions = {**globals().get("permission_query_conditions", {}), "Returnable Packaging": "beeone_app.settlements.doctype.returnable_packaging.returnable_packaging.permission_query_conditions"}

# MAI-036: register «Спецодяг в експлуатації» — nobody changes it by hand, rows are limited by organizations
has_permission = {**globals().get("has_permission", {}), "Special Wear In Use": "beeone_app.assets.doctype.special_wear_in_use.special_wear_in_use.has_permission"}
permission_query_conditions = {**globals().get("permission_query_conditions", {}), "Special Wear In Use": "beeone_app.assets.doctype.special_wear_in_use.special_wear_in_use.permission_query_conditions"}

# ZVT-035: matrix rows Ю1–Ю4 of the statistical kinds on a new site (an existing site: patches/t2284_report_kinds)
after_install = [*after_install, "beeone_app.tax_reporting.data.reporting_matrix.ensure_statistics_rows"]

# CRM-01-1: predefined lead stages on a new site (an existing site: patches/t2511_lead_stages)
after_install = [*after_install, "beeone_app.crm.setup.lead_stages.ensure_predefined_stages"]

# PRD-15-3: QR of the invoice print forms (a Jinja template cannot pass a document to frappe.call)
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.sales.print_format.sales_invoice_for_payment_form.qr_invoice.invoice_payment_qr",
        "beeone_app.sales.print_format.invoice_for_payment.qr_nbu.order_payment_qr",
        "beeone_app.sales.print_format.qr_jinja.qr",
    ],
}

# PRD-15-1: the main print form of a document type opens first in the print menu
print_main_formats = [*globals().get("print_main_formats", []), "beeone_app.sales.platform.print_main_formats"]
# T-3066: main forms of purchase and warehouse documents (1C UTP)
print_main_formats = [*print_main_formats, "beeone_app.onec_forms.stock_prints.print_main_formats"]
# T-3067: main forms of money documents (1C UTP)
print_main_formats = [*print_main_formats, "beeone_app.onec_forms.money.print_main_formats"]
# T-3068: main forms of payroll and asset documents (1C UTP)
print_main_formats = [*print_main_formats, "beeone_app.payroll.platform.print_main_formats",
    "beeone_app.assets.platform.print_main_formats"]
# NOM-05: quick search of an item also by its barcode
standard_queries = {**globals().get("standard_queries", {}), "Item": "beeone_app.products.item_search.search_link"}
# ADM-01: supplied access profiles on a new site (an existing site: patch administration.setup_profiles.execute)
after_install = [*after_install, "beeone_app.administration.setup_profiles.ensure_supplied_profiles"]

# NF-03: contrast fixes of the dark theme
app_include_css = [*(globals().get("app_include_css") or []), "/assets/beeone_app/css/beeone_theme.css"]

# Explicit empty access-group unions (docs/адміністрування/групи-доступу.md:43).
beeone_empty_user_permissions = ["beeone_app.administration.doctype.access_group.access_group.empty_user_permissions"]

# ADM/NF assets extend the shared hook without replacing its existing entries.
app_include_js = [*app_include_js, "/assets/beeone_app/js/beeone_change_history.js", "/assets/beeone_app/js/beeone_report_defaults.js"]
app_include_js = [*app_include_js, "/assets/beeone_app/js/beeone_e_filing.js"]

# T-2513: fill missing tax applicability rows without overwriting existing matrix choices.
after_install = [*after_install, "beeone_app.tax_reporting.data.reporting_matrix.ensure_tax_rows"]
after_migrate = [*([after_migrate] if isinstance(after_migrate, str) else after_migrate),
                 # 2026-11-24: the report kinds of the user's 1С (tax_reporting/forms) on an existing site too
                 "beeone_app.tax_reporting.data.report_kinds.ensure_predefined",
                 "beeone_app.tax_reporting.data.reporting_matrix.ensure_tax_rows",
                 "beeone_app.ai.views.ensure_views"]
# T-2908: the AI views block ALTER of the columns they use on PostgreSQL; dropped before the sync, created in after_migrate
_prev_before_migrate = globals().get("before_migrate") or []
before_migrate = [*([_prev_before_migrate] if isinstance(_prev_before_migrate, str) else _prev_before_migrate),
                  "beeone_app.ai.views.drop_views"]

# ROZ-302: cashier mode — the server lets a user of «Робоче місце касира» reach only the cashier workplace
before_request = [*globals().get("before_request", []), "beeone_app.retail.kiosk.guard"]
app_include_js = [*app_include_js, "/assets/beeone_app/js/beeone_kiosk.js", "/assets/beeone_app/js/beeone_picker.js"]

# «Робоче місце працівника складу»: друковані форми 1 в 1 з макетів 1С (Складська видаткова, ТТН 2026)
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.inventory.storekeeper_prints.storekeeper_print",
        # друковані форми основних документів як у 1С (макети конфігурації 1С, beeone_app/onec_forms)
        "beeone_app.onec_forms.onec_form",
    ],
}

# 2026-11-24: a regulated report prints on its approved blank (the forms of 1С, tax_reporting/blanks)
jinja = {
    **globals().get("jinja", {}),
    "methods": [*globals().get("jinja", {}).get("methods", []), "beeone_app.tax_reporting.blanks.values.print_html"],
}

# 2026-11-25: the AI assistant of BeeOne (frappe.beeone.ai): help pages from docs/, checks and data tools
beeone_ai_help = ["beeone_app.ai.help.pages"]
beeone_ai_cards = ["beeone_app.ai.cards.cards"]
beeone_ai_examples = ["beeone_app.ai.cards.examples"]  # T-3118
beeone_ai_tools = ["beeone_app.ai.tools.tools", "beeone_app.ai.fop.tools"]
beeone_ai_context = ["beeone_app.ai.context.context", "beeone_app.ai.fop.context"]
beeone_ai_views = ["beeone_app.ai.views.views"]
beeone_ai_sql_guard = ["beeone_app.ai.views.sql_guard"]
beeone_ai_personal_fields = {
    # many counterparties are people (ФОП, private customers): their names never reach the model
    "*": ["counterparty_name"],
    "Counterparty": ["title", "full_name", "counterparty_name"],
    "Employee": ["title", "iban", "user"],
    "Individual": ["title", "full_name", "last_name", "first_name", "middle_name", "tax_id", "birth_date"],
}

# каталоги «Номенклатура» / «Контрагенти» і огляд у їхніх формах
app_include_css = [*app_include_css, "/assets/beeone_app/css/beeone_catalog.css", "/assets/beeone_app/css/beeone_overview.css"]
app_include_js = [*app_include_js, "/assets/beeone_app/js/beeone_overview.js", "/assets/beeone_app/js/beeone_both_books.js"]

# the numbers of the tax invoices and their adjustments have no gaps: their counter stays in the transaction of the
# document (beeone numbering); every other document type takes its number in a short transaction of its own
beeone_numbering_in_transaction = ["Tax Invoice", "Tax Invoice Adjustment"]

# T-2559: print forms of Vacation and Sick Leave (the order П-3, the calculation of the average pay)
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.payroll.print_format.absence_forms.vacation_order_context",
        "beeone_app.payroll.print_format.absence_forms.average_earnings_context",
        # T-2560: the print of «Графік відпусток»
        "beeone_app.payroll.print_format.absence_forms.vacation_schedule_context",
        # T-2561: the order of the business trip
        "beeone_app.payroll.print_format.absence_forms.business_trip_order_context",
    ],
}

# «Вивантажити в M.E.Doc» of the forms and the lists of the tax invoices, adjustments and regulated reports (T-2580)
app_include_js = [*app_include_js, "/assets/beeone_app/js/beeone_medoc.js"]
# «Медове стикування»: the page, the transfer window (docs/звітність/медове-стикування.md)
app_include_css = [*app_include_css, "/assets/beeone_app/css/beeone_medoc.css"]

# T-2576: the print «Заява-розрахунок (ПФУ)» of a sick leave
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.payroll.print_format.absence_forms.pfu_claim_context",
    ],
}

# T-2588: additive deposit account and movement metadata on existing and new sites.
after_migrate = [*([after_migrate] if isinstance(after_migrate, str) else after_migrate),
                 'beeone_app.payroll.setup.deposits.execute']

# T-2590: exchange journals expose salaries only with source document access.
has_permission = {**has_permission,
    'Salary Project': 'beeone_app.payroll.doctype.salary_project.salary_project.has_permission',
    'Payroll Bank Export': 'beeone_app.payroll.doctype.payroll_bank_export.payroll_bank_export.has_permission',
}

# T-2593: the prints of «Довідки працівникам» (income certificate, certificate of employment)
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.payroll.certificates.employee_income_certificate_context",
        "beeone_app.payroll.certificates.employee_employment_certificate_context",
    ],
}

# T-2595: the prints of «Штатний розпис» and of the personal card П-2 of the employee
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.payroll.print_format.personnel_forms.staffing_table_context",
        "beeone_app.payroll.print_format.personnel_forms.employee_personal_card_context",
    ],
}

# the service value type «Значення зі списку» of additional attribute kinds (beeone_app.company.attributes.LIST_TYPE, KOM-142/143)
characteristic_service_value_types = {"Additional Attribute Kind": ["List"]}

# the states of «Медове стикування» (MEDoc Document State) link the documents: deleting a document (an imported draft
# from M.E.Doc too) is not blocked by them (docs/звітність/медове-стикування.md)
ignore_links_on_delete = [*(globals().get("ignore_links_on_delete") or []), "MEDoc Document State"]

# T-2731: перший запуск порожньої бази — кроки майстра і демодані для екрана ядра (docs/адміністрування/перший-запуск.md)
beeone_setup_steps = ["beeone_app.company.first_run.setup_steps"]
beeone_demo = ["beeone_app.company.first_run.demo_provider"]
# T-2780: демо-сайт (frappe.beeone.demo_mode) — користувач «Демо», заборони, обсяг демоданих
beeone_demo_site = ["beeone_app.company.demo_site.demo_site"]
# BeeOne Cloud: the organizations counted by the plan (frappe.beeone.plan_limits)
beeone_organizations_count = ["beeone_app.company.doctype.organization.organization.count_plan_organizations"]

# T-2748: options of the print forms (organization, VAT, bank details, weight line) that an app may change for a document
# (hook `print_options`, beeone_app/core/print_options.py) and the order weight line
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.core.print_options.print_options",
        "beeone_app.core.print_options.order_weight",
    ],
}

# T-2748: the printed rows of the order forms with the printed markup of the goods (print option `markup`)
jinja = {
    **globals().get("jinja", {}),
    "methods": [
        *globals().get("jinja", {}).get("methods", []),
        "beeone_app.core.print_options.print_lines",
    ],
}

# T-2762: the widgets of the manager desktop (sales and gross profit, budget plan/actual, payment plan, receivables and
# payables) — own widget types of the shell for every client (docs/platform/SHELL.md §6.3.2)
beeone_widgets = [*(globals().get("beeone_widgets") or []), "beeone_app.desk_widgets.beeone_widgets"]
app_include_js = [*app_include_js, "/assets/beeone_app/js/beeone_desk_widgets.js"]
app_include_css = [*app_include_css, "/assets/beeone_app/css/beeone_desk_widgets.css"]

# T-2779: daily reminders of the payment stages to the responsible of the counterparty
# (docs/взаєморозрахунки/графік-платежів-і-кредитні-лінії.md, А8)
if "beeone_app.settlements.reminders.send_payment_reminders" not in scheduler_events.setdefault("daily", []):
    scheduler_events["daily"].append("beeone_app.settlements.reminders.send_payment_reminders")

# T-2789: the daily check of the cash gaps of the payment forecast creates notifications to the responsible users
if "beeone_app.money.cash_forecast.alerts.check_cash_gaps" not in scheduler_events.setdefault("daily", []):
    scheduler_events["daily"].append("beeone_app.money.cash_forecast.alerts.check_cash_gaps")

# T-2892: the daily snapshot of the debt and the overpayment from the cabinet of ДПС (every plan, КЕП on the server)
# (docs/звітність/стан-розрахунків-кабінет-дпс.md)
if "beeone_app.tax_reporting.cabinet_balance.daily" not in scheduler_events.setdefault("daily", []):
    scheduler_events["daily"].append("beeone_app.tax_reporting.cabinet_balance.daily")

# T-2791: the mobile interface of the manager (/m): the screens, the push events and the handlers of the events
# (docs/компанія/мобільний-застосунок-керівника.md)
beeone_mobile_screens = ["beeone_app.mobile.screens.screens"]
beeone_mobile_events = ["beeone_app.mobile.events.events"]
for _doctype in ("Bank Receipt", "Cash Receipt"):
    _handlers = doc_events.setdefault(_doctype, {}).setdefault("on_submit", [])
    if isinstance(_handlers, str):
        _handlers = doc_events[_doctype]["on_submit"] = [_handlers]
    _handlers.append("beeone_app.mobile.events.on_payment_received")
_handlers = doc_events.setdefault("Payment Request", {}).setdefault("on_update", [])
if isinstance(_handlers, str):
    _handlers = doc_events["Payment Request"]["on_update"] = [_handlers]
_handlers.append("beeone_app.mobile.events.on_approval_needed")

# T-2788: the delivery section — the predefined service «Нова Пошта», the role «Менеджер доставки», the defaults of the new fields
# of the orders and the shipments (idempotent, the data stays); the demo data are made by the demo generator
after_migrate = [*([after_migrate] if isinstance(after_migrate, str) else after_migrate), "beeone_app.delivery.install.execute"]

# T-2828: the initial norms of the fixed asset groups by ПКУ ст. 138.3.3 (register «Asset Group Norm», idempotent)
after_install = [*after_install, "beeone_app.assets.norms.ensure_defaults"]
after_migrate = [*([after_migrate] if isinstance(after_migrate, str) else after_migrate), "beeone_app.assets.norms.ensure_defaults"]

# T-2904: desktop «Мій ФОП» on the whole width, the pages of the FOP mode on the whole screen
app_include_css = [*app_include_css, "/assets/beeone_app/css/beeone_fop_desk.css"]
app_include_js = [*app_include_js, "/assets/beeone_app/js/beeone_fop_desk.js"]

# T-2936: «Обробка табличної частини» — the button over every table of goods or services (docs/платформа-обробка-табличної-частини.md)
app_include_js = [*app_include_js, "/assets/beeone_app/js/beeone_table_processing.js"]

# T-3092: the extra operation kinds of the receipts of money (Cash Receipt, Bank Receipt) registered by a client app through the
# hook `money_operation_kinds` (money/operation_kinds.py); BeeOne has none of its own, the options are synced after every migrate
money_operation_kinds = []
after_migrate = [*([after_migrate] if isinstance(after_migrate, str) else after_migrate), "beeone_app.money.operation_kinds.sync_meta"]
