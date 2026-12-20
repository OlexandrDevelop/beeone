# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Incoming Tax Invoice document (PDV-006): structure and numbering.

Server checks of registration and credit (PDV-016); the credit movements, the first event cover and the unposting
guard (PDV-017). The accounting entries (Дт 641 / Кт 644) belong to the accounting module and are not written here.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.vat.enums import INCOMING_OPERATION_IMPORT

DEFAULT_PREFIX = "ВПН"
DOCTYPE = "Incoming Tax Invoice"

# «Складений» field `purchase_document` of docs/пдв/вхідна-податкова-накладна.md; Additional Expenses is added
# together with its DocType
CUSTOMS_DECLARATION = "Customs Import Declaration"
PURCHASE_DOCUMENT_TYPES = ("Purchase Receipt", "Expense Report", "Bank Payment", "Cash Payment", CUSTOMS_DECLARATION)

VAT_CREDIT = "VAT Credit"
VAT_FIRST_EVENT = "VAT First Event"
MOVEMENT_REGISTERS = [VAT_CREDIT, VAT_FIRST_EVENT]
# statuses of the Regulated Report from which the return is filed (docs: «Подано»)
FILED_STATUSES = ("sent", "accepted")
VAT_RETURN_GENERATOR = "vat_return"


def ensure_movement_registers():
    """PDV-017: declare the registers the document writes (idempotent; the registers must exist)."""
    if not frappe.db.exists("DocType", "Document Movements"):
        return
    from frappe.beeone.registers import meta

    current = meta.movement_registers(DOCTYPE)
    wanted = current + [name for name in MOVEMENT_REGISTERS if name not in current]
    if current == wanted or not all(frappe.db.exists("Register", name) for name in MOVEMENT_REGISTERS):
        return
    from beeone_app.hooks import ensure_document_movements

    ensure_document_movements(DOCTYPE, wanted)


def on_doctype_update():
    ensure_movement_registers()


class IncomingTaxInvoice(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def validate(self):
        self.fill_from_declaration()
        self.set_posting_date()
        self.set_credit_period()
        self.calculate_totals()
        self.check_organization_is_vat_payer()
        self.check_adjustment_source()
        self.fill_credit_share()
        self.check_conditional_mandatory()
        self.check_supplier_tin()
        self.check_erpn_registration()
        self.check_credit_period()
        self.check_supplier_invoice_unique()
        self.check_credit_share()
        self.check_exchange_rate()
        document_type = self.get("purchase_document_type")
        if document_type and document_type not in PURCHASE_DOCUMENT_TYPES:
            frappe.throw(
                _("Тип документа „{0}“ недопустимий для поля „{1}“").format(document_type, _("Purchase Document"))
            )

    def set_posting_date(self):
        """The date of the document is the date of the registration in ERPN (docs, «Нумерація і дата»): set when the
        document is made or the registration date changes; a later edit of the date by hand stays."""
        if self.is_import() or not self.get("erpn_reg_date"):
            return
        before = None if self.is_new() else self.get_doc_before_save()
        if before is None or str(before.get("erpn_reg_date") or "")[:10] != str(self.erpn_reg_date)[:10]:
            self.posting_date = getdate(self.erpn_reg_date)

    def set_credit_period(self):
        """A2: the credit goes to the month of the registration in ERPN unless the user chose a later month (ПКУ ст. 198.6:
        the right to the credit lasts 365 days from the date of the tax invoice); the period is the first day of it."""
        if self.get("credit_period"):
            self.credit_period = get_first_day(self.credit_period)
        elif self.get("erpn_reg_date"):
            self.credit_period = get_first_day(self.erpn_reg_date)

    def check_credit_period(self):
        """The chosen period is not before the month of the registration and starts within the 365 days from the date of
        the tax invoice (a tax invoice without the right to the credit has no term)."""
        if not (self.get("credit_period") and self.get("erpn_reg_date")) or _history():
            return
        period = getdate(self.credit_period)
        if period < get_first_day(self.erpn_reg_date):
            frappe.throw(_("Період податкового кредиту {0} не може бути раніше місяця реєстрації в ЄРПН ({1})").format(
                period, get_first_day(self.erpn_reg_date)))
        if self.credit_kind == "none":
            return
        deadline = self.credit_deadline()
        if deadline and period > getdate(deadline):
            frappe.throw(_("Строк права на податковий кредит за ПН від {0} минув {1}: оберіть період не пізніше "
                           "цього строку").format(self.supplier_invoice_date or self.erpn_reg_date, deadline))

    def calculate_totals(self):
        """`total_base` = Σ base, `total_vat` = Σ vat_amount, `total_amount` = `total_base + total_vat` (signed for an adjustment)."""
        rows = self.get("items") or []
        self.total_base = round(sum(flt(r.base) for r in rows), 2)
        self.total_vat = round(sum(flt(r.vat_amount) for r in rows), 2)
        self.total_amount = round(self.total_base + self.total_vat, 2)

    def before_submit(self):
        ensure_movement_registers()
        self.check_rows()
        self.check_import()
        self.check_first_event_not_covered()

    # ------------------------------------------------------------ PDV-018: import by a customs declaration

    def is_import(self):
        return self.operation_kind == INCOMING_OPERATION_IMPORT

    def fill_from_declaration(self):
        """Kind «Імпорт»: the declaration is the base of the credit and the settlement document (ПКУ ст. 198.6, 201.12).
        The number and the date of the declaration take the place of the supplier invoice; the customs is the
        counterparty; there is no ERPN registration, so the credit period is the month of the declaration date."""
        if not self.is_import():
            return
        if self.get("purchase_document_type") != CUSTOMS_DECLARATION or not self.get("purchase_document"):
            frappe.throw(_("Для виду «Імпорт (митна декларація)» вкажіть митну декларацію"), frappe.MandatoryError)
        declaration = frappe.db.get_value(
            CUSTOMS_DECLARATION,
            self.purchase_document,
            ["organization", "declaration_number", "posting_date", "customs", "customs_contract", "docstatus"],
            as_dict=True,
        )
        if not declaration:
            frappe.throw(_("Митної декларації „{0}“ не існує").format(self.purchase_document))
        if declaration.organization != self.organization:
            frappe.throw(_("Митна декларація „{0}“ належить іншій організації").format(self.purchase_document))
        self.counterparty = declaration.customs
        self.contract = declaration.customs_contract
        self.supplier_invoice_number = declaration.declaration_number
        self.supplier_invoice_date = getdate(declaration.posting_date)
        # the declaration is the base of the credit by itself: its number and date stand in for the ERPN registration
        self.erpn_reg_number = declaration.declaration_number
        self.erpn_reg_date = getdate(declaration.posting_date)

    def check_import(self):
        """Posting: the declaration is posted, is taken by one invoice, the rows are its base (customs value + duty)
        and its VAT (`vat_total`)."""
        if not self.is_import():
            return
        if frappe.db.get_value(CUSTOMS_DECLARATION, self.purchase_document, "docstatus") != 1:
            frappe.throw(_("Митна декларація „{0}“ не проведена").format(self.purchase_document))
        duplicate = frappe.db.exists(
            DOCTYPE,
            {
                "operation_kind": INCOMING_OPERATION_IMPORT,
                "purchase_document_type": CUSTOMS_DECLARATION,
                "purchase_document": self.purchase_document,
                "docstatus": ["<", 2],
                "name": ["!=", self.name or ""],
            },
        )
        if duplicate:
            frappe.throw(
                _("За митною декларацією „{0}“ вже є вхідна ПН {1}").format(self.purchase_document, duplicate)
            )
        base, vat = declaration_amounts(self.purchase_document)
        rows = self.get("items") or []
        if abs(sum(flt(r.base) for r in rows) - base) > 0.005 or abs(sum(flt(r.vat_amount) for r in rows) - vat) > 0.005:
            frappe.throw(_("Суми ПН не збігаються з митною декларацією: база {0}, ПДВ {1}").format(base, vat))

    # ------------------------------------------------------------ PDV-017: posting

    def _check_before_post(self):
        super()._check_before_post()
        # an edit in place moves the credit: neither the old nor the new period may be filed
        before = self.get_doc_before_save()
        if before is not None and before.docstatus == 1 and before.get("erpn_reg_date"):
            self.check_period_not_filed(before.get("credit_period") or before.erpn_reg_date, before.organization)
        self.check_period_not_filed(self.tax_period_start(), self.organization)

    def _check_before_unpost(self):
        super()._check_before_unpost()
        self.check_period_not_filed(self.tax_period_start(), self.organization)

    def check_period_not_filed(self, reg_date, organization):
        """The credit period (`credit_period`, else the month of `erpn_reg_date`) is closed by a filed VAT return (docs:
        «Подано»)."""
        if not reg_date:
            return
        start = get_first_day(reg_date)
        end = get_last_day(reg_date)
        filed = frappe.db.sql(
            """select rr.name from `tabRegulated Report` rr
               join `tabReport Kind` rk on rk.name = rr.report_kind
               where rr.organization = %s and rk.generator = %s and rr.status in %s
                 and rr.period_from <= %s and rr.period_to >= %s limit 1""",
            (organization, VAT_RETURN_GENERATOR, FILED_STATUSES, end, start),
        )
        if filed:
            frappe.throw(
                _("Період податкового кредиту {0} закрито поданою декларацією з ПДВ {1}").format(start, filed[0][0])
            )

    def check_balances(self):
        """The first event «received» of the purchase document cannot go below zero (the rows are locked, so two
        concurrent postings do not spend one rest twice)."""
        from beeone_app.core.balances import check_negative

        keys = [
            {
                "organization": row["organization"],
                "direction": row["direction"],
                "event_document_type": row["event_document_type"],
                "event_document": row["event_document"],
                "vat_rate": row["vat_rate"],
            }
            for row in self.first_event_movements()
        ]
        if not keys or _history():
            return
        dims = ["organization", "direction", "event_document_type", "event_document", "vat_rate"]
        message = _("За документом „{0}“ вже отримано ПН на всю суму").format(self.purchase_document)
        for resource in ("base", "vat_amount"):
            check_negative(VAT_FIRST_EVENT, dims, resource, message, keys=keys)

    def make_movements(self):
        return {VAT_CREDIT: self.credit_movements(), VAT_FIRST_EVENT: self.first_event_movements()}

    def credit_movements(self):
        """Per row: base, the credit VAT and the VAT without the right, in the credit period (A2: the month of
        `erpn_reg_date` or a later one chosen within 365 days).
        Full: credit = VAT; pro rata: VAT × share / 100; none: credit 0. Signs of an adjustment are kept."""
        period = self.tax_period_start()
        rows = []
        for row in self.get("items") or []:
            vat = flt(row.vat_amount, 2)
            if self.credit_kind == "full":
                credit = vat
            elif self.credit_kind == "pro_rata":
                credit = flt(vat * flt(self.credit_share) / 100, 2)
            else:
                credit = 0.0
            rows.append(
                {
                    "organization": self.organization,
                    "tax_period": period,
                    "counterparty": self.counterparty,
                    "vat_rate": row.vat_rate,
                    "credit_kind": self.credit_kind,
                    "tax_document": self.name,
                    "base": flt(row.base, 2),
                    "credit_vat": credit,
                    "non_credit_vat": flt(vat - credit, 2),
                    "erpn_reg_number": self.erpn_reg_number,
                    "supplier_invoice_date": self.supplier_invoice_date,
                    "movement": "receipt",
                }
            )
        return rows

    def first_event_movements(self):
        """Expense of the first event «received» of the purchase document: once, by VAT rate, with the dimensions
        of the receipt it covers. An adjustment and a document without a purchase document do not cover it."""
        if self.operation_kind != "invoice" or not (self.purchase_document_type and self.purchase_document):
            return []
        events = frappe.db.sql(
            """select vat_rate, contract, event_kind, counterparty, event_date from `tabVAT First Event`
               where organization = %s and direction = 'received' and movement = 'receipt'
                 and event_document_type = %s and event_document = %s order by creation, name""",
            (self.organization, self.purchase_document_type, self.purchase_document),
            as_dict=True,
        )
        if not events:
            # nothing was received by the document: there is no first event to cover
            return []
        totals = {}
        for row in self.get("items") or []:
            total = totals.setdefault(row.vat_rate, [0.0, 0.0])
            total[0] += flt(row.base)
            total[1] += flt(row.vat_amount)
        rows = []
        for rate, (base, vat) in totals.items():
            event = next((e for e in events if e.vat_rate == rate), events[0])
            rows.append(
                {
                    "organization": self.organization,
                    "direction": "received",
                    "counterparty": event.counterparty or self.counterparty,
                    "contract": event.contract,
                    "event_document_type": self.purchase_document_type,
                    "event_document": self.purchase_document,
                    "vat_rate": rate,
                    "event_kind": event.event_kind,
                    "base": -flt(base, 2),
                    "vat_amount": -flt(vat, 2),
                    "event_date": event.event_date,
                    "movement": "expense",
                }
            )
        return rows

    def check_organization_is_vat_payer(self):
        from beeone_app.money.doctype.cash_payment.cash_payment_form import is_vat_payer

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
        if self.is_import():
            # the customs declaration is the base of the credit; there is no ERPN registration (docs, «Види операцій»)
            return
        if not (self.erpn_reg_number and self.erpn_reg_date):
            frappe.throw(_("Податковий кредит можливий лише за ПН, зареєстрованою в ЄРПН"))
        # документ з 1С: дати як у 1С (ПН зареєстрована раніше дати складання — помилка введення, яку 1С пропустила)
        if self.supplier_invoice_date and getdate(self.erpn_reg_date) < getdate(self.supplier_invoice_date) \
                and not frappe.flags.get("in_migration_utp"):
            frappe.throw(_("Дата реєстрації в ЄРПН не може бути раніше дати складання ПН"))
        if self.posting_date and getdate(self.posting_date) < getdate(self.erpn_reg_date):
            frappe.throw(_("Дата обліку не може бути раніше дати реєстрації в ЄРПН"))

    def check_supplier_tin(self):
        if self.is_import() or not self.counterparty:
            return
        if not frappe.db.get_value("Counterparty", self.counterparty, "itn"):
            frappe.throw(_("У постачальника „{0}“ немає ІПН платника ПДВ").format(self.counterparty))

    def check_supplier_invoice_unique(self):
        if self.is_import():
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
        if duplicate and not _history():
            frappe.throw(
                _("ПН постачальника {0} від {1} уже зареєстрована").format(
                    self.supplier_invoice_number, self.supplier_invoice_date
                )
            )

    def fill_credit_share(self):
        """T-3040: the share of the credit «pro_rata» not entered by hand is the share of the taxable operations of the previous
        year (ПКУ ст. 199.2), else of the first reporting period (199.3); see vat/pro_rata.py."""
        if self.credit_kind != "pro_rata" or flt(self.get("credit_share")) or not self.organization:
            return
        day = self.get("credit_period") or self.get("erpn_reg_date") or self.get("supplier_invoice_date")
        if not day:
            return
        from beeone_app.vat.pro_rata import credit_share

        share, article = credit_share(self.organization, day)
        if share is not None:
            self.credit_share = share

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
            if self.is_import():
                # the VAT is the amount of the declaration (it can be corrected by hand there): checked in check_import
                continue
            if abs(flt(row.vat_amount) - round(flt(row.base) * flt(rate) / 100, 2)) > tolerance + 1e-9 and not _history():
                frappe.throw(_("ПДВ у рядку {0} не відповідає базі та ставці").format(row.idx))

    def check_first_event_not_covered(self):
        """The first event «received» of the purchase document must have an uncovered rest (register balance)."""
        if self.operation_kind != "invoice" or not (self.purchase_document_type and self.purchase_document):
            return
        rest, found = frappe.db.sql(
            """select coalesce(sum(vat_amount), 0), count(*)
               from `tabVAT First Event`
               where organization = %s and direction = 'received'
                 and event_document_type = %s and event_document = %s""",
            (self.organization, self.purchase_document_type, self.purchase_document),
        )[0]
        # the expense is stored with a minus sign; a document without any first event has nothing to be covered
        if found and flt(rest) <= 0 and not _history():
            frappe.throw(_("За документом „{0}“ вже отримано ПН на всю суму").format(self.purchase_document))

    def tax_period_start(self):
        """A2: the tax period of the credit is the chosen credit period, else the month of `erpn_reg_date`, not of the
        invoice date."""
        if self.get("credit_period"):
            return get_first_day(self.credit_period)
        return get_first_day(self.erpn_reg_date)

    def credit_deadline(self):
        """A2: the last day of the right to the credit (ПКУ ст. 198.6): the date of the tax invoice (`supplier_invoice_date`,
        of an import — the date of the customs declaration) + the Tax Parameter `credit_period_days` valid on that date
        (of the organization, else the common one; not hard-coded); None when the parameter is not set."""
        from beeone_app.company.tax_parameters import tax_parameter

        start = self.get("supplier_invoice_date") or self.get("erpn_reg_date")
        if not start:
            return None
        days = tax_parameter("credit_period_days", self.organization, getdate(start))
        return add_days(getdate(start), int(flt(days))) if days else None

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


def declaration_amounts(declaration):
    """The base (customs value + duty + excise) and the VAT (`vat_total`) of a Customs Import Declaration."""
    rows = declaration_rows(declaration)
    return sum(base for _rate, base, _vat in rows), sum(vat for _rate, _base, vat in rows)


def declaration_rows(declaration):
    """(vat_rate, base, vat) per VAT rate of the declaration goods: base = Σ (customs_value + duty_amount + excise_amount),
    ПКУ ст. 190.1 (T-2821)."""
    totals = {}
    for row in frappe.get_all(
        "Customs Import Declaration Item",
        filters={"parent": declaration, "parenttype": CUSTOMS_DECLARATION},
        fields=["vat_rate", "customs_value", "duty_amount", "excise_amount", "vat_amount"],
        order_by="idx",
    ):
        total = totals.setdefault(row.vat_rate, [0.0, 0.0])
        total[0] += flt(row.customs_value) + flt(row.duty_amount) + flt(row.excise_amount)
        total[1] += flt(row.vat_amount)
    return [(rate, flt(base, 2), flt(vat, 2)) for rate, (base, vat) in totals.items()]


@frappe.whitelist()
def make_from_customs_declaration(source_name):
    """Введення на підставі «Митна декларація (імпорт)»: номер і дата МД, митниця, база = митна вартість + мито,
    ПДВ = `vat_total`; документ розрахунків — митна декларація. Returns the unsaved document."""
    declaration = frappe.get_doc(CUSTOMS_DECLARATION, source_name)
    declaration.check_permission("read")
    if declaration.docstatus != 1:
        frappe.throw(_("Митна декларація „{0}“ не проведена").format(source_name))
    doc = frappe.new_doc(DOCTYPE)
    doc.update(
        {
            "operation_kind": INCOMING_OPERATION_IMPORT,
            "organization": declaration.organization,
            "counterparty": declaration.customs,
            "contract": declaration.customs_contract,
            "purchase_document_type": CUSTOMS_DECLARATION,
            "purchase_document": declaration.name,
            "posting_date": declaration.posting_date,
            "credit_kind": "full",
            "currency": "UAH",
            "exchange_rate": 1,
        }
    )
    doc.fill_from_declaration()
    for rate, base, vat in declaration_rows(declaration.name):
        doc.append(
            "items",
            {
                "item_description": _("Імпорт за митною декларацією {0}").format(declaration.declaration_number),
                "vat_rate": rate,
                "base": base,
                "vat_amount": vat,
            },
        )
    return doc


def _history():
    """The incoming invoices of the 1С history (migration beeone_app.migration.utp): registered and declared in 1С as they
    are, so the checks of a new incoming invoice do not apply to them."""
    return bool(frappe.flags.get("in_migration_utp"))
