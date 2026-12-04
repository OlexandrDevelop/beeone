# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Other Expenses document, «Інші витрати» (FIN-007): structure, numbering, rights.

Defaults, checks, sums and movements are added by FIN-400…FIN-414.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import cint

from beeone_app.core.document import HiveFirmDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ІВ"
DOCTYPE = "Other Expenses"
SUPPLIER_SETTLEMENTS = "Supplier Settlements"
INCOME_EXPENSE = "Income Expense"
BY_DOCUMENTS = "by_documents"
CENT = Decimal("0.01")
HEADER_MANDATORY = (
    ("organization", "Організація"),
    ("counterparty", "Контрагент"),
    ("contract", "Договір"),
    ("currency", "Валюта документа"),
)
MANAGEMENT_ENTRY = "Management Entry"
WORK_IN_PROGRESS = "Work In Progress"
REGISTERS = (SUPPLIER_SETTLEMENTS, INCOME_EXPENSE, MANAGEMENT_ENTRY, WORK_IN_PROGRESS)
EXPENSE_ACCOUNT = "70"
SUPPLIER_ACCOUNT = "31.1"


def _d(value):
    return Decimal(str(value or 0))


def _round(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def ensure_movement_registers():
    """FIN-407/408/409/410: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


def _factor(currency, date) -> Decimal:
    """`rate / multiplicity` of the currency on the date (the accounting currency is 1)."""
    from beeone_app.money.doctype.cash_receipt.cash_receipt_form import get_rate

    found = get_rate(currency, date)
    if not found:
        frappe.throw(f"Не задано курс валюти {currency} на {str(date)[:10]}")
    return _d(found[0]) / _d(found[1] or 1)


class OtherExpenses(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    @property
    def document_state(self) -> str:
        """FIN-412: «Позначений на видалення» / «Проведений» / «Не проведений» (docs: Статуси)."""
        if cint(self.get("deletion_mark")):
            return _("Позначений на видалення")
        return _("Проведений") if cint(self.get("docstatus")) == 1 else _("Не проведений")

    def check_deletion_mark(self):
        """Marking for deletion is a transition of an unposted document only (and back)."""
        if cint(self.get("deletion_mark")) and cint(self.get("docstatus")) == 1:
            frappe.throw(_("Проведений документ не можна позначити на видалення"))

    def validate(self):
        self.check_deletion_mark()
        self.check_mandatory_header()
        self.check_counterparty()
        self.check_contract()
        self.check_supplier_doc_date()
        self.check_currency()
        self.check_rate_values()
        self.check_department()
        self.check_number()

        from .other_expenses_form import recalc_row, recalc_totals

        for row in self.get("expenses") or []:
            recalc_row(self, row)
        recalc_totals(self)

        if self.docstatus == 1:
            self.check_expenses_on_submit()

        self.check_amount()
        self.check_period()
        self.check_expense_rows()

    def before_submit(self):
        if cint(self.get("deletion_mark")):
            frappe.throw(_("Документ позначено на видалення"))
        ensure_movement_registers()
        self.check_expenses_on_submit()
        self.check_amount()
        self.check_period()

    def before_cancel(self):
        self.check_period()
        self.check_no_payment()

    def before_update_after_submit(self):
        """Editing a posted document in place (П17): the base class reposts it in the same transaction, the set of
        movements is replaced; a change of the counterparty or contract must not break the debt that is paid."""
        self.check_deletion_mark()
        ensure_movement_registers()
        self.check_period()
        old = self.get_doc_before_save()
        if old is None or any(old.get(field) != self.get(field) for field in ("counterparty", "contract")):
            self.check_no_payment(old)

    def check_no_payment(self, old=None):
        """FIN-411: under «by documents» a payment counted against this document blocks cancelling and re-pointing it
        (the text is not in the docs; it is taken from 1С:УНФ). `by_contract` has no such ban."""
        doc = old or self
        mode = (
            frappe.db.get_value("Counterparty Contract", doc.get("contract"), "settlement_mode")
            if doc.get("contract")
            else None
        )
        if mode != BY_DOCUMENTS:
            return
        if frappe.db.exists(
            SUPPLIER_SETTLEMENTS,
            {
                "settlement_document_type": DOCTYPE,
                "settlement_document": self.name,
                "settlement_type": "debt",
                "direction": "expense",
                "registrar": ["!=", self.name],
            },
        ):
            frappe.throw("За документом є оплата, скасувати проведення не можна")

    # ------------------------------------------------------------ FIN-405: rows of «Витрати»

    def check_expense_rows(self):
        """Mandatory columns, article, business line, department, production order, amount and VAT of every row."""
        from beeone_app.finance.choice import check_item_for_document

        payer = None
        seen = set()
        for no, row in enumerate(self.get("expenses") or [], 1):
            idx = row.get("idx") or no
            if idx in seen:
                frappe.throw(f"Номер рядка {idx} повторюється")
            seen.add(idx)
            item = row.get("income_expense_item")
            if not item:
                frappe.throw("Не заповнено поле „Стаття витрат“", frappe.MandatoryError)
            check_item_for_document(item, "expense")
            if not row.get("description"):
                frappe.throw(f"У рядку {no} не заповнено опис", frappe.MandatoryError)
            self.check_row_business_line(row, item)
            if row.get("department") and (
                frappe.db.get_value("Business Unit", row.department, "unit_type") != "department"
            ):
                frappe.throw("Вибрана структурна одиниця не є підрозділом")
            self.check_row_production_order(row)
            if _d(row.get("amount")) <= 0:
                frappe.throw(f"Сума витрат у рядку {no} має бути більшою за нуль")
            if payer is None:
                from .other_expenses_form import _vat_payer

                payer = _vat_payer(self)
            self.check_row_vat(row, no, payer)

    def check_row_business_line(self, row, item):
        from beeone_app.finance.choice import check_business_line

        line = row.get("business_line")
        if not line:
            frappe.throw("Не заповнено поле „Напрям діяльності“", frappe.MandatoryError)
        check_business_line(line)
        method = frappe.db.get_value("Income Expense Item", item, "distribution_method")
        if method and method != "none" and not frappe.db.get_value("Business Line", line, "is_overhead"):
            frappe.throw("Для статті з розподілом оберіть напрям «Загальновиробничі»")

    def check_row_production_order(self, row):
        order = row.get("production_order")
        if not order:
            return
        values = frappe.db.get_value("Production Order", order, ["organization", "state"], as_dict=True)
        if not values:
            return
        if values.organization != self.get("organization"):
            frappe.throw("Замовлення на виробництво не належить організації")
        if values.state in ("completed", "closed", "canceled"):
            frappe.throw(f"Замовлення „{order}“ закрите, витрати віднести не можна")

    def check_row_vat(self, row, no, payer):
        rate = row.get("vat_rate")
        if rate:
            if frappe.db.get_value("VAT Rate", rate, "disabled"):
                frappe.throw("Ставку ПДВ вимкнено")
        elif payer:
            frappe.throw("Не заповнено поле „Ставка ПДВ“", frappe.MandatoryError)
        vat = _d(row.get("vat_amount"))
        if vat < 0 or vat > _d(row.get("amount")):
            frappe.throw(f"ПДВ у рядку {no} поза допустимим діапазоном")

    # ------------------------------------------------------------ FIN-402: header checks

    def check_mandatory_header(self):
        for fieldname, label in HEADER_MANDATORY:
            if not self.get(fieldname):
                frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)

    def check_counterparty(self):
        if not self.get("counterparty"):
            return
        values = frappe.db.get_value("Counterparty", self.counterparty, ["is_group", "is_supplier"], as_dict=True)
        if not values:
            return
        if values.is_group:
            frappe.throw(f"Не можна вибрати групу „{self.counterparty}“")
        if not values.is_supplier:
            frappe.throw("Контрагент не є постачальником")

    def check_contract(self):
        if not self.get("contract"):
            return
        values = frappe.db.get_value(
            "Counterparty Contract", self.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        if not values:
            return
        if (
            values.counterparty != self.get("counterparty")
            or values.organization != self.get("organization")
            or values.contract_kind != "with_supplier"
        ):
            frappe.throw("Договір не належить контрагенту / організації")

    def check_supplier_doc_date(self):
        if self.get("supplier_doc_date") and self.get("posting_date"):
            if frappe.utils.getdate(self.supplier_doc_date) > frappe.utils.getdate(self.posting_date):
                frappe.throw("Дата документа постачальника не може бути пізніше дати документа")

    def check_currency(self):
        from beeone_app.company.settings import get_setting, is_enabled

        if self.get("currency") and not is_enabled("use_multi_currency"):
            if self.currency != get_setting("accounting_currency"):
                frappe.throw("Облік у валютах не ввімкнено")

    def check_rate_values(self):
        if float(self.get("exchange_rate") or 0) <= 0:
            frappe.throw("Курс має бути більшим за нуль")
        if int(self.get("exchange_multiplicity") or 0) < 1:
            frappe.throw("Кратність має бути не меншою за 1")

    def check_department(self):
        if self.get("department") and frappe.db.get_value("Business Unit", self.department, "unit_type") != "department":
            frappe.throw("Вибрана структурна одиниця не є підрозділом")

    def check_number(self):
        """The number is unique within the organization and the year."""
        if not (self.get("name") and self.is_new()):
            return
        year = str(self.get("posting_date") or frappe.utils.today())[:4]
        for other in frappe.get_all(
            self.doctype, filters={"name": self.name}, fields=["organization", "posting_date"]
        ):
            if other.organization == self.organization and str(other.posting_date)[:4] == year:
                frappe.throw(f"Документ з номером {self.name} вже існує")

    def check_amount(self):
        """Amount of document must be > 0 when expenses table is not empty."""
        if not self.get("expenses"):
            return
        amount = _d(self.get("document_amount"))
        if not amount:
            amount = sum((_d(row.get("total") or row.get("amount")) for row in self.get("expenses")), Decimal(0))
        if amount <= 0:
            frappe.throw("Сума документа має бути більшою за нуль")

    def check_expenses_on_submit(self):
        if not self.get("expenses"):
            frappe.throw("Не заповнено витрати")

    def check_period(self):
        """The date is not in a closed period: saving, posting, cancelling."""
        from frappe.beeone.registers import posting

        if posting.period_locked(self):
            frappe.throw("Дата документа в закритому періоді")

    def make_movements(self):
        return {
            SUPPLIER_SETTLEMENTS: self.supplier_settlements_rows(),
            INCOME_EXPENSE: self.income_expense_rows(),
            MANAGEMENT_ENTRY: self.management_entry_rows(),
            WORK_IN_PROGRESS: self.work_in_progress_rows(),
        }

    def management_entry_rows(self) -> list[dict]:
        """FIN-410, УП-ІВ-1: Дт 70 (стаття, напрям, підрозділ) — Кт 31.1 (контрагент, договір), one entry per record of
        «Доходи і витрати» (rows with equal dimensions are summed): the net amount in the accounting currency and in the
        settlement currency of the contract (А8); the content is the description of the row(s). The credit side is always
        the supplier, VAT is not shown here (it stays in the supplier settlements)."""
        from frappe.beeone.accounting_meta import normalize_accounting_entry

        from .other_expenses_form import row_net_amount

        accounting_factor = _d(self.get("exchange_rate") or 1) / _d(self.get("exchange_multiplicity") or 1)
        currency = frappe.db.get_value("Counterparty Contract", self.contract, "settlement_currency") if self.get("contract") else None
        if not currency or currency == self.get("currency"):
            contract_factor = None
        else:
            contract_factor = accounting_factor / _factor(currency, self.posting_date)
        groups: dict[tuple, dict] = {}
        for row in self.get("expenses") or []:
            net = _d(row_net_amount(row, self))
            key = (row.get("department") or None, row.get("business_line"), row.get("income_expense_item"))
            group = groups.setdefault(key, {"amount": Decimal(0), "currency_amount": Decimal(0), "content": []})
            group["amount"] += _round(net * accounting_factor)
            group["currency_amount"] += _round(net * contract_factor) if contract_factor else _round(net)
            if row.get("description") and row.description not in group["content"]:
                group["content"].append(row.description)
        chart = frappe.get_doc("Chart of Accounts", {"account_doctype": "Management Account"})
        return [
            self.management_entry(chart, normalize_accounting_entry, key, group, currency)
            for key, group in groups.items()
        ]

    def management_entry(self, chart, normalize, key, group, currency) -> dict:
        department, business_line, item = key
        debit = {"Income Expense Item": item, "Business Line": business_line}
        if department:
            debit["Business Unit"] = department
        credit = {"Counterparty": self.get("counterparty"), "Counterparty Contract": self.get("contract")}
        try:
            normalized = normalize(
                chart,
                EXPENSE_ACCOUNT,
                SUPPLIER_ACCOUNT,
                float(group["amount"]),
                currency_credit=currency or self.get("currency"),
                currency_amount_credit=float(group["currency_amount"]),
                subconto_debit=debit,
                subconto_credit=credit,
            )
        except frappe.ValidationError as error:
            frappe.clear_messages()
            is_group = any(
                frappe.db.get_value("Management Account", code, "is_group")
                for code in (EXPENSE_ACCOUNT, SUPPLIER_ACCOUNT)
            )
            reason = "Груповий рахунок не проводиться" if is_group else (str(error.args[0]) if error.args else str(error))
            frappe.throw(
                f"Не вдалося сформувати управлінську проводку {EXPENSE_ACCOUNT} — {SUPPLIER_ACCOUNT}: {reason}"
            )
        row = {
            "organization": self.organization,
            "debit_account": normalized["debit"]["account"],
            "credit_account": normalized["credit"]["account"],
            "amount": normalized["amount"],
            "currency": currency or self.get("currency"),
            "currency_amount_credit": float(group["currency_amount"]),
            "content": "; ".join(group["content"]),
        }
        for side in ("debit", "credit"):
            for number, entry in enumerate(normalized[side]["subconto"], 1):
                row[f"subconto_{side}_type_{number}"] = entry["doctype"] or None
                row[f"subconto_{side}_{number}"] = str(entry["value"]) if entry["value"] != "" else None
        return row

    def income_expense_rows(self) -> list[dict]:
        """FIN-408: one expense turnover per department/business line/item of the lines, the net amount (without VAT)
        in the accounting currency; lines with the same dimensions are summed. `order` stays empty (FIN-409 writes the WIP)."""
        from .other_expenses_form import row_net_amount

        factor = _d(self.get("exchange_rate") or 1) / _d(self.get("exchange_multiplicity") or 1)
        merged: dict[tuple, Decimal] = {}
        for row in self.get("expenses") or []:
            key = (row.get("department") or None, row.get("business_line"), row.get("income_expense_item"))
            merged[key] = merged.get(key, Decimal(0)) + _round(_d(row_net_amount(row, self)) * factor)
        return [
            {
                "organization": self.organization,
                "department": department,
                "business_line": business_line,
                "income_expense_item": item,
                "income": 0,
                "expense": float(amount),
                "direction": "expense",
            }
            for (department, business_line, item), amount in merged.items()
        ]

    def supplier_settlements_rows(self) -> list[dict]:
        """One receipt «Борг» for the document: the amount with VAT in the settlement currency of the contract (А8)
        and in the accounting currency; the settlement document is this one only under «by documents»."""
        amount = _d(self.get("document_amount"))
        contract = (
            frappe.db.get_value(
                "Counterparty Contract", self.contract, ["settlement_currency", "settlement_mode"], as_dict=True
            )
            if self.get("contract")
            else None
        )
        accounting_factor = _d(self.get("exchange_rate") or 1) / _d(self.get("exchange_multiplicity") or 1)
        currency = contract.settlement_currency if contract else None
        if not currency or currency == self.get("currency"):
            in_contract = amount
        else:
            in_contract = amount * accounting_factor / _factor(currency, self.posting_date)
        by_documents = bool(contract) and contract.settlement_mode == BY_DOCUMENTS
        return [
            {
                "organization": self.organization,
                "counterparty": self.get("counterparty"),
                "contract": self.get("contract"),
                "settlement_document_type": DOCTYPE if by_documents else None,
                "settlement_document": self.name if by_documents else None,
                "supplier_order": None,
                "settlement_type": "debt",
                "amount_currency": float(_round(in_contract)),
                "amount": float(_round(amount * accounting_factor)),
                "direction": "receipt",
            }
        ]

    def work_in_progress_rows(self) -> list[dict]:
        """FIN-409: receipt «other» in «Work In Progress» for each line with a production order;
        product and product_variant are empty; the net amount in the accounting currency; lines with
        the same order and department are merged."""
        from .other_expenses_form import row_net_amount

        factor = _d(self.get("exchange_rate") or 1) / _d(self.get("exchange_multiplicity") or 1)
        merged: dict[tuple, Decimal] = {}
        for row in self.get("expenses") or []:
            order = row.get("production_order")
            if not order:
                continue
            key = (order, row.get("department") or None)
            merged[key] = merged.get(key, Decimal(0)) + _round(_d(row_net_amount(row, self)) * factor)
        return [
            {
                "organization": self.organization,
                "department": department,
                "production_order": order,
                "product": None,
                "product_variant": None,
                "cost_element": "other",
                "amount": float(_round(amount)),
                "direction": "receipt",
            }
            for (order, department), amount in merged.items()
        ]

