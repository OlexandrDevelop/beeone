# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Other Expenses: behaviour of the header Номер, Дата, Організація, Підрозділ, Коментар (FIN-400);
the header Контрагент, Договір, Валюта, Курс, Кратність, Ціна включає ПДВ (FIN-401);
the «Витрати» columns №, Стаття витрат, Опис, Напрям діяльності, Підрозділ, Замовлення на виробництво (FIN-403);
the «Витрати» columns Сума, Ставка ПДВ, ПДВ, Всього and the document totals (FIN-404);
the choices of the header fields (FIN-402).

Source: docs/фінанси/інші-витрати.md (Підсумки документа; Алгоритми › А1; Поведінка полів › ТЧ Витрати, Шапка).
All amounts are rounded half-up to 0.01.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create, totals

DOCTYPE = "Other Expenses"
CENT = Decimal("0.01")
TABLE = "expenses"

CONFIRM_DATE = "Перерахувати курс на нову дату?"
CONFIRM_CONTRACT = "Очистити договір?"
CONFIRM_CURRENCY = "Змінити валюту і курс документа?"
CONTRACT_KIND = "with_supplier"


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def _set(row, key, value):
    if isinstance(row, dict):
        row[key] = value
    else:
        setattr(row, key, value)


def _d(value):
    return Decimal(str(value or 0))


def _round(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _rate_percent(row) -> Decimal:
    """The percent of the row rate; an empty rate (non-payer), «Без ПДВ» and 0 % give 0."""
    rate = _get(row, "vat_rate")
    if not rate:
        return Decimal(0)
    kind, percent = frappe.db.get_value("VAT Rate", rate, ["vat_kind", "rate"]) or (None, 0)
    if kind and kind != "taxable":
        return Decimal(0)
    return max(_d(percent), Decimal(0))


def calc_amounts(amount, rate, includes_vat):
    """А1: (vat_amount, total) of a line."""
    amount = _round(_d(amount))
    if rate <= 0:
        return Decimal("0.00"), amount
    if includes_vat:
        return _round(amount * rate / (100 + rate)), amount
    vat = _round(amount * rate / 100)
    return vat, amount + vat


def row_net_amount(row, doc) -> float:
    """The amount without VAT (for the movements): `amount` for «без ПДВ», `amount − vat_amount` for «з ПДВ»."""
    amount = _d(_get(row, "amount"))
    if doc.get("amount_includes_vat"):
        amount -= _d(_get(row, "vat_amount"))
    return float(_round(amount))


def recalc_row(doc, row):
    if row is None:
        return
    vat, total = calc_amounts(_get(row, "amount"), _rate_percent(row), doc.get("amount_includes_vat"))
    _set(row, "vat_amount", float(vat))
    _set(row, "total", float(total))


def recalc_totals(doc):
    rows = doc.get("expenses") or []
    doc.document_amount = float(sum((_d(_get(r, "total")) for r in rows), Decimal(0)))
    doc.vat_total = float(sum((_d(_get(r, "vat_amount")) for r in rows), Decimal(0)))


@on_change(DOCTYPE, "expenses.amount")
def on_amount_change(doc, row=None):
    recalc_row(doc, row)
    recalc_totals(doc)


@on_change(DOCTYPE, "expenses.vat_rate")
def on_vat_rate_change(doc, row=None):
    recalc_row(doc, row)
    recalc_totals(doc)


@on_change(DOCTYPE, "expenses.vat_amount")
def on_vat_amount_change(doc, row=None):
    """Read-only: a typed value is put back."""
    recalc_row(doc, row)
    recalc_totals(doc)


@on_change(DOCTYPE, "expenses.total")
def on_total_change(doc, row=None):
    """Read-only: a typed value is put back; the document amount follows."""
    recalc_row(doc, row)
    recalc_totals(doc)


@on_change(DOCTYPE, "amount_includes_vat")
def on_includes_vat_change(doc, row=None):
    for line in doc.get("expenses") or []:
        recalc_row(doc, line)
    recalc_totals(doc)


@totals(DOCTYPE)
def calc_totals(doc):
    """On every change of the rows and before saving (API and import too): new rows are filled and numbered,
    rows by А1, then the sums."""
    fill_new_rows(doc)
    for line in doc.get("expenses") or []:
        recalc_row(doc, line)
    recalc_totals(doc)


# ---------------------------------------------------------------- FIN-403: rows of «Витрати»


def _default_item():
    return frappe.db.get_value("Income Expense Item", {"predefined_id": "other_expenses"}, "name")


def _is_indirect(item) -> bool:
    """«Непрямі» статті — with a distribution method other than «Не розподіляти» (the decision of FIN-403)."""
    if not item:
        return False
    method = frappe.db.get_value("Income Expense Item", item, "distribution_method")
    return bool(method) and method != "none"


def _main_line():
    return _setting("default_business_line")


def _overhead_line():
    from beeone_app.finance.data.business_lines import get_predefined

    return get_predefined("overhead")


def _line_for(item):
    """`overhead` for an indirect article, otherwise the main business line."""
    return (_overhead_line() if _is_indirect(item) else None) or _main_line()


def _item_title(item):
    return frappe.db.get_value("Income Expense Item", item, "title") if item else None


def _default_vat_rate(doc):
    return _setting("default_vat_rate") if _vat_payer(doc) else None


def fill_new_rows(doc):
    """A new row (without an article) gets the predefined article «Інші витрати», its title as the description,
    the business line by the article, the department of the header and the default VAT rate (for a payer);
    `production_order` stays empty and `amount` is 0. `idx` is renumbered 1…N."""
    rows = doc.get(TABLE) or []
    for no, row in enumerate(rows, 1):
        _set(row, "idx", no)
        if _get(row, "income_expense_item"):
            continue
        item = _default_item()
        if not item:
            continue
        _set(row, "income_expense_item", item)
        if not _get(row, "description"):
            _set(row, "description", _item_title(item))
        if not _get(row, "business_line"):
            _set(row, "business_line", _line_for(item))
        if not _get(row, "department"):
            _set(row, "department", doc.get("department"))
        if _get(row, "amount") is None:
            _set(row, "amount", 0)
        if not _get(row, "vat_rate"):
            _set(row, "vat_rate", _default_vat_rate(doc))


@on_change(DOCTYPE, "expenses.income_expense_item")
def on_item_change(doc, row=None):
    """The title of the article goes to an empty description; the business line is recalculated only when it is
    empty, `overhead` or the main one (a line chosen by the user stays)."""
    if row is None:
        return
    item = _get(row, "income_expense_item")
    if not item:
        return
    if not _get(row, "description"):
        _set(row, "description", _item_title(item))
    current = _get(row, "business_line")
    if not current or current in (_overhead_line(), _main_line()):
        _set(row, "business_line", _line_for(item))


@on_change(DOCTYPE, "expenses.production_order")
def on_production_order_change(doc, row=None):
    """No effect on the columns; the work-in-progress movement is FIN-409."""


@on_change(DOCTYPE, "expenses.idx")
def on_idx_change(doc, row=None):
    """Read-only: the numbering is put back to 1…N."""
    for no, line in enumerate(doc.get(TABLE) or [], 1):
        _set(line, "idx", no)


def row_visible_fields(doc):
    """The hidden columns of a row: `department` with one department, `production_order` without `use_production`."""
    from beeone_app.company.settings import is_enabled

    hidden = set()
    if frappe.db.count("Business Unit", {"unit_type": "department", "deletion_mark": 0}) <= 1:
        hidden.add("department")
    if not is_enabled("use_production"):
        hidden.add("production_order")
    return hidden


# ---------------------------------------------------------------- FIN-400: header


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _setting(name):
    from beeone_app.company.settings import DOCTYPE as SETTINGS, get_setting

    if not frappe.get_meta(SETTINGS).has_field(name):
        return None
    return get_setting(name)


def _main_organization():
    return _user_default("organization") or _setting("default_organization")


def _main_department():
    return _user_default("department") or _setting("default_department")


def _accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def _date(doc):
    return str(doc.get("posting_date") or frappe.utils.today())[:10]


@on_create(DOCTYPE)
def on_create_other_expenses(doc):
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.organization = _main_organization()
    doc.department = _main_department()
    doc.amount_includes_vat = 1
    doc.counterparty = None
    doc.contract = None
    doc.currency = _accounting_currency()
    doc.exchange_rate, doc.exchange_multiplicity = 1, 1
    doc.document_amount = 0
    doc.vat_total = 0
    doc.supplier_doc_number = None
    doc.supplier_doc_date = None
    doc.comment = None


@on_copy(DOCTYPE)
def on_copy_other_expenses(doc, source):
    """Date and time are current, the number is new (the platform numbering), the supplier document is cleared;
    the comment and `production_order` of the rows stay as in the original."""
    doc.posting_date = frappe.utils.today()
    doc.posting_time = frappe.utils.nowtime()
    doc.supplier_doc_number = None
    doc.supplier_doc_date = None


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """The rate of the document currency on the new date (the Currency Rate register), after a confirmation."""
    from beeone_app.company.currency_rates import get_rate
    from beeone_app.company.settings import get_setting

    currency = doc.get("currency")
    if not currency or currency == get_setting("accounting_currency"):
        doc.exchange_rate, doc.exchange_multiplicity = 1, 1
        return
    confirm(CONFIRM_DATE, key="recalculate_rate")
    found = get_rate(currency, _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found["rate"], found["multiplicity"]


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The contract belongs to the organization, so it is cleared; a refusal keeps the organization."""
    if doc.get("contract"):
        confirm(CONFIRM_CONTRACT, key="clear_contract")
        doc.contract = None


@on_change(DOCTYPE, "department")
def on_change_department(doc, row=None):
    """The department of the header goes to the rows without one; filled rows stay."""
    if row is not None:
        return  # the same column name of the table «Витрати»
    for line in doc.get(TABLE) or []:
        if not _get(line, "department"):
            _set(line, "department", doc.get("department"))


# ---------------------------------------------------------------- FIN-401: counterparty, contract, currency


def _supplier_contract(counterparty, organization):
    """The only contract «З постачальником» of the counterparty for the organization; of several — `is_default`,
    without it the latest by date; None when there is none."""
    if not counterparty:
        return None
    filters = {"counterparty": counterparty, "contract_kind": CONTRACT_KIND, "deletion_mark": 0}
    if organization:
        filters["organization"] = organization
    contracts = frappe.get_all("Counterparty Contract", filters=filters, fields=["name", "contract_date"])
    if not contracts:
        return None
    if len(contracts) == 1:
        return contracts[0].name
    if frappe.get_meta("Counterparty Contract").has_field("is_default"):
        default = [c.name for c in contracts if frappe.db.get_value("Counterparty Contract", c.name, "is_default")]
        if default:
            return default[0]
    return max(contracts, key=lambda c: (str(c.contract_date or ""), c.name)).name


def _read_rate(doc):
    """The rate and multiplicity of the document currency on the date of the document (1 / 1 for the accounting one)."""
    from beeone_app.company.currency_rates import get_rate

    currency = doc.get("currency")
    if not currency or currency == _accounting_currency():
        doc.exchange_rate, doc.exchange_multiplicity = 1, 1
        return
    found = get_rate(currency, _date(doc))
    if found:
        doc.exchange_rate, doc.exchange_multiplicity = found["rate"], found["multiplicity"]


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    """The single/main contract of the supplier; a contract of another counterparty is cleared."""
    found = _supplier_contract(doc.get("counterparty"), doc.get("organization"))
    if found:
        doc.contract = found
        return
    contract = doc.get("contract")
    if contract and frappe.db.get_value("Counterparty Contract", contract, "counterparty") != doc.get("counterparty"):
        doc.contract = None


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    """The settlement currency of the contract and the rate on the date; another currency needs a confirmation."""
    contract = doc.get("contract")
    currency = contract and frappe.db.get_value("Counterparty Contract", contract, "settlement_currency")
    if not currency:
        return
    if doc.get("currency") and doc.get("currency") != currency:
        confirm(CONFIRM_CURRENCY, key="change_currency")
    doc.currency = currency
    _read_rate(doc)
    recalc_totals(doc)


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    _read_rate(doc)
    recalc_totals(doc)


@on_change(DOCTYPE, "exchange_rate")
def on_change_exchange_rate(doc, row=None):
    """The row amounts are in the document currency and stay; the accounting-currency sums come from the totals."""
    recalc_totals(doc)


@on_change(DOCTYPE, "exchange_multiplicity")
def on_change_exchange_multiplicity(doc, row=None):
    recalc_totals(doc)


def _vat_payer(doc):
    organization = doc.get("organization")
    if not organization:
        return False
    return bool(
        frappe.db.get_value(
            "Accounting Policy",
            {"organization": organization, "valid_from": ["<=", _date(doc)]},
            "vat_payer",
            order_by="valid_from desc",
        )
    )


def read_only_fields(doc):
    """`name` always; the date and time when the date is in a closed period."""
    fields = ["name"]
    if doc.get("posting_date"):
        from frappe.beeone.registers import posting

        if posting.period_locked(doc):
            fields += ["posting_date", "posting_time"]
    return fields


def visible_fields(doc):
    """`organization` with several organizations, `department` with more than one department, `contract` with
    `use_contracts`, `currency` with `use_multi_currency`, the rate with a foreign currency, `amount_includes_vat`
    for a VAT payer; the rest always."""
    from beeone_app.company.settings import is_enabled

    hidden = set()
    if not is_enabled("use_multiple_organizations"):
        hidden.add("organization")
    if frappe.db.count("Business Unit", {"unit_type": "department", "deletion_mark": 0}) <= 1:
        hidden.add("department")
    if not is_enabled("use_contracts"):
        hidden.add("contract")
    if not is_enabled("use_multi_currency"):
        hidden.add("currency")
    if not doc.get("currency") or doc.get("currency") == _accounting_currency():
        hidden.update(("exchange_rate", "exchange_multiplicity"))
    if not _vat_payer(doc):
        hidden.add("amount_includes_vat")
    meta = frappe.get_meta(DOCTYPE)
    return {df.fieldname for df in meta.fields} - hidden


# ---------------------------------------------------------------- FIN-402: choices of the header

MESSAGE_ORGANIZATION = "Немає доступу до організації"
MESSAGE_COUNTERPARTY = "Контрагент не є постачальником"
MESSAGE_CONTRACT = "Договір не належить контрагенту / організації"
MESSAGE_CURRENCY = "Облік у валютах не ввімкнено"
MESSAGE_DEPARTMENT = "Вибрана структурна одиниця не є підрозділом"


@choice(DOCTYPE, "organization", message=MESSAGE_ORGANIZATION)
def organization_choice(doc, row=None):
    """The organizations of the access kind «Організації» (User Permission) of the session user."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import allowed_values

    allowed = allowed_values("Organization")
    return {} if allowed is None else {"name": ["in", allowed or [""]]}


@choice(DOCTYPE, "counterparty", message=MESSAGE_COUNTERPARTY)
def counterparty_choice(doc, row=None):
    """Suppliers (elements, not marked for deletion — added by the platform) of the allowed access groups."""
    from beeone_app.counterparties.access import allowed_access_groups

    filters = {"is_group": 0, "is_supplier": 1}
    groups = allowed_access_groups()
    if groups is not None:
        filters["access_group"] = ["in", list(groups) + [""]]
    return filters


@choice(DOCTYPE, "contract", message=MESSAGE_CONTRACT)
def contract_choice(doc, row=None):
    """The contracts «З постачальником» of the counterparty and the organization of the document."""
    filters = {
        "counterparty": doc.get("counterparty") or "",
        "organization": doc.get("organization") or "",
        "contract_kind": CONTRACT_KIND,
    }
    return filters


@choice(DOCTYPE, "currency", message=MESSAGE_CURRENCY)
def currency_choice(doc, row=None):
    """Any active currency with `use_multi_currency`, otherwise the accounting currency only."""
    from beeone_app.company.settings import is_enabled

    if is_enabled("use_multi_currency"):
        return {"enabled": 1}
    return {"name": _accounting_currency() or ""}


@choice(DOCTYPE, "department", message=MESSAGE_DEPARTMENT)
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0}


# ---------------------------------------------------------------- FIN-405: choices of the rows


@choice(DOCTYPE, "expenses.income_expense_item", message="Стаття „{значення}“ не є статтею витрат")
def item_choice(doc, row=None):
    """The picker of expense articles: elements (not groups, not marked) of the kind «Витрати»."""
    return {"item_kind": "expense", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "expenses.business_line", message="Напрям „{значення}“ позначено на видалення")
def business_line_choice(doc, row=None):
    """Not marked lines; for an article with a distribution only the overhead lines."""
    filters = {"deletion_mark": 0}
    if row is not None and _is_indirect(_get(row, "income_expense_item")):
        filters["is_overhead"] = 1
    return filters


@choice(DOCTYPE, "expenses.department", message=MESSAGE_DEPARTMENT)
def row_department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0}


@choice(DOCTYPE, "expenses.production_order", message="Замовлення на виробництво не належить організації")
def production_order_choice(doc, row=None):
    """Orders of the organization of the document in the states «Планується» and «У виробництві»."""
    return {"organization": doc.get("organization") or "", "state": ["in", ["planned", "in_progress"]]}


@choice(DOCTYPE, "expenses.vat_rate", message="Ставку ПДВ вимкнено")
def vat_rate_choice(doc, row=None):
    return {"disabled": 0}
