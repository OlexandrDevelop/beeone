# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Incoming Tax Invoice document (PDV-006): structure and numbering.

Server checks of registration and credit (PDV-016); the credit movements and postings (PDV-017) come later.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_first_day, getdate

from hivefirm.core.document import HiveFirmDocument
from hivefirm.core.numbering import name_for

DEFAULT_PREFIX = "ВПН"
DOCTYPE = "Incoming Tax Invoice"

# «Складений» field `purchase_document` of docs/пдв/вхідна-податкова-накладна.md; Additional Expenses is added
# together with its DocType
PURCHASE_DOCUMENT_TYPES = ("Purchase Receipt", "Expense Report", "Bank Payment", "Cash Payment")


class IncomingTaxInvoice(HiveFirmDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_organization_is_vat_payer()
        self.check_adjustment_source()
        self.check_conditional_mandatory()
        self.check_supplier_tin()
        self.check_erpn_registration()
        self.check_supplier_invoice_unique()
        self.check_credit_share()
        self.check_exchange_rate()
        document_type = self.get("purchase_document_type")
        if document_type and document_type not in PURCHASE_DOCUMENT_TYPES:
            frappe.throw(
                _("Тип документа „{0}“ недопустимий для поля „{1}“").format(document_type, _("Purchase Document"))
            )

    def before_submit(self):
        self.check_rows()
        self.check_first_event_not_covered()

    def check_organization_is_vat_payer(self):
        from hivefirm.money.doctype.cash_payment.cash_payment_form import is_vat_payer

        if not is_vat_payer(self.organization, self.posting_date or frappe.utils.today()):
            frappe.throw(_("Організація „{0}“ не є платником ПДВ").format(self.organization))

    def check_adjustment_source(self):
        if self.operation_kind != "adjustment":
            return
        if not self.source_invoice_number:
            frappe.throw(_("Для розрахунку коригування вкажіть ПН-підставу"), frappe.MandatoryError)
        base_exists = frappe.db.exists(
            DOCTYPE,
            {
                "organization": self.organization,
                "counterparty": self.counterparty,
                "operation_kind": "invoice",
                "supplier_invoice_number": self.source_invoice_number,
                "docstatus": ["<", 2],
                "name": ["!=", self.name or ""],
            },
        )
        if not base_exists:
            # docs: not blocking, the credit is adjusted without the base
            frappe.msgprint(
                _("Вхідної ПН {0} у базі немає: кредит коригується без підстави").format(self.source_invoice_number),
                indicator="orange",
            )

    def check_erpn_registration(self):
        if self.operation_kind == "import":
            # the customs declaration is the base of the credit; there is no ERPN registration (docs, «Види операцій»)
            return
        if not (self.erpn_reg_number and self.erpn_reg_date):
            frappe.throw(_("Податковий кредит можливий лише за ПН, зареєстрованою в ЄРПН"))
        if self.supplier_invoice_date and getdate(self.erpn_reg_date) < getdate(self.supplier_invoice_date):
            frappe.throw(_("Дата реєстрації в ЄРПН не може бути раніше дати складання ПН"))
        if self.posting_date and getdate(self.posting_date) < getdate(self.erpn_reg_date):
            frappe.throw(_("Дата обліку не може бути раніше дати реєстрації в ЄРПН"))

    def check_supplier_tin(self):
        if self.operation_kind == "import" or not self.counterparty:
            return
        if not frappe.db.get_value("Counterparty", self.counterparty, "itn"):
            frappe.throw(_("У постачальника „{0}“ немає ІПН платника ПДВ").format(self.counterparty))

    def check_supplier_invoice_unique(self):
        if self.operation_kind == "import":
            return
        duplicate = frappe.db.exists(
            DOCTYPE,
            {
                "organization": self.organization,
                "counterparty": self.counterparty,
                "supplier_invoice_number": self.supplier_invoice_number,
                "supplier_invoice_date": self.supplier_invoice_date,
                "docstatus": ["<", 2],
                "name": ["!=", self.name or ""],
            },
        )
        if duplicate:
            frappe.throw(
                _("ПН постачальника {0} від {1} уже зареєстрована").format(
                    self.supplier_invoice_number, self.supplier_invoice_date
                )
            )

    def check_credit_share(self):
        if self.credit_kind == "pro_rata" and not 0 <= flt(self.credit_share) <= 100:
            frappe.throw(_("Частка кредиту має бути в межах 0–100"))

    def check_exchange_rate(self):
        if flt(self.exchange_rate) <= 0:
            frappe.throw(_("Курс має бути більше нуля"))

    def check_rows(self):
        rows = self.get("items") or []
        if not rows:
            frappe.throw(_("Заповніть рядки"))
        tolerance = 0.01 * len(rows)
        for row in rows:
            if not (row.item_description or "").strip():
                frappe.throw(_("У рядку {0} не заповнено опис").format(row.idx))
            rate_kind, rate = frappe.db.get_value("VAT Rate", row.vat_rate, ["vat_kind", "rate"]) or (None, 0)
            if rate_kind != "taxable":
                frappe.throw(_("У рядку {0}: для вхідної ПН ставка має бути оподатковуваною").format(row.idx))
            if self.operation_kind != "adjustment" and (flt(row.base) < 0 or flt(row.vat_amount) < 0):
                frappe.throw(
                    _("У рядку {0}: суми допускаються від'ємними лише для розрахунку коригування").format(row.idx)
                )
            if abs(flt(row.vat_amount) - round(flt(row.base) * flt(rate) / 100, 2)) > tolerance + 1e-9:
                frappe.throw(_("ПДВ у рядку {0} не відповідає базі та ставці").format(row.idx))

    def check_first_event_not_covered(self):
        """The first event «received» of the purchase document must have an uncovered rest (register balance)."""
        if self.operation_kind != "invoice" or not (self.purchase_document_type and self.purchase_document):
            return
        receipt, expense, found = frappe.db.sql(
            """select coalesce(sum(case movement when 'receipt' then vat_amount else 0 end), 0),
                      coalesce(sum(case movement when 'expense' then vat_amount else 0 end), 0),
                      count(*)
               from `tabVAT First Event`
               where organization = %s and direction = 'received'
                 and event_document_type = %s and event_document = %s""",
            (self.organization, self.purchase_document_type, self.purchase_document),
        )[0]
        # a document without any first event has nothing to be covered: only a fully covered one is refused
        if found and flt(receipt) - flt(expense) <= 0:
            frappe.throw(_("За документом „{0}“ вже отримано ПН на всю суму").format(self.purchase_document))

    def tax_period_start(self):
        """A2: the tax period of the credit is the month of `erpn_reg_date`, not of the invoice date."""
        return get_first_day(self.erpn_reg_date)

    def credit_deadline(self):
        """A2: the last day of the right to the credit: `erpn_reg_date` + the Tax Parameter `credit_period_days`
        valid on that date (a global value, not hard-coded); None when the parameter is not set."""
        rows = frappe.get_all(
            "Tax Parameter",
            filters={"parameter": "credit_period_days", "valid_from": ["<=", str(self.erpn_reg_date)]},
            or_filters=[["organization", "is", "not set"]],
            fields=["value", "organization"],
            order_by="valid_from desc, creation desc",
            limit=5,
        )
        for row in rows:
            if not row.organization and row.value:
                return add_days(getdate(self.erpn_reg_date), int(row.value))
        return None

    def check_conditional_mandatory(self):
        """The platform does not enforce `mandatory_depends_on` on the server, so the conditions are checked here."""
        required = ()
        if self.operation_kind == "adjustment":
            required = ("source_invoice_number",)
        if self.credit_kind == "pro_rata":
            required += ("credit_share",)
        missing = [self.meta.get_label(name) for name in required if self.get(name) in (None, "")]
        if missing:
            frappe.throw(
                _("Не заповнено обов'язкові поля: {0}").format(", ".join(_(label) for label in missing)),
                frappe.MandatoryError,
            )
