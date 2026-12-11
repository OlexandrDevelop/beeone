# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Individual catalog (ZAR-002).

Name, birth date and gender checks are ZAR-003; tax id, refusal, counterparty and
deletion mark are ZAR-004.
"""

import datetime

import re

import frappe
from frappe import _
from frappe.model.naming import getseries
from frappe.utils import getdate, nowdate

from beeone_app.core.catalog import BeeOneCatalog


NAME_RE = re.compile(r"^(?:[^\W\d_]|['’ʼ`\-]|\s)+$")

PASSPORT_SERIES_RE = re.compile(r"^[А-ЯІЇЄҐа-яіїєґ]{2}$")
PASSPORT_NUMBER_RE = re.compile(r"^[0-9]{6}$")
ID_CARD_NUMBER_RE = re.compile(r"^[0-9]{9}$")


TAX_ID_WEIGHTS = (-1, 5, 7, 9, 4, 6, 10, 5, 7)
TAX_ID_EPOCH = datetime.date(1899, 12, 31)


def tax_id_format_error(code):
    """Return the docs message for a malformed or wrongly checksummed RNOKPP, else None."""
    code = (code or "").strip()
    if not (code.isascii() and code.isdigit() and len(code) == 10):
        return "РНОКПП має містити 10 цифр"
    total = sum(int(d) * w for d, w in zip(code, TAX_ID_WEIGHTS))
    if (total % 11) % 10 != int(code[9]):
        return "Невірна контрольна цифра РНОКПП"
    return None


def tax_id_birth_date_and_gender(code):
    """Decode (birth date, gender) from a valid RNOKPP; (None, None) when it is invalid."""
    if tax_id_format_error(code):
        return None, None
    code = code.strip()
    try:
        born = TAX_ID_EPOCH + datetime.timedelta(days=int(code[:5]))
    except OverflowError:
        born = None
    return born, "male" if int(code[8]) % 2 else "female"


def default_document_kind(row_index):
    """Kind of a new documents row: passport book first, ID card for the following ones."""
    return "passport_book" if row_index <= 1 else "id_card"


def document_format_ok(kind, series, number):
    """Check series/number format by document kind (foreign passport and other: no format)."""
    series = (series or "").strip()
    number = (number or "").strip()
    if kind == "passport_book":
        return bool(PASSPORT_SERIES_RE.match(series) and PASSPORT_NUMBER_RE.match(number))
    if kind == "id_card":
        return bool(ID_CARD_NUMBER_RE.match(number))
    return True


def compose_full_name(*parts):
    return " ".join(p.strip() for p in parts if p and p.strip())


class Individual(BeeOneCatalog):
    """Individual (person) directory entry."""

    def autoname(self):
        self.code = getseries("INDIVIDUAL", 9)
        self.name = self.code

    def validate(self):
        super().validate()
        from beeone_app.payroll.insurance import validate_disability

        validate_disability(self)
        from beeone_app.payroll.sick_insurance import validate_individual

        validate_individual(self)
        from beeone_app.payroll.calc.pit import validate_psp_applications

        validate_psp_applications(self)
        self._check_required()
        self._normalize_documents()
        self._check_tax_id()
        self._check_documents()
        self._check_name_symbols()
        self.full_name = compose_full_name(self.last_name, self.first_name, self.middle_name)
        self._check_birth_date()
        self._warn_duplicate()
        self._check_counterparty()
        self._check_deletion_mark()
        self._check_personal_card()

    def _check_required(self):
        for field, message in (
            ("last_name", "Не заповнено прізвище"),
            ("first_name", "Не заповнено ім'я"),
            ("gender", "Не заповнено стать"),
        ):
            if not (self.get(field) or "").strip():
                frappe.throw(_(message))

    def _normalize_documents(self):
        for index, row in enumerate(self.get("documents") or [], start=1):
            row.idx = index
            if not row.get("kind"):
                row.kind = default_document_kind(index)
            if row.kind != "passport_book":
                row.series = None
            else:
                row.series = (row.get("series") or "").strip() or None
            row.number = (row.get("number") or "").strip()

    def _check_documents(self):
        rows = self.get("documents") or []
        today = getdate(nowdate())
        seen = set()
        for row in rows:
            if row.kind == "passport_book" and not row.series:
                frappe.throw(
                    _("Не заповнено серію в рядку {0}").format(row.idx), exc=frappe.MandatoryError
                )
            if not row.number:
                frappe.throw(
                    _("Не заповнено номер в рядку {0}").format(row.idx), exc=frappe.MandatoryError
                )
            if not document_format_ok(row.kind, row.series, row.number):
                frappe.throw(_("Невірний формат документа в рядку {0}").format(row.idx))
            if row.get("issued_date") and getdate(row.issued_date) > today:
                frappe.throw(_("Дата видачі документа в рядку {0} пізніше за поточну").format(row.idx))
            if (row.get("issued_date") and row.get("valid_until")
                    and getdate(row.valid_until) < getdate(row.issued_date)):
                frappe.throw(_("Строк дії документа раніше за дату видачі"))
            key = (row.kind, row.series or "", row.number)
            if key in seen:
                frappe.throw(_("Документ уже належить особі „{0}“").format(self.full_name or self.name))
            seen.add(key)
            owner = frappe.db.sql(
                """select p.full_name from `tabIndividual Document` d
                join `tabIndividual` p on p.name = d.parent
                where d.parenttype = 'Individual' and d.kind = %s and coalesce(d.series, '') = %s
                and d.number = %s and d.parent != %s limit 1""",
                (row.kind, row.series or "", row.number, self.name or ""),
            )
            if owner:
                frappe.throw(_("Документ уже належить особі „{0}“").format(owner[0][0]))

    def _check_tax_id(self):
        if self.tax_id_refusal:
            self.tax_id = None
            if not any((r.get("series") or "").strip() and (r.get("number") or "").strip()
                       for r in self.get("documents") or []):
                frappe.throw(_("Для відмови від РНОКПП вкажіть паспорт"))
            return
        code = (self.tax_id or "").strip()
        if not code:
            frappe.throw(_("Не заповнено РНОКПП"))
        error = tax_id_format_error(code)
        if error:
            frappe.throw(_(error))
        self.tax_id = code
        owner = frappe.db.get_value(
            "Individual",
            {"tax_id": code, "deletion_mark": 0, "name": ("!=", self.name or "")},
            "full_name",
        )
        if owner is not None:
            frappe.throw(_("РНОКПП {0} належить фізичній особі „{1}“").format(code, owner))

    def _check_counterparty(self):
        # The choice filter excludes counterparties of other persons for search, but the
        # server-side check overrides its `name` condition, so the link is checked here.
        if not self.counterparty:
            return
        if frappe.db.exists("Individual", {"counterparty": self.counterparty, "name": ("!=", self.name or "")}):
            frappe.throw(_("Контрагент „{0}“ не є фізичною особою").format(self.counterparty))

    def _check_personal_card(self):
        """T-2595: the data of the personal card П-2 (фізичні-особи.md): the experience before the hire, the years."""
        months, days = int(self.prior_experience_months or 0), int(self.prior_experience_days or 0)
        if int(self.prior_experience_years or 0) < 0 or not 0 <= months <= 11 or not 0 <= days <= 30:
            frappe.throw(_("Стаж до прийняття: місяців 0–11, днів 0–30"))
        if self.last_dismissal_date and getdate(self.last_dismissal_date) > getdate(nowdate()):
            frappe.throw(_("Дата звільнення з останнього місця роботи пізніше за поточну"))
        this_year = getdate(nowdate()).year
        for row in list(self.get("education") or []) + list(self.get("family") or []):
            year = row.get("graduation_year") if row.doctype == "Individual Education" else row.get("birth_year")
            if year and not 1900 <= int(year) <= this_year:
                frappe.throw(_("Рядок {0}: рік має бути між 1900 і {1}").format(row.idx, this_year))

    def _check_deletion_mark(self):
        if not self.deletion_mark or not (self.is_new() or self.has_value_changed("deletion_mark")):
            return
        if frappe.db.exists("Employee", {"individual": self.name, "state": "working"}):
            frappe.throw(_("Фізична особа має діючих співробітників"))

    @frappe.whitelist()
    def create_counterparty(self):
        """Create an individual-type counterparty with the same RNOKPP and full name and link it."""
        counterparty = frappe.get_doc({
            "doctype": "Counterparty",
            "counterparty_name": self.full_name,
            "full_name": self.full_name,
            "counterparty_kind": "individual",
            "edrpou": self.tax_id,
            "is_customer": 1,  # a counterparty created outside the Customers / Suppliers lists is a customer
        }).insert()
        self.counterparty = counterparty.name
        if not self.is_new():
            self.db_set("counterparty", counterparty.name)
        return counterparty.name

    def _check_name_symbols(self):
        for field in ("last_name", "first_name", "middle_name"):
            value = (self.get(field) or "").strip()
            if value and not NAME_RE.match(value):
                frappe.throw(_("ПІБ містить недопустимі символи"))

    def _check_birth_date(self):
        if not self.birth_date:
            return
        today = getdate(nowdate())
        born = getdate(self.birth_date)
        if born > today:
            frappe.throw(_("Дата народження пізніше за поточну"))
        age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
        if age < 14:
            frappe.throw(_("Вік особи менший за 14 років"))
        if age < 16:
            frappe.msgprint(_("Особі менше 16 років"), indicator="orange")

    def _warn_duplicate(self):
        if not self.birth_date:
            return
        exists = frappe.db.exists(
            "Individual",
            {"full_name": self.full_name, "birth_date": self.birth_date, "name": ("!=", self.name or "")},
        )
        if exists:
            frappe.msgprint(
                _("Фізична особа „{0}“ з такою датою народження вже існує").format(self.full_name),
                indicator="orange",
            )

    def set(self, key, value, as_value=False):
        # frappe.copy_doc copies no_copy fields and marks the copy with __islocal;
        # a copied person gets a new code (docs: «при копіюванні — новий»).
        super().set(key, value, as_value=as_value)
        if key == "__islocal" and value:
            super().set("code", None)
