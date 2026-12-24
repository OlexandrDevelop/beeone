# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Cash Receipt document, «Надходження в касу» (GRO-010): structure, numbering, rights.

Field behaviour, movements and the cashier's own-box restriction are added by GRO-102…GRO-113.
GRO-107: the checks of the save (`validate`) and of the posting (`before_submit`); the checks of the choices of the
fields are GRO-106 (`cash_receipt_form.check_choices`), the cash limits are GRO-108.
"""

import frappe

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.money import settlement_account
from beeone_app.money import operation_kinds

DEFAULT_PREFIX = "ПКО"

# the mandatory header fields (always) and by kind; the labels are the field names of the document
LABELS = {
    "posting_date": "Дата",
    "organization": "Організація",
    "cash_box": "Каса",
    "operation_kind": "Вид операції",
    "cash_flow_item": "Стаття руху грошових коштів",
    "counterparty": "Контрагент",
    "advance_holder": "Підзвітна особа",
    "bank_account": "Банківський рахунок (звідки)",
    "income_expense_item": "Стаття доходів і витрат",
    "business_line": "Напрям діяльності",
}
MANDATORY = [(name, LABELS[name]) for name in ("organization", "cash_box", "operation_kind", "cash_flow_item")]
KIND_MANDATORY = {
    "advance_holder": ("advance_holder_return",),
    "bank_account": ("from_bank",),
    "income_expense_item": ("other",),
    "business_line": ("other",),
}
# the settlements registers that show what was paid to a supplier: our payments minus the refunds received
SUPPLIER_PAYMENT_DOCUMENTS = ("Cash Payment", "Bank Payment", "Card Payment")
SUPPLIER_REFUND_DOCUMENTS = ("Cash Receipt", "Bank Receipt")


MOVEMENT_REGISTERS = [
    "Cash Balance",
    "Payment Calendar",
    "Invoices for Payment Register",
    "Customer Settlements",
    "Supplier Settlements",
    "Advance Holder Settlements",
    "Income Expense",
    "Income Expense Cash Basis",
    "Tax Book Entry",
    "Management Entry",
]


def ensure_movement_registers():
    """GRO-109, GRO-110, GRO-111: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers("Cash Receipt")
    wanted = MOVEMENT_REGISTERS + [name for name in current if name not in MOVEMENT_REGISTERS]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements("Cash Receipt", wanted)


def on_doctype_update():
    ensure_movement_registers()


def _lock_date(doc):
    from beeone_app.money.doctype.cash_payment.cash_payment import _lock_date

    return _lock_date(doc)


def _day(doc):
    return frappe.utils.getdate(doc.get("posting_date") or frappe.utils.today())


def has_permission(doc, ptype=None, user=None, **kwargs):
    """GRO-113: the Касир works only with the cash boxes he is assigned to (`cash_box.cashier`)."""
    from beeone_app.money.doctype.cash_payment.cash_payment import _own_box_only, _own_boxes

    user = user or frappe.session.user
    if not _own_box_only(user):
        return True
    return bool(doc.get("cash_box")) and doc.get("cash_box") in _own_boxes(user)


def permission_query_conditions(user=None):
    """GRO-113: the list of the Касир is limited to his cash boxes (the RLS by organizations is the platform's)."""
    from beeone_app.money.doctype.cash_payment.cash_payment import _own_box_only, _own_boxes

    user = user or frappe.session.user
    if not _own_box_only(user):
        return ""
    boxes = _own_boxes(user)
    if not boxes:
        return "1=0"
    return "`tabCash Receipt`.`cash_box` in ({})".format(", ".join(frappe.db.escape(box) for box in boxes))


class CashReceipt(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def check_permission(self, permtype="write", *args, **kwargs):
        """A posted document is not deleted; the platform text is replaced with the BeeOne one."""
        if permtype == "delete" and self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")
        return super().check_permission(permtype, *args, **kwargs)

    def on_trash(self):
        if self.docstatus == 1:
            frappe.throw("Спочатку скасуйте проведення")

    # ------------------------------------------------------------ the checks of the save

    def validate(self):
        self.clear_foreign_fields()
        self.check_mandatory_header()
        self.check_rows()
        self.check_amount()
        self.check_rate_values()
        self.check_rate()
        self.check_date()
        self.check_number()
        self.warn_advance_holder()

    def clear_foreign_fields(self):
        """The fields that do not belong to the operation kind are cleared silently."""
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import KIND_FIELDS, TABLE_KINDS

        kind = operation_kinds.base_kind("Cash Receipt", self.get("operation_kind"))
        for fieldname, kinds in KIND_FIELDS.items():
            if kind not in kinds:
                self.set(fieldname, None)
        if kind not in TABLE_KINDS:
            self.set("payment_details", [])

    def check_mandatory_header(self):
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import TABLE_KINDS

        def missing(label):
            frappe.throw(f"Не заповнено поле „{label}“", frappe.MandatoryError)

        for fieldname, label in MANDATORY:
            if not self.get(fieldname):
                missing(label)
        kind = operation_kinds.base_kind("Cash Receipt", self.operation_kind)
        if kind in TABLE_KINDS and not self.get("counterparty"):
            missing(LABELS["counterparty"])
        for fieldname, kinds in KIND_MANDATORY.items():
            if kind in kinds and not self.get(fieldname):
                missing(LABELS[fieldname])
        if not (self.get("accepted_from") or "").strip():
            frappe.throw("Вкажіть, від кого прийнято кошти", frappe.MandatoryError)

    def check_rows(self):
        """The contract of every row is chosen, the amounts are positive, the VAT rate is filled for a VAT payer and
        the VAT is inside the payment amount."""
        from beeone_app.money.doctype.cash_payment.cash_payment_form import is_vat_payer
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import TABLE_KINDS

        if self.get("operation_kind") not in TABLE_KINDS:
            return
        payer = is_vat_payer(self.get("organization"), self.get("posting_date") or frappe.utils.today())
        for row in self.get("payment_details") or []:
            if not row.get("contract"):
                frappe.throw(f"У рядку {row.idx} не вибрано договір", frappe.MandatoryError)
            if float(row.get("payment_amount") or 0) <= 0:
                frappe.throw(f"Сума платежу в рядку {row.idx} має бути більшою за нуль")
            if float(row.get("settlement_amount") or 0) <= 0:
                frappe.throw(f"Сума розрахунків у рядку {row.idx} має бути більшою за нуль")
            if float(row.get("settlement_rate") or 0) <= 0:
                frappe.throw(f"Курс розрахунків у рядку {row.idx} має бути більшим за нуль")
            if int(row.get("settlement_multiplicity") or 0) < 1:
                frappe.throw(f"Кратність розрахунків у рядку {row.idx} має бути не меншою за 1")
            if payer and not row.get("vat_rate"):
                frappe.throw(f"Не вибрано ставку ПДВ у рядку {row.idx}")
            if not 0 <= float(row.get("vat_amount") or 0) <= float(row.get("payment_amount") or 0):
                frappe.throw(f"ПДВ у рядку {row.idx} має бути від нуля до суми платежу")

    def check_amount(self):
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import TABLE_KINDS

        if self.operation_kind in TABLE_KINDS:
            if not self.get("payment_details"):
                return  # an empty table is refused at the posting: «Не заповнено розшифровку платежу»
            amount = sum(float(row.get("payment_amount") or 0) for row in self.get("payment_details"))
        else:
            amount = float(self.get("document_amount") or 0)
        if amount <= 0:
            frappe.throw("Сума документа має бути більшою за нуль")

    def check_rate_values(self):
        """The rate and the multiplicity are positive; the accounting currency has 1 / 1."""
        from beeone_app.company.settings import get_setting

        if self.get("currency") and self.currency == get_setting("accounting_currency"):
            self.exchange_rate = 1
            self.exchange_multiplicity = 1
            return
        if float(self.get("exchange_rate") or 0) <= 0 or int(self.get("exchange_multiplicity") or 0) < 1:
            frappe.throw("Курс і кратність мають бути більшими за нуль")

    def check_rate(self):
        """А1: a foreign currency needs a rate on or before the document date."""
        from beeone_app.company.settings import get_setting
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import get_rate

        if not get_setting("accounting_currency"):
            return
        if self.currency and not get_rate(self.currency, self.posting_date or frappe.utils.today()):
            date = str(self.posting_date or frappe.utils.today())[:10]
            frappe.throw(f"Не задано курс валюти {self.currency} на {date}")

    def check_date(self):
        """The date is filled, not in the future when the option forbids it, not before the start of the accounting
        and not in a closed period (the same for a change of a posted document)."""
        from beeone_app.company.settings import get_setting

        if not self.get("posting_date"):
            frappe.throw(f"Не заповнено поле „{LABELS['posting_date']}“", frappe.MandatoryError)
        day = _day(self)
        start = get_setting("accounting_start_date")
        if start and day < frappe.utils.getdate(start):
            frappe.throw(f"Дата документа раніше дати початку обліку ({frappe.utils.getdate(start)})")
        if self.future_dates_forbidden() and day > frappe.utils.getdate(frappe.utils.today()):
            frappe.throw("Дата документа не може бути пізніше поточної дати")
        self.check_period_open()

    def future_dates_forbidden(self):
        """The option «Забороняти документи майбутніми датами» of the accounting parameters."""
        from beeone_app.company.settings import DOCTYPE, get_setting

        return bool(frappe.get_meta(DOCTYPE).has_field("forbid_future_documents") and get_setting("forbid_future_documents"))

    def check_period_open(self, doc=None):
        from frappe.beeone.registers import posting

        doc = doc or self
        if posting.period_locked(doc):
            frappe.throw(f"Дата документа в закритому періоді ({_lock_date(doc)}); зміна неможлива")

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

    def warn_advance_holder(self):
        """The amount above the debt of the advance holder is only a warning."""
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import advance_holder_debt

        if self.get("operation_kind") != "advance_holder_return" or not self.get("advance_holder"):
            return
        debt = round(advance_holder_debt(self), 2)
        if round(float(self.get("document_amount") or 0), 2) > debt:
            frappe.msgprint(f"Сума перевищує борг підзвітної особи ({debt:.2f})", indicator="orange")

    # ------------------------------------------------------------ the checks of the posting

    def before_submit(self):
        self.check_not_deleted()
        self.check_period_open()
        self.check_details_sum()
        self.check_row_documents()
        self.check_counterparty_limit()
        self.warn_supplier_refund()

    def on_submit(self):
        self.warn_cash_box_limit()

    def check_counterparty_limit(self):
        """GRO-108: the daily cash settlements with the counterparty (receipts + payments) within the limit."""
        from beeone_app.money.cash_limits import check_counterparty_daily_limit
        from beeone_app.money.doctype.cash_receipt import movements

        if not self.get("counterparty") or operation_kinds.base_kind("Cash Receipt", self.get("operation_kind")) in ("from_bank", "other"):
            return
        check_counterparty_daily_limit(
            self.organization,
            self.counterparty,
            self.get("posting_date"),
            movements.base_amount(self, self.get("document_amount")),
            exclude_registrar=self.name,
        )

    def warn_cash_box_limit(self):
        """GRO-108: the balance at the end of the day over the cash limit of the box only warns (the rows are written)."""
        from beeone_app.money.cash_limits import cash_box_limit_warning

        text = cash_box_limit_warning(self.get("cash_box"), self.get("posting_date"), self.get("organization"))
        if text:
            frappe.msgprint(text, indicator="orange")

    def before_cancel(self):
        self.check_period_open()
        self._used_advance_documents = self.used_advance_documents()

    def on_cancel(self):
        """GRO-112: cancelling is allowed, but the settlements that used the advance of this document may change."""
        for name in getattr(self, "_used_advance_documents", None) or self.used_advance_documents():
            frappe.msgprint(f"Аванс за цим документом був зараховано документом {name}", indicator="orange")

    def used_advance_documents(self) -> list[str]:
        """The documents (offsets) that cleared the advance of this receipt, by «Customer Settlements»."""
        if not (self.get("name") and frappe.db.exists("DocType", "Customer Settlements")):
            return []
        return frappe.get_all(
            "Customer Settlements",
            filters={
                "settlement_document_type": self.doctype,
                "settlement_document": self.name,
                "registrar": ["!=", self.name],
            },
            pluck="registrar",
            distinct=True,
            order_by="registrar",
        )

    def before_update_after_submit(self):
        """GRO-112, editing in place (П17): the base class reposts the document in the same transaction (the movements
        are replaced and the cash balance is checked by the register); here the period of the old and the new date and
        the checks of the posting are made again. A failed check rejects the save, so the old movements stay."""
        self.check_not_deleted()
        ensure_movement_registers()
        old = self.get_doc_before_save()
        if old is not None and old.get("posting_date") != self.get("posting_date"):
            self.check_period_open(old)
        self.check_period_open()
        self.check_details_sum()
        self.check_row_documents()
        self.check_counterparty_limit()

    def check_not_deleted(self):
        if self.get("deletion_mark"):
            frappe.throw("Документ позначено на видалення")

    def check_details_sum(self):
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import TABLE_KINDS

        if self.get("operation_kind") not in TABLE_KINDS:
            return
        rows = self.get("payment_details") or []
        if not rows:
            frappe.throw("Не заповнено розшифровку платежу")
        total = round(sum(float(row.get("payment_amount") or 0) for row in rows), 2)
        if total != round(float(self.get("document_amount") or 0), 2):
            frappe.throw("Сума документа не дорівнює сумі розшифровки платежу")

    def check_row_documents(self):
        """The order is not cancelled, the invoice is posted, the mode «by documents» has the settlement document."""
        from beeone_app.money.doctype.cash_receipt.cash_receipt_form import TABLE_KINDS

        if self.get("operation_kind") not in TABLE_KINDS:
            return
        for row in self.get("payment_details") or []:
            if row.get("order") and row.get("order_type"):
                state = frappe.db.get_value(row.order_type, row.order, "order_state")
                if state and frappe.db.get_value(f"{row.order_type} State", state, "state_group") == "canceled":
                    frappe.throw(f"Замовлення „{row.order}“ скасоване")
            if row.get("invoice") and row.get("invoice_type"):
                if frappe.db.get_value(row.invoice_type, row.invoice, "docstatus") != 1:
                    frappe.throw(f"Рахунок „{row.invoice}“ не проведений")
            if (
                row.get("contract")
                and row.get("settlement_type") == "debt"
                and not row.get("settlement_document")
                and frappe.db.get_value("Counterparty Contract", row.contract, "settlement_mode") == "by_documents"
            ):
                frappe.throw(f"У рядку {row.idx} вкажіть документ розрахунків")

    def paid_to_supplier(self, contract):
        """What was paid to the supplier by the contract: our payments minus the refunds, by «Supplier Settlements»."""
        marks = ", ".join(["%s"] * (len(SUPPLIER_PAYMENT_DOCUMENTS) + len(SUPPLIER_REFUND_DOCUMENTS)))
        return float(
            frappe.db.sql(
                f"""select coalesce(sum(case when registrar_type in ({", ".join(["%s"] * len(SUPPLIER_PAYMENT_DOCUMENTS))})
                then abs(amount_currency) else -abs(amount_currency) end), 0)
                from `tabSupplier Settlements`
                where contract = %s and registrar_type in ({marks}) and registrar != %s""",
                (
                    *SUPPLIER_PAYMENT_DOCUMENTS,
                    contract,
                    *SUPPLIER_PAYMENT_DOCUMENTS,
                    *SUPPLIER_REFUND_DOCUMENTS,
                    self.get("name") or "",
                ),
            )[0][0]
            or 0
        )

    def warn_supplier_refund(self):
        """A refund above what was paid to the supplier is only a warning: the supplier may return an advance."""
        if self.get("operation_kind") != "supplier_refund":
            return
        totals = {}
        for row in self.get("payment_details") or []:
            if row.get("contract"):
                totals[row.contract] = totals.get(row.contract, 0) + float(row.get("settlement_amount") or 0)
        for contract, amount in totals.items():
            if round(amount, 2) > round(self.paid_to_supplier(contract), 2):
                frappe.msgprint("Повернення більше за сплачене постачальнику", indicator="orange")
                return

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def tax_book_movements(self) -> list[dict]:
        from beeone_app.money.doctype.cash_receipt import movements

        return movements.tax_book_rows(self)

    def make_movements(self):
        from beeone_app.money.doctype.cash_receipt import movements

        result = movements.make_movements(self)
        from beeone_app.money import cash_management

        result["Management Entry"] = cash_management.management_entries(self, result, receipt=True) + settlement_account.management_entries(
            self, result, receipt=True
        )
        return result
