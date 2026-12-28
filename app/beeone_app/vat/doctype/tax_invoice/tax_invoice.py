# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Tax Invoice document (PDV-005): structure and numbering; the invoice number, the dates, the
rate and the filling by the base (PDV-010: «Нумерація і дата», A1, A2, A5).

Calculation of rows and totals (PDV-011: A3, A4, A4a, «Підсумки документа»). Checks on write and posting (PDV-012: «Перевірки при записі і проведенні»);
movements and ERPN exchange are added by later tasks.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_first_day, get_last_day, getdate, today

from beeone_app.products.units import classifier_unit
from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for

DEFAULT_PREFIX = "ПДВН"
DOCTYPE = "Tax Invoice"

SELF_REASONS = (
    "own_nonproduction", "asset_liquidation", "free_supply", "non_business_use", "below_purchase_price", "below_residual_value",
    "non_object_operations", "exempt_operations",
)  # = beeone_app.ledger.postings.vat.SELF_REASONS
# T-3030: the reasons 08 / 09 of the purchase without the right to the credit (ПКУ ст. 198.5, 201.1): no entry, the form line 4 only
NON_CREDIT_REASONS = ("non_object_operations", "exempt_operations")
# the reasons of the compensating liabilities of ПКУ ст. 198.5 (04, 13, 08, 09): line 4 of the form. The minimum base (ст. 188.1: 12, 15, 16)
# and the liquidation of a fixed asset (ст. 189.9: 05) are the supplies by the rate: line 1 / 3
COMPENSATING_REASONS = ("own_nonproduction", "non_business_use") + NON_CREDIT_REASONS
VAT_LIABILITIES = "VAT Liabilities"
VAT_FIRST_EVENT = "VAT First Event"
MOVEMENT_REGISTERS = [VAT_LIABILITIES, VAT_FIRST_EVENT]
# `erpn_status` values after which the unposting is forbidden (docs: «Скасування проведення і повторне проведення»)
SENT_STATUSES = ("sent", "registered", "suspended")

# «Складений» fields of docs/пдв/податкова-накладна.md; the commission agent report and the retail sales report
# are added together with their DocTypes
BASE_DOCUMENT_TYPES = ("Sales Shipment", "Service Act", "Bank Receipt", "Cash Receipt")
SUMMARY_DOCUMENT_TYPES = ("Sales Shipment", "Service Act")
# T-2836: the summary invoice «на себе» of the compensating liabilities and the minimum base (Дт 949 Кт 643 → Дт 643 Кт 641): the write-off,
# the transfer to a department, the disposal of an asset; a sales shipment is in it by its own reason (the minimum base)
SELF_DOCUMENT_TYPES = ("Stock Write-off", "Stock Transfer", "Asset Disposal", "Incoming Tax Invoice")


def _check(document_type, allowed, label):
    if document_type and document_type not in allowed:
        frappe.throw(_("Тип документа „{0}“ недопустимий для поля „{1}“").format(document_type, _(label)))


DKPP_RE = re.compile(r"^\d{2}\.\d{2}\.\d{2}$")
TIN_RE = re.compile(r"^(\d{10}|\d{12})$")
# `first_event_kind` allowed by the operation kind; «Повернення» is never allowed (docs: Перша подія)
FIRST_EVENT_BY_OPERATION = {
    "shipment": ("goods_shipment", "service_document"),
    "prepayment": ("payment",),
}
# «Статуси»: the allowed transitions of `erpn_status`
ERPN_TRANSITIONS = {
    "not_registered": ("signed", "sent"),
    "signed": ("sent", "not_registered"),
    "sent": ("registered", "rejected", "suspended"),
    "rejected": ("not_registered",),
    "suspended": ("registered", "rejected"),
    "registered": (),
}

ORDINARY_REQUIRED = (
    "counterparty", "contract", "first_event_kind", "base_document", "buyer_tin", "buyer_name",
)


def ensure_movement_registers():
    """PDV-013: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


TAX_MANAGER_ROLE = "Керівник податкового обліку"


def ensure_roles():
    """The role of the head of tax accounting (docs/пдв/податкова-накладна.md, «Статус ЄРПН»: «Зареєструвати вручну»)."""
    if not frappe.db.exists("Role", TAX_MANAGER_ROLE):
        frappe.get_doc({"doctype": "Role", "role_name": TAX_MANAGER_ROLE, "desk_access": 1}).insert(ignore_permissions=True)


def on_doctype_update():
    ensure_movement_registers()
    ensure_roles()


class TaxInvoice(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.check_registered_unchanged()
        self.check_signature_valid()
        self.check_conditional_mandatory()
        self.fill_dates()
        self.check_organization()
        self.check_counterparty()
        self.check_first_event_kind()
        self.check_dates()
        self.check_rows_input()
        self.check_bases()
        self.check_erpn_fields()
        self.fill_exchange_rate()
        self.calculate()
        self.check_invoice_number_unchanged()
        _check(self.get("base_document_type"), BASE_DOCUMENT_TYPES, "Base Document Type")
        for row in self.get("items") or []:
            _check(row.get("event_document_type"), BASE_DOCUMENT_TYPES + SELF_DOCUMENT_TYPES, "Event Document Type")
        for row in self.get("bases") or []:
            _check(row.get("document_type"), SUMMARY_DOCUMENT_TYPES + SELF_DOCUMENT_TYPES, "Document Type")

    def before_submit(self):
        ensure_movement_registers()
        self.check_before_posting()
        self.assign_invoice_number()

    # ------------------------------------------------------------------ dates (docs: «Нумерація і дата»)

    def first_event_date(self):
        """The date of the first event: the date of the base document; None for a summary invoice."""
        return base_event_date(self.get("base_document_type"), self.get("base_document"))

    def fill_dates(self):
        """`invoice_date` = the date of the first event, `posting_date` = `invoice_date` when not set;
        `register_deadline` by PKU art. 201.10 (`registration_deadline`) from `invoice_date`."""
        if not self.get("invoice_date"):
            self.invoice_date = self.first_event_date() or today()
        if not self.get("posting_date"):
            self.posting_date = self.invoice_date
        self.register_deadline = registration_deadline(self.invoice_date)

    def check_dates(self):
        invoice_date = getdate(self.invoice_date)
        if invoice_date > getdate(today()):
            frappe.throw(_("Дата складання ПН не може бути в майбутньому"))
        event_date = self.first_event_date()
        # the history from 1С (migration): the invoices were issued and registered in the ERPN as they are
        if event_date and not _history():
            if invoice_date < getdate(event_date):
                frappe.throw(_("Дата ПН не може бути раніше за першу подію ({0})").format(event_date))
            # the term of the register, not a constant: the date of the invoice is not later than the event + term
            days = register_days(self.get("organization"), event_date)
            if days is not None and invoice_date > add_days(getdate(event_date), cint(days)):
                frappe.throw(
                    _("Дата складання ПН пізніше граничного строку: {0}").format(
                        add_days(getdate(event_date), cint(days))
                    )
                )
        if self.get("posting_date") and getdate(self.posting_date) < invoice_date:
            frappe.throw(_("Дата обліку не може бути раніше дати складання ПН"))

    # ------------------------------------------------------------------ A2: the rate

    def fill_exchange_rate(self):
        """A2: the NBU rate on `invoice_date`; stored per one unit (rate / multiplicity), so that
        `base_uah = round(base * exchange_rate, 2)`. A missing rate blocks the document."""
        from beeone_app.company import currency_rates

        currency = self.get("currency")
        if not currency or currency == accounting_currency():
            self.exchange_rate = 1
            return
        found = currency_rates.get_rate(currency, self.invoice_date)
        if not found:
            frappe.throw(_("Не задано курс {0} на {1}").format(currency, self.invoice_date))
        self.exchange_rate = flt(found["rate"]) / (cint(found["multiplicity"]) or 1)
        if flt(self.exchange_rate) <= 0:
            frappe.throw(_("Курс має бути більше нуля"))

    def to_uah(self, amount):
        """A2: an amount of the base document in hryvnias, rounded to 0.01."""
        return round(flt(amount) * flt(self.get("exchange_rate") or 1), 2)

    # ------------------------------------------------------------------ PDV-011: rows and totals

    def calculate(self):
        """A3/A4a and «Підсумки документа»: every row is recalculated, the totals are the sums of the rounded rows."""
        for row in self.get("items") or []:
            calculate_row(row, self.get("operation_kind"))
        set_totals(self)

    # ------------------------------------------------------------------ the invoice number

    def invoice_year(self):
        return getdate(self.invoice_date).year

    def numbering_period(self):
        """(SQL condition on `invoice_date`, values) of the numbering period of the invoice: the calendar year, or the
        month when «Нумерація податкових накладних» is «month» (the numbering of the user's 1С started anew every
        month, and the ERPN accepted it)."""
        day = getdate(self.invoice_date)
        if frappe.db.get_single_value("BeeOne Settings", "tax_invoice_numbering") == "month":
            return "extract(year from invoice_date) = %s and extract(month from invoice_date) = %s", (day.year, day.month)
        return "extract(year from invoice_date) = %s", (day.year,)

    def check_invoice_number_unchanged(self):
        if self.is_new() or not self.get("invoice_number"):
            return
        before = self.get_doc_before_save()
        if before and before.get("invoice_number") and before.invoice_number != self.invoice_number:
            if before.erpn_status == "registered" or not frappe.has_role("Керівник податкового обліку"):
                frappe.throw(_("Номер ПН не змінюється"))
            frappe.get_doc(
                {
                    "doctype": "Comment",
                    "comment_type": "Info",
                    "reference_doctype": self.doctype,
                    "reference_name": self.name,
                    "content": _("Номер ПН змінено вручну: {0} → {1}").format(before.invoice_number, self.invoice_number),
                }
            ).insert(ignore_permissions=True)

    def assign_invoice_number(self):
        """The first posting takes the next number of the organization in the calendar year of `invoice_date`;
        a repeated posting keeps it. The counter is taken under a lock of the organization row, so two parallel
        postings never get one number."""
        if self.get("invoice_number"):
            self.check_invoice_number_unique()
            return
        kept = self.amended_number()
        if kept:
            self.invoice_number = kept
            self.check_invoice_number_unique()
            return
        frappe.db.sql("select name from `tabOrganization` where name = %s for update", self.organization)
        # the number before «/» as an integer: split_part on PostgreSQL, substring_index on MariaDB
        head = (
            "cast(split_part(invoice_number, '/', 1) as integer)"
            if frappe.db.db_type == "postgres"
            else "cast(substring_index(invoice_number, '/', 1) as unsigned)"
        )
        period, values = self.numbering_period()
        last = frappe.db.sql(
            f"""select coalesce(max({head}), 0)
               from `tabTax Invoice`
               where organization = %s and {period} and invoice_number like '%%/%%'""",
            (self.organization, *values),
        )[0][0]
        self.invoice_number = f"{cint(last) + 1}/{self.branch_number()}"

    def branch_number(self):
        """Without branches the suffix is «1» (docs: Рішення: без філій — «/1»)."""
        return 1

    def amended_number(self):
        """The number of the cancelled document this one amends: a re-posting after a cancellation does not take a
        new number unless the cancelled invoice has been sent to the ERPN."""
        source = self.get("amended_from")
        if not source:
            return None
        number, status, year = frappe.db.get_value(
            self.doctype, source, ["invoice_number", "erpn_status", "invoice_date"]
        ) or (None, None, None)
        if not number or status in ("sent", "registered", "suspended"):
            return None
        if frappe.db.get_single_value("BeeOne Settings", "tax_invoice_numbering") == "month":
            same = (getdate(year).year, getdate(year).month) == (getdate(self.invoice_date).year, getdate(self.invoice_date).month)
        else:
            same = getdate(year).year == self.invoice_year()
        return number if same else None

    def check_invoice_number_unique(self):
        period, values = self.numbering_period()
        duplicate = frappe.db.sql(
            f"""select name from `tabTax Invoice`
               where organization = %s and {period} and invoice_number = %s
                 and name != %s and name != %s and docstatus < 2 limit 1""",
            (self.organization, *values, self.invoice_number, self.name or "", self.get("amended_from") or ""),
        )
        if duplicate:
            frappe.throw(_("ПН з номером {0} уже існує").format(self.invoice_number))

    def check_conditional_mandatory(self):
        """The platform does not enforce `mandatory_depends_on` on the server, so the conditions are checked here."""
        required = ()
        if self.tax_invoice_kind == "ordinary":
            required = ORDINARY_REQUIRED
        elif self.tax_invoice_kind == "summary":
            required = ("no_invoice_reason",)
        for name in required:
            if not self.get(name):
                if name == "no_invoice_reason":
                    frappe.throw(_("Вкажіть тип причини"), frappe.MandatoryError)
                frappe.throw(_("Не заповнено поле „{0}“").format(_(self.meta.get_label(name))), frappe.MandatoryError)

    # ------------------------------------------------------------------ PDV-012: checks on write

    def check_registered_unchanged(self):
        """«Зареєстровану ПН не змінювати»: once registered in the ERPN no field or row may change, whatever the
        caller (a form or a direct API call)."""
        if self.is_new():
            return
        before = self.get_doc_before_save()
        if not before or before.get("erpn_status") != "registered":
            return
        if self.get("erpn_status") != "registered":
            frappe.throw(_("ПН зареєстровано в ЄРПН: статус змінити не можна"))
        if _snapshot(before) != _snapshot(self):
            frappe.throw(_("ПН зареєстровано в ЄРПН: зміни заборонено"))

    # ------------------------------------------------------------------ PDV-014: ERPN exchange

    def check_signature_valid(self):
        """«Підписаний документ»: a change after signing voids the signature: the journal entry becomes outdated and
        `erpn_status` returns to «Не зареєстровано» (only while the invoice is not registered and not sent)."""
        if self.is_new() or not self.get("signed_document"):
            return
        before = self.get_doc_before_save()
        if not before or before.get("erpn_status") not in ("signed", "rejected"):
            return
        if _snapshot(before, content=True) == _snapshot(self, content=True):
            return
        self._outdate_signed_document = self.signed_document
        self.erpn_status = "not_registered"

    def on_update(self):
        name = self.__dict__.pop("_outdate_signed_document", None)
        if name:
            frappe.db.set_value("Signed Document", name, "status", "outdated", update_modified=False)

    def check_organization(self):
        """The organization is a VAT payer on `invoice_date` (the accounting policy) and has a TIN."""
        from beeone_app.money.doctype.cash_payment.cash_payment_form import is_vat_payer

        if not self.organization:
            return  # the mandatory check of the framework names the empty field
        if not is_vat_payer(self.organization, self.invoice_date):
            frappe.throw(
                _("Організація „{0}“ не є платником ПДВ на {1}: податкову накладну складати не потрібно").format(
                    self.organization, self.invoice_date
                )
            )
        if not frappe.db.get_value("Organization", self.organization, "vat_number"):
            frappe.throw(_("Не заповнено ІПН організації"))

    def check_counterparty(self):
        """The buyer: has a TIN of a VAT payer, is a buyer; the contract belongs to it and to the organization and
        agrees with the contract of the base document."""
        if self.tax_invoice_kind != "ordinary":
            return
        values = frappe.db.get_value(
            "Counterparty", self.counterparty, ["itn", "is_customer", "is_commission_agent"], as_dict=True
        )
        if not values:
            return
        # a buyer without an ITN gets an invoice not given to the buyer (reason 02, «Неплатник»), T-2564
        not_given = self.get("no_invoice_reason") in ("buyer_not_payer", "below_threshold", "retail_fiscal")
        if not TIN_RE.match((values.itn or "").strip()) and not not_given and not _history():
            frappe.throw(
                _("У контрагента „{0}“ не заповнено ІПН платника ПДВ: складіть зведену ПН або вкажіть ІПН").format(
                    self.counterparty
                )
            )
        if not (values.is_customer or values.is_commission_agent):
            frappe.throw(_("Контрагент „{0}“ не є покупцем").format(self.counterparty))
        contract = frappe.db.get_value(
            "Counterparty Contract", self.contract, ["counterparty", "organization", "contract_kind"], as_dict=True
        )
        if contract:
            if (
                contract.counterparty != self.counterparty
                or (self.organization and contract.organization != self.organization)
                or contract.contract_kind not in ("with_customer", "with_commission_agent")
            ):
                frappe.throw(_("Договір „{0}“ не належить контрагенту „{1}“").format(self.contract, self.counterparty))
            if self.get("base_document_type") and self.get("base_document"):
                meta = frappe.get_meta(self.base_document_type)
                if meta.has_field("contract"):
                    base_contract = frappe.db.get_value(self.base_document_type, self.base_document, "contract")
                    if base_contract and base_contract != self.contract:
                        frappe.throw(_("Договір ПН не збігається з договором документа-основи"))

    def check_first_event_kind(self):
        allowed = FIRST_EVENT_BY_OPERATION.get(self.get("operation_kind"))
        kind = self.get("first_event_kind")
        if self.tax_invoice_kind == "summary" or not kind:
            return
        if kind == "return" or (allowed and kind not in allowed):
            frappe.throw(_("Перша подія не відповідає виду операції ПН"))

    def check_rows_input(self):
        """Checks of the rows that do not depend on the calculation: the description, the price, the rate, the codes."""
        for row in self.get("items") or []:
            n = row.idx
            if not (row.get("item_description") or "").strip():
                frappe.throw(_("У рядку {0} не заповнено опис").format(n))
            if flt(row.get("price")) < 0:
                frappe.throw(_("Ціна не може бути від'ємною"))
            kind = vat_kind_and_percent(row.get("vat_rate"))[0]
            if kind == "not_object":
                frappe.throw(_("Операції поза об'єктом оподаткування не відображаються в ПН"))
            self.check_row_codes(row, kind)

    def check_row_codes(self, row, kind):
        """UKTZED (goods) / DKPP (service) code and the exemption code of a row."""
        n, code = row.idx, (row.get("uktzed_code") or "").strip()
        is_service = bool(row.get("item")) and frappe.db.get_value("Item", row.item, "item_type") == "service"
        zero_rate = kind == "taxable" and vat_kind_and_percent(row.get("vat_rate"))[1] == 0
        if not code:
            if is_service:
                frappe.throw(_("У рядку {0}: не заповнено код ДКПП послуги").format(n))
            if row.get("item") or kind == "exempt" or zero_rate:
                frappe.throw(_("У рядку {0}: не заповнено код УКТЗЕД").format(n))
        elif is_service:
            if not DKPP_RE.match(code) and not _history():
                frappe.throw(_("Код ДКПП має формат NN.NN.NN"))
        elif row.get("item") and not re.match(r"^(\d{4}|\d{10})$", code) and not _history():
            frappe.throw(_("Код УКТЗЕД у ПН має містити 4 цифри (10 для експорту/імпорту)"))
        if kind == "exempt" and not (row.get("exemption_code") or "").strip():
            frappe.throw(_("У рядку {0} вкажіть код пільги").format(n))

    def check_bases(self):
        """A document is included in one summary invoice only; an invoice «на себе» is counted by its reason (a sales shipment is
        in a retail summary and in an invoice «на себе» at once)."""
        if self.tax_invoice_kind != "summary":
            return
        reason = self.get("no_invoice_reason") if self.get("no_invoice_reason") in SELF_REASONS else ""
        for entry in self.get("bases") or []:
            other = frappe.db.sql(
                """select b.parent from `tabTax Invoice Base` b join `tabTax Invoice` t on t.name = b.parent
                   where b.document_type = %s and b.document = %s and b.parent != %s and t.docstatus < 2
                     and (case when t.no_invoice_reason in %s then t.no_invoice_reason else '' end) = %s limit 1""",
                (entry.get("document_type"), entry.get("document"), self.name or "", SELF_REASONS, reason),
            )
            if other:
                frappe.throw(_("Документ „{0}“ уже включено у зведену ПН {1}").format(entry.document, other[0][0]))

    def check_erpn_fields(self):
        """The status graph, the registration number and the registration date."""
        status, number = self.get("erpn_status") or "not_registered", self.get("erpn_reg_number")
        if not self.is_new():
            before = self.get_doc_before_save()
            old = (before.get("erpn_status") or "not_registered") if before else status
            manual = self.flags.get("manual_registration") and status == "registered"
            if old != status and not manual and status not in ERPN_TRANSITIONS.get(old, ()):
                frappe.throw(_("Недопустимий перехід статусу ЄРПН"))
        if (status == "registered") != bool(number):
            frappe.throw(_("Реєстраційний номер ЄРПН має бути заповнений тоді й лише тоді, коли статус «Зареєстровано»"))
        if number and frappe.db.exists(
            "Tax Invoice",
            {"organization": self.organization, "erpn_reg_number": number, "name": ["!=", self.name or ""], "docstatus": ["<", 2]},
        ):
            frappe.throw(_("ПН з реєстраційним номером {0} уже існує").format(number))
        if self.get("erpn_reg_date") and getdate(self.erpn_reg_date) < getdate(self.invoice_date):
            frappe.throw(_("Дата реєстрації не може бути раніше дати складання ПН"))

    # ------------------------------------------------------------------ PDV-012: checks on posting

    def check_before_posting(self):
        if not self.get("items"):
            frappe.throw(_("Заповніть рядки податкової накладної"))
        if self.tax_invoice_kind == "summary" or self.get("operation_kind") == "summary_month":
            if not self.get("no_invoice_reason"):
                frappe.throw(_("Вкажіть тип причини"))
            if not self.get("bases"):
                frappe.throw(_("Включіть документи"))
        if self.get("no_invoice_reason") == "other" and not (self.get("comment") or "").strip():
            frappe.throw(_("Для причини «Інше» вкажіть коментар"))
        tolerance = max(len(self.get("bases") or []), 1) if self.get("operation_kind") == "summary_month" else 1
        rest = {}
        for row in self.get("items"):
            self.check_row_amounts(row, tolerance)
            if self.get("operation_kind") == "shipment":
                self.check_row_event(row, rest)

    def check_row_amounts(self, row, tolerance):
        n = row.idx
        if self.get("operation_kind") != "summary_month" and flt(row.base) <= 0:
            frappe.throw(_("Обсяг постачання у рядку {0} має бути більше нуля").format(n))
        if self.get("operation_kind") == "shipment" and flt(row.qty) <= 0:
            frappe.throw(_("У рядку {0} кількість має бути більше нуля").format(n))
        expected = line_vat(row.base, row.vat_rate)
        if abs(dec(row.vat_amount) - expected) > CENT * tolerance:
            frappe.throw(_("Сума ПДВ у рядку {0} не відповідає базі та ставці").format(n))
        if abs(dec(row.total) - (dec(row.base) + dec(row.vat_amount))) > CENT:
            frappe.throw(_("Сума ПДВ у рядку {0} не відповідає базі та ставці").format(n))

    def check_row_event(self, row, rest):
        """The row belongs to the organization's event document and its quantity is not above the part of the base
        row not yet written in other invoices (the register of the first event)."""
        document_type = row.get("event_document_type") or self.get("base_document_type")
        document = row.get("event_document") or self.get("base_document")
        if not (document_type and document and row.get("source_row")):
            return
        n = row.idx
        meta = frappe.get_meta(document_type)
        table = next((t for t in ("inventory", "services") if meta.has_field(t)), None)
        source = next(
            (r for r in frappe.get_doc(document_type, document).get(table) or [] if cint(r.idx) == cint(row.source_row)),
            None,
        ) if table else None
        if not source:
            frappe.throw(_("У рядку {0} не знайдено рядок документа-основи").format(n))
        if (document_type, document) not in rest:
            rest[(document_type, document)] = _register_rest(self.organization, document_type, document)
        entry = rest[(document_type, document)].get((cint(source.idx), source.vat_rate))
        full = flt(source.total) - flt(source.vat_amount)
        available = full
        if entry and entry[0] > 0:
            available = min(full, max(entry[0] - entry[1], 0))
        left = round(flt(source.qty) * (available / full if full else 0), 3)
        if flt(row.qty) > left + 0.0005:
            frappe.throw(
                _("У рядку {0} кількість перевищує невиписану за документом ({1})").format(n, left)
            )


    # ------------------------------------------------------------------ PDV-013: posting

    def _check_before_post(self):
        super()._check_before_post()
        # an edit in place is allowed only while the invoice is not sent to the ERPN (docs: «П17»)
        before = self.get_doc_before_save()
        if (
            before is not None
            and before.docstatus == 1
            and before.get("erpn_status") in SENT_STATUSES
            and before.get("erpn_status") == self.get("erpn_status")
            and _snapshot(before) != _snapshot(self)
        ):
            frappe.throw(_("ПН надіслано до ЄРПН: зміни заборонено"))

    def _check_before_unpost(self):
        super()._check_before_unpost()
        if self.get("erpn_status") in SENT_STATUSES:
            frappe.throw(
                _("ПН надіслано до ЄРПН: скасування проведення неможливе; виправляйте розрахунком коригування")
            )

    def make_movements(self):
        return {VAT_LIABILITIES: self.liabilities_movements(), VAT_FIRST_EVENT: self.first_event_movements()}

    def operation_class(self, row):
        """`vat_operation_class` of the row by its rate: the main rate, another rate, the zero rate, exempt or
        not an object. The zero rate of a supply to a non-resident buyer is the export (ПКУ ст. 195.1.1: the goods leave
        the customs territory by the export customs declaration, form line 2.1); any other zero rate is «zero_other»
        (form line 3). The row of an invoice «на себе» of the reasons of ПКУ ст. 198.5 (04, 08, 09, 13) is the compensating
        liability («compensating»): line 4 of the form (наказ МФУ № 21, рядки 4.1-4.3), not the supply of line 1 / 3."""
        kind, percent = vat_kind_and_percent(row.vat_rate)
        if kind in ("exempt", "not_object"):
            return kind
        if self.get("no_invoice_reason") in COMPENSATING_REASONS and percent > 0:
            return "compensating"
        if percent <= 0:
            return "zero_export" if self.is_export() else "zero_other"
        return "taxable_main" if percent == 20 else "taxable_other"

    def is_export(self):
        """The buyer is a non-resident (Counterparty.is_nonresident): the supply is an export."""
        return bool(self.counterparty and frappe.db.get_value("Counterparty", self.counterparty, "is_nonresident"))

    def liabilities_movements(self):
        """One receipt per (VAT rate, operation class) with the base in hryvnias and the VAT of the rows; the
        counterparty of a summary invoice is empty. Nothing is written for rows without base and VAT."""
        groups = {}
        for row in self.get("items") or []:
            total = groups.setdefault((row.vat_rate, self.operation_class(row)), [Decimal(0), Decimal(0)])
            total[0] += round2(row.base)
            total[1] += round2(row.vat_amount)
        registered_date = self.get("erpn_reg_date")
        return [
            {
                "organization": self.organization,
                "tax_period": get_first_day(self.invoice_date),
                "counterparty": None if self.tax_invoice_kind == "summary" else self.counterparty,
                "vat_rate": rate,
                "operation_class": operation_class,
                "tax_document_type": DOCTYPE,
                "tax_document": self.name,
                "base": float(base),
                "vat_amount": float(vat),
                "registered": 1 if self.get("erpn_status") == "registered" else 0,
                "registered_date": getdate(registered_date) if registered_date else None,
                "invoice_number": self.get("invoice_number"),
                "movement": "receipt",
            }
            for (rate, operation_class), (base, vat) in groups.items()
            if base or vat
        ]

    def first_event_events(self, document_type, document):
        """The receipts of the first-event register of the document: the dimensions the expense repeats."""
        return frappe.db.sql(
            """select vat_rate, contract, event_kind, counterparty, event_date from `tabVAT First Event`
               where organization = %s and direction = 'issued' and movement = 'receipt'
                 and event_document_type = %s and event_document = %s order by creation, name""",
            (self.organization, document_type, document),
            as_dict=True,
        )

    def first_event_movements(self):
        """Expense of the first event «issued» by the rows with an event document (by the base document when the
        row has none): the invoiced base and VAT, with the dimensions of the receipt. A document with no receipt
        in the register is not a first event of the register and is not touched. A5: the part of a shipment
        covered by the advances of the contract is closed in the same movement together with the advance."""
        spent = {}
        for row in self.get("items") or []:
            document_type = row.get("event_document_type") or self.get("base_document_type")
            document = row.get("event_document") or self.get("base_document")
            if not (document_type and document):
                continue
            entry = spent.setdefault((document_type, document, row.vat_rate, cint(row.get("source_row"))), [0.0, 0.0])
            entry[0] += flt(row.base)
            entry[1] += flt(row.vat_amount)
        rows = []
        events = {}
        for (document_type, document, rate, line_no), (base, vat) in spent.items():
            if (document_type, document) not in events:
                events[(document_type, document)] = self.first_event_events(document_type, document)
            found = events[(document_type, document)]
            if not found:
                continue
            rows.append(self.expense_row(document_type, document, rate, base, vat, found, line_no))
        if self.get("operation_kind") == "shipment" and not _history():
            rows += self.advance_cover_rows(rows, events)
        self.flags.first_event_rows = rows
        return rows

    def expense_row(self, document_type, document, rate, base, vat, events, line_no=None):
        event = next((e for e in events if e.vat_rate == rate), events[0])
        row = {
            "organization": self.organization,
            "direction": "issued",
            "counterparty": event.counterparty or self.counterparty,
            "contract": event.contract or self.get("contract"),
            "event_document_type": document_type,
            "event_document": document,
            "vat_rate": rate,
            "event_kind": event.event_kind,
            "base": -flt(base, 2),
            "vat_amount": -flt(vat, 2),
            "event_date": event.event_date,
            "movement": "expense",
        }
        if line_no:
            row["line_no"] = line_no
        return row

    def advance_cover_rows(self, rows, events):
        """A5: what is left of the shipments of this invoice after it, up to the rest of the advances of the
        contract, is expensed on the shipment and on the payment events (the oldest payment first)."""
        if not self.get("contract"):
            return []
        need = advance_rest(self.organization, self.counterparty, self.contract)
        if need <= 0:
            return []
        result = []
        shipments = {(r["event_document_type"], r["event_document"], r["vat_rate"]): r for r in rows}
        for (document_type, document, rate), spent in shipments.items():
            if need <= 0:
                break
            if document_type == "Bank Receipt" or document_type == "Cash Receipt":
                continue
            left = frappe.db.sql(
                """select coalesce(sum(base), 0), coalesce(sum(vat_amount), 0) from `tabVAT First Event`
                   where organization = %s and direction = 'issued' and event_document_type = %s
                     and event_document = %s and vat_rate = %s""",
                (self.organization, document_type, document, rate),
            )[0]
            left_base, left_vat = flt(left[0]) + spent["base"], flt(left[1]) + spent["vat_amount"]
            cover = min(left_base, need)
            if cover <= 0.004:
                continue
            vat = left_vat * cover / left_base
            result.append(
                self.expense_row(document_type, document, rate, cover, vat, events[(document_type, document)])
            )
            result += self.advance_expense_rows(cover)
            need -= cover
        return result

    def advance_expense_rows(self, cover):
        """The same base taken from the payment events of the contract (the oldest first)."""
        payments = frappe.db.sql(
            """select event_document_type, event_document, vat_rate, event_kind, contract, counterparty,
                      min(event_date) event_date, sum(base) base, sum(vat_amount) vat_amount
               from `tabVAT First Event`
               where organization = %s and direction = 'issued' and event_kind = 'payment'
                 and counterparty = %s and coalesce(contract, '') = %s
               group by event_document_type, event_document, vat_rate, event_kind, contract, counterparty
               having sum(base) > 0 order by min(event_date), min(creation)""",
            (self.organization, self.counterparty, self.contract),
            as_dict=True,
        )
        result = []
        for payment in payments:
            if cover <= 0.004:
                break
            part = min(flt(payment.base), cover)
            vat = flt(payment.vat_amount) * part / flt(payment.base)
            result.append(
                self.expense_row(payment.event_document_type, payment.event_document, payment.vat_rate, part, vat, [payment])
            )
            cover -= part
        return result

    def check_balances(self):
        """The first event «issued» cannot go below zero (the rows are locked, so two concurrent postings do not
        spend one rest twice)."""
        from beeone_app.core.balances import check_negative

        keys = [
            {
                "organization": row["organization"],
                "direction": row["direction"],
                "event_document_type": row["event_document_type"],
                "event_document": row["event_document"],
                "vat_rate": row["vat_rate"],
            }
            for row in self.flags.get("first_event_rows") or []
        ]
        if not keys or _history():
            return
        dims = ["organization", "direction", "event_document_type", "event_document", "vat_rate"]
        for key in keys:
            message = _("За документом „{0}“ податкову накладну вже виписано повністю").format(key["event_document"])
            for resource in ("base", "vat_amount"):
                check_negative(VAT_FIRST_EVENT, dims, resource, message, keys=[key])


# ---------------------------------------------------------------------- helpers shared with the form


def _history():
    """The invoices of the 1С history (migration beeone_app.migration.utp): they were issued and registered in the ERPN
    as they are, so the checks and the advance offset (A5) of a new invoice do not apply to them."""
    return bool(frappe.flags.get("in_migration_utp"))


def _snapshot(doc, content=False):
    """The content of a document without the service fields, to see whether it was changed; `content=True` also
    leaves out the ERPN exchange fields (what a signature covers is the invoice, not its status)."""
    skip = {"modified", "modified_by", "creation", "owner", "idx", "docstatus"}
    if content:
        skip |= {"erpn_status", "erpn_reg_number", "erpn_reg_date", "signed_document", "register_deadline"}

    def values(d):
        return {k: v for k, v in d.as_dict().items() if k not in skip and not isinstance(v, (list, dict))}

    return (
        values(doc),
        [values(r) for r in doc.get("items") or []],
        [values(r) for r in doc.get("bases") or []],
    )


@frappe.whitelist()
def register_manually(name, erpn_reg_number, erpn_reg_date):
    """«Зареєструвати вручну»: the receipt came outside the program (docs/пдв/податкова-накладна.md, «Статус ЄРПН»). The number and
    the date are required; the change goes to the log of the document."""
    if frappe.session.user != "Administrator" and not frappe.has_role("Керівник податкового обліку"):
        frappe.throw(_("Недостатньо прав: зареєструвати ПН вручну може Керівник податкового обліку"), frappe.PermissionError)
    if not (erpn_reg_number or "").strip() or not erpn_reg_date:
        frappe.throw(_("Вкажіть номер і дату реєстрації в ЄРПН"))
    doc = frappe.get_doc("Tax Invoice", name)
    if doc.docstatus != 1:
        frappe.throw(_("Документ не проведено"))
    if doc.erpn_status == "registered":
        frappe.throw(_("ПН зареєстровано в ЄРПН: статус змінити не можна"))
    before = doc.erpn_status
    doc.flags.manual_registration = True
    doc.erpn_status = "registered"
    doc.erpn_reg_number = erpn_reg_number.strip()
    doc.erpn_reg_date = erpn_reg_date
    doc.save()
    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Info",
            "reference_doctype": doc.doctype,
            "reference_name": doc.name,
            "content": _("ПН зареєстровано вручну: № {0} від {1} (було: {2})").format(erpn_reg_number, erpn_reg_date, before),
        }
    ).insert(ignore_permissions=True)
    return doc.name


def accounting_currency():
    from beeone_app.company.settings import get_setting

    return get_setting("accounting_currency")


def registration_deadline(date):
    """The last day to register a tax invoice / adjustment calculation composed on `date` (PKU art. 201.10, T-3028):
    composed on the 1st-15th - until the last day of the same month, on the 16th-last day - until the 15th of the next."""
    date = getdate(date)
    last_day = get_last_day(date)
    return last_day if date.day <= 15 else add_days(last_day, 15)


def register_days(organization, date):
    """`pn_register_days` of the Tax Parameter register on the date (the organization's value first)."""
    from beeone_app.company.tax_parameters import tax_parameter

    value = tax_parameter("pn_register_days", organization, date)
    return None if value is None else cint(value)


def base_event_date(document_type, document):
    """The date of the first event by the base document: the document date; for a bank receipt the date of the
    bank document when it is set."""
    if not (document_type and document):
        return None
    meta = frappe.get_meta(document_type)
    fields = [f for f in ("bank_document_date", "posting_date") if meta.has_field(f)]
    values = frappe.db.get_value(document_type, document, fields, as_dict=True) or {}
    return values.get("bank_document_date") or values.get("posting_date")


def _register_rest(organization, document_type, document, **extra):
    """Per (line_no, vat_rate): [receipt base, expense base, receipt vat, expense vat] of the first-event register."""
    rows = frappe.get_all(
        "VAT First Event",
        filters={
            "organization": organization,
            "direction": "issued",
            "event_document_type": document_type,
            "event_document": document,
            **extra,
        },
        fields=["line_no", "vat_rate", "movement", "base", "vat_amount"],
    )
    result = {}
    for row in rows:
        entry = result.setdefault((cint(row.line_no), row.vat_rate), [0.0, 0.0, 0.0, 0.0])
        # the expense is stored with a minus sign; the entry keeps it as a positive spent amount
        shift, sign = (0, 1) if row.movement == "receipt" else (1, -1)
        entry[shift] += sign * flt(row.base)
        entry[2 + shift] += sign * flt(row.vat_amount)
    return result


def advance_rest(organization, counterparty, contract):
    """A5: the not yet offset part of the advances (prepayment invoices) of the contract: receipt - expense."""
    rows = frappe.db.sql(
        """select coalesce(sum(base), 0)
           from `tabVAT First Event`
           where organization = %s and direction = 'issued' and event_kind = 'payment'
             and counterparty = %s and coalesce(contract, '') = %s""",
        (organization, counterparty, contract or ""),
    )
    return max(flt(rows[0][0]), 0)


def rows_by_base(organization, document_type, document, operation_kind, counterparty=None, contract=None):
    """A1/A5: the rows of the invoice by the base document as dicts of `Tax Invoice Item`.

    shipment: the taxable rows of the document by the part not covered yet by posted invoices (the register
    «expense» of the document) and less the advance rest of the contract; prepayment: one row per VAT rate by the
    rest of the payment. An advance in excess never makes a second invoice: the remainder is simply zero."""
    if not (document_type and document):
        return []
    doc = frappe.get_doc(document_type, document)
    if operation_kind == "prepayment":
        return _prepayment_rows(organization, doc)
    return _shipment_rows(organization, doc, counterparty or doc.get("counterparty"), contract or doc.get("contract"))


def _vat_percent(vat_rate):
    kind, rate = frappe.db.get_value("VAT Rate", vat_rate, ["vat_kind", "rate"]) or (None, 0)
    return kind, flt(rate)


def _shipment_rows(organization, doc, counterparty, contract):
    table = next((t for t in ("inventory", "services") if doc.meta.has_field(t)), None)
    rest = _register_rest(organization, doc.doctype, doc.name)
    # a posted document has offset its advances already (А1/А5): the covered share is the part of the document paid by the
    # advances in «Розрахунки з покупцями»; a draft is covered by the not issued advance rest of the contract
    share = _covered_share(doc) if doc.docstatus == 1 else None
    advance = advance_rest(organization, counterparty, contract) if share is None else 0
    result = []
    for row in (doc.get(table) or []) if table else []:
        kind, percent = _vat_percent(row.vat_rate) if row.vat_rate else (None, 0)
        if kind == "not_object":
            continue
        base = flt(row.total) - flt(row.vat_amount)
        full = base
        if share:
            base = round(base * (1 - share), 2)
        entry = rest.get((cint(row.idx), row.vat_rate))
        if entry and entry[0] > 0:
            # the part of the row already written in posted invoices is not repeated
            base = min(base, max(entry[0] - entry[1], 0))
        if base <= 0:
            continue
        cover = min(advance, base)
        base, advance = base - cover, advance - cover
        if base <= 0:
            continue
        ratio = base / full if full else 0
        filled = item_fill(row.item, row.vat_rate) if row.get("item") else {}
        vat_amount = round(base * percent / 100, 2)
        if abs(base - full) < 0.005 and row.get("vat_amount") is not None and abs(flt(row.vat_amount) - vat_amount) <= 0.01:
            # T-2716, as 1C: the whole row of the event document gives its own VAT (its rounding), not base × rate
            vat_amount = round(flt(row.vat_amount), 2)
        result.append(
            {
                "item": row.item,
                "item_description": filled.get("item_description"),
                "uktzed_code": filled.get("uktzed_code"),
                "exemption_code": filled.get("exemption_code"),
                "uom": classifier_unit(row),
                "qty": round(flt(row.qty) * ratio, 4),
                # the price of the invoice is without VAT: a document with the prices with VAT gives base / qty (T-2564)
                "price": round(full / flt(row.qty), 4) if flt(row.qty) else flt(row.price),
                "vat_rate": row.vat_rate,
                "base": round(base, 2),
                "vat_amount": vat_amount,
                "total": round(base + vat_amount, 2),
                "source_row": row.idx,
                "event_document_type": doc.doctype,
                "event_document": doc.name,
            }
        )
    return result


def _covered_share(doc) -> float:
    """The share (0…1) of the posted sale document paid by the advances it offset (rows «Аванс» of its settlements)."""
    if not frappe.db.exists("DocType", "Customer Settlements"):
        return 0.0
    covered = -flt(
        frappe.db.sql(
            """select coalesce(sum(amount), 0) from `tabCustomer Settlements`
            where registrar_type = %s and registrar = %s and settlement_type = 'advance' and direction = 'expense'""",
            (doc.doctype, doc.name),
        )[0][0]
    )
    total = flt(doc.get("document_amount")) * flt(doc.get("exchange_rate") or 1) / flt(doc.get("exchange_multiplicity") or 1)
    return min(covered / total, 1.0) if covered > 0 and total > 0 else 0.0


def _prepayment_rows(organization, doc):
    by_rate = {}
    for row in doc.get("payment_details") or []:
        entry = by_rate.setdefault(row.vat_rate, [0.0, 0.0])
        entry[0] += flt(row.payment_amount) - flt(row.vat_amount)
        entry[1] += flt(row.vat_amount)
    rest = _register_rest(organization, doc.doctype, doc.name)
    result = []
    for vat_rate, (base, vat) in by_rate.items():
        issued = sum(v[1] for (line, rate), v in rest.items() if rate == vat_rate)
        base = round(base - issued, 2)
        if base <= 0:
            continue
        percent = _vat_percent(vat_rate)[1] if vat_rate else 0
        vat_amount = round(base * percent / 100, 2)
        result.append(
            {
                "vat_rate": vat_rate,
                "base": base,
                "vat_amount": vat_amount,
                "total": round(base + vat_amount, 2),
                "event_document_type": doc.doctype,
                "event_document": doc.name,
            }
        )
    return result


# ---------------------------------------------------------------------- PDV-011: rows, totals, summary grouping

CENT = Decimal("0.01")


def dec(value):
    return Decimal(str(value or 0))


def round2(value):
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


def vat_kind_and_percent(vat_rate):
    """(vat_kind, percent) of the rate; a missing rate has no VAT."""
    if not vat_rate:
        return None, Decimal(0)
    kind, rate = frappe.db.get_value("VAT Rate", vat_rate, ["vat_kind", "rate"]) or (None, 0)
    return kind, dec(rate)


def line_vat(base, vat_rate):
    """A3: `round(base × rate / 100, 2)`; «Без ПДВ», «Не об'єкт» and the zero rate give 0."""
    kind, percent = vat_kind_and_percent(vat_rate)
    if kind in ("exempt", "not_object") or percent <= 0:
        return Decimal(0)
    return round2(dec(base) * percent / 100)


def vat_inside(total, vat_rate):
    """The advance: VAT is a part `total × rate / (100 + rate)` of the amount that includes VAT."""
    kind, percent = vat_kind_and_percent(vat_rate)
    if kind in ("exempt", "not_object") or percent <= 0:
        return Decimal(0)
    return round2(dec(total) * percent / (100 + percent))


def calculate_row(row, operation_kind):
    """A3 for a row (a document row, a dict or a form row); returns the row.

    shipment: `base = round(qty × price, 2)` when both are set (otherwise the base stays as given);
    prepayment: no qty/price, the base is kept, and when only the amount with VAT is given the VAT is taken from inside it.
    `vat_amount` and `total` follow the base (a summary row keeps the summed VAT); `exemption_code` is kept only for the «Без ПДВ» rate."""
    get = row.get if hasattr(row, "get") else (lambda k, d=None: getattr(row, k, d))

    def put(field, value):
        if hasattr(row, "set") and callable(row.set):
            row.set(field, value)
        elif isinstance(row, dict):
            row[field] = value
        else:
            setattr(row, field, value)

    vat_rate = get("vat_rate")
    if operation_kind == "prepayment":
        put("qty", None)
        put("price", None)
        if not dec(get("base")) and dec(get("total")):
            vat = vat_inside(get("total"), vat_rate)
            put("base", float(round2(dec(get("total")) - vat)))
    elif operation_kind == "shipment" and dec(get("qty")) and get("price") is not None and get("qty") is not None:
        put("base", float(round2(dec(get("qty")) * dec(get("price")))))
    base = round2(get("base"))
    # A4: the VAT of a summary row is the sum of the VAT of the documents, not recalculated from the base
    vat = round2(get("vat_amount")) if operation_kind == "summary_month" else line_vat(base, vat_rate)
    # T-2716, as 1C: the VAT of a row of the event document (a shipment row) is taken from that document, not recalculated:
    # its rounding may differ by a kopeck from base × rate (1C: 7 000,00 with VAT → VAT 1 166,66, base 5 833,34)
    if operation_kind == "shipment" and get("event_document") and get("vat_amount") is not None:
        given = round2(get("vat_amount"))
        if given != vat and abs(given - vat) <= Decimal("0.01"):
            vat = given
    put("base", float(base))
    put("vat_amount", float(vat))
    put("total", float(base + vat))
    if vat_kind_and_percent(vat_rate)[0] != "exempt":
        put("exemption_code", None)
    return row


def set_totals(doc):
    """`total_base`, `total_vat`, `total_amount` = the sums of the already rounded rows, no float drift."""
    rows = doc.get("items") or []
    for field, column in (("total_base", "base"), ("total_vat", "vat_amount"), ("total_amount", "total")):
        value = float(sum((round2(r.get(column)) for r in rows), Decimal(0)))
        if hasattr(doc, "set") and callable(doc.set):
            doc.set(field, value)
        else:
            doc[field] = value
    return doc


def item_fill(item, vat_rate=None):
    """«Номенклатура › При зміні»: description, UKTZED (goods) or DKPP (service) code, unit and VAT rate of the item.
    The UKTZED code is 4 digits for a domestic supply and the whole 10 for an export (a taxable zero rate)."""
    if not item:
        return {}
    meta = frappe.get_meta("Item")
    wanted = ["item_name", "full_name", "item_type", "stock_uom", "vat_rate", "service_code"]
    wanted += [f for f in ("customs_code", "exemption_code") if meta.has_field(f)]
    values = frappe.db.get_value("Item", item, wanted, as_dict=True) or {}
    rate = values.get("vat_rate")
    kind, percent = vat_kind_and_percent(rate)
    if values.get("item_type") == "service":
        code = values.get("service_code")
    else:
        code = values.get("customs_code")
        if code and meta.get_field("customs_code").fieldtype == "Link":
            code = frappe.db.get_value("Customs Code", code, "customs_code") or code
        code = "".join(ch for ch in str(code or "") if ch.isdigit())
        if code and not (kind == "taxable" and percent == 0):
            code = code[:4]
    if not code:
        # T-2564: the code of the item in its last tax invoice (1С kept the code in the rows of the invoices, not in
        # the item)
        code = _last_invoice_code(item)
    return {
        "item_description": values.get("full_name") or values.get("item_name"),
        "uktzed_code": code or None,
        "uom": values.get("stock_uom"),
        "vat_rate": rate,
        "exemption_code": values.get("exemption_code") if kind == "exempt" else None,
    }


def _last_invoice_code(item):
    rows = frappe.db.sql(
        """select i.uktzed_code from `tabTax Invoice Item` i join `tabTax Invoice` t on t.name = i.parent
        where i.parenttype = 'Tax Invoice' and t.docstatus = 1 and i.item = %s and coalesce(i.uktzed_code, '') not in ('', '—')
        order by t.invoice_date desc, t.creation desc limit 1""",
        item,
    )
    return rows[0][0].strip() if rows else None


def rows_by_bases(bases):
    """A4: the rows of a summary invoice grouped by (VAT rate, exemption code); `base` and `vat_amount` are the sums
    of the rows of the documents of «Основи» with this rate, `item` is empty."""
    groups = {}
    for entry in bases or []:
        document_type, document = entry.get("document_type"), entry.get("document")
        if not (document_type and document and document_type in SUMMARY_DOCUMENT_TYPES):
            continue
        doc = frappe.get_doc(document_type, document)
        table = next((t for t in ("inventory", "services") if doc.meta.has_field(t)), None)
        for row in (doc.get(table) or []) if table else []:
            kind = vat_kind_and_percent(row.vat_rate)[0] if row.vat_rate else None
            if kind == "not_object":
                continue
            exemption = item_fill(row.get("item"))["exemption_code"] if row.get("item") and kind == "exempt" else None
            group = groups.setdefault((row.vat_rate, exemption), [Decimal(0), Decimal(0), document_type, document])
            group[0] += dec(row.total) - dec(row.vat_amount)
            group[1] += dec(row.vat_amount)
    result = []
    for (vat_rate, exemption), (base, vat, document_type, document) in groups.items():
        base, vat = round2(base), round2(vat)
        result.append(
            {
                "vat_rate": vat_rate,
                "exemption_code": exemption,
                "base": float(base),
                "vat_amount": float(vat),
                "total": float(base + vat),
                "event_document_type": document_type,
                "event_document": document,
            }
        )
    return result
