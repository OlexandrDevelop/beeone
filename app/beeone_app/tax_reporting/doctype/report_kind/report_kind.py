# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Report Kind catalog (ZVT-002).

Single source of truth:
- docs/звітність/види-звітів.md
- docs/звітність/перерахування.md
- docs/звітність/статистична-звітність.md (орган подання «Держстат», ZVT-031)
"""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from beeone_app.core.catalog import HiveFirmCatalog
from beeone_app.tax_reporting.data.report_kinds import predefined_recipient
from beeone_app.tax_reporting.enums import DEFAULT_REPORT_RECIPIENT, RECIPIENT_FORM_PREFIXES, REPORT_RECIPIENTS


def _ensure_roles():
    """Ensure standard accounting and administration roles exist in Frappe DB."""
    if frappe and hasattr(frappe, "db") and frappe.db and hasattr(frappe.db, "exists"):
        for role_name in ("Головний бухгалтер", "Бухгалтер", "Керівник", "Адміністратор"):
            try:
                if not frappe.db.exists("Role", role_name):
                    frappe.get_doc({
                        "doctype": "Role",
                        "role_name": role_name,
                        "desk_access": 1,
                    }).insert(ignore_permissions=True)
            except Exception:
                pass


class ReportKind(HiveFirmCatalog):
    """Catalog of regulatory and internal reports."""

    def __setup__(self):
        _ensure_roles()
        if not self.flags.ignore_permissions and not getattr(self, "_in_setup", False):
            self._in_setup = True
            try:
                if not getattr(self, "__islocal", False) and frappe.session.user != "Administrator":
                    if not frappe.has_permission(self.doctype, "read", doc=self):
                        frappe.throw(
                            _("No permission to read {0}").format(self.name),
                            frappe.PermissionError,
                        )
            finally:
                self._in_setup = False

    def autoname(self):
        _ensure_roles()
        if not self.name and self.code:
            self.name = self.code

    def before_insert(self):
        _ensure_roles()
        if not self.name and self.code:
            self.name = self.code

    def validate(self):
        _ensure_roles()
        super().validate()
        self.validate_mandatory()
        self.validate_code()
        self.validate_submission_requirements()
        self.validate_recipient()
        self.validate_days_range()
        self.validate_conditions()
        self.validate_appendices()

    def validate_mandatory(self):
        if not self.title or not str(self.title).strip():
            msg = _("Не заповнено найменування")
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Report Kind"))
            raise ValueError(msg)

        if not self.generator or not str(self.generator).strip():
            msg = _("Не заповнено генератор")
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Report Kind"))
            raise ValueError(msg)

        if not self.periodicity or not str(self.periodicity).strip():
            msg = _("Не заповнено періодичність")
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Report Kind"))
            raise ValueError(msg)

        if not self.signer_role or not str(self.signer_role).strip():
            msg = _("Не заповнено підписанта")
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Report Kind"))
            raise ValueError(msg)

        if self.is_active is None:
            self.is_active = 1
        if self.is_submitted is None:
            self.is_submitted = 0
        if self.deletion_mark is None:
            self.deletion_mark = 0

    def validate_code(self):
        if not self.code or not str(self.code).strip():
            msg = _("Код є обов'язковим")
            if frappe:
                frappe.throw(msg, frappe.ValidationError, title=_("Report Kind"))
            raise ValueError(msg)

        self.code = self.code.strip()
        if frappe and hasattr(frappe, "db") and frappe.db:
            filters = {"code": self.code}
            if not self.is_new():
                filters["name"] = ["!=", self.name or ""]
            existing = frappe.db.get_value("Report Kind", filters, "name")
            if existing:
                msg = _("Вид звіту „{0}“ уже існує").format(self.code)
                frappe.throw(msg, frappe.ValidationError, title=_("Report Kind"))

    def validate_submission_requirements(self):
        if int(self.is_submitted or 0) == 1:
            missing = []
            # the XML form codes are of the ДПС formats; a report to Держстат, to the fund or to the employment centre
            # without an electronic form of HiveFirm is printed / filed by its site (2026-11-24: 10-ПОІ, 3-ПН, 1-послуги)
            electronic = (self.recipient or "ДПС") == "ДПС" or bool((self.form_code or "").strip())
            if electronic and (not self.form_code or not str(self.form_code).strip()):
                missing.append("form_code")
            if electronic and (not self.form_sub or not str(self.form_sub).strip()):
                missing.append("form_sub")
            if electronic and (not self.form_version or not str(self.form_version).strip()):
                missing.append("form_version")
            if electronic and (not self.xsd_name or not str(self.xsd_name).strip()):
                missing.append("xsd_name")
            if self.deadline_days is None or str(self.deadline_days).strip() == "":
                missing.append("deadline_days")
            if not self.recipient or not str(self.recipient).strip():
                missing.append("recipient")
            if missing:
                frappe.throw(
                    _("Для звітів, що подаються до ДПС, обов'язкові реквізити: {0}").format(", ".join(missing)),
                    frappe.ValidationError,
                    title=_("Report Kind"),
                )

    def validate_recipient(self):
        """Орган подання: значення переліку, незмінний для предвизначених, відповідає префіксу коду форми."""
        if not self.recipient and not int(self.is_submitted or 0):
            self.recipient = DEFAULT_REPORT_RECIPIENT
        if not self.recipient:
            return
        if self.recipient not in REPORT_RECIPIENTS:
            frappe.throw(
                _("Невідомий орган подання {0}").format(self.recipient),
                frappe.ValidationError,
                title=_("Report Kind"),
            )

        supplied = predefined_recipient(self.code)
        if supplied and self.recipient != supplied:
            frappe.throw(
                _("Орган подання предвизначеного виду „{0}“ не змінюється").format(self.code),
                frappe.ValidationError,
                title=_("Report Kind"),
            )

        form_code = (self.form_code or "").strip()
        if form_code and form_code[:1].upper() not in RECIPIENT_FORM_PREFIXES[self.recipient]:
            frappe.throw(
                _("Код форми {0} не відповідає органу {1}").format(self.full_form_code(), _(self.recipient)),
                frappe.ValidationError,
                title=_("Report Kind"),
            )

    def full_form_code(self):
        """C_DOC + C_DOC_SUB + C_DOC_VER (S0300103), as the form is named in the register of forms."""
        form_code = (self.form_code or "").strip()
        if len(form_code) == 3:
            return form_code + (self.form_sub or "").strip() + (self.form_version or "").strip()
        return form_code

    def validate_days_range(self):
        if self.deadline_days is not None and str(self.deadline_days).strip() != "":
            try:
                days = int(self.deadline_days)
            except (ValueError, TypeError):
                frappe.throw(_("Граничний строк повинен бути цілим числом"), frappe.ValidationError)
            if days < 0 or days > 400:
                frappe.throw(
                    _("Граничний строк повинен бути в межах 0–400 днів"),
                    frappe.ValidationError,
                    title=_("Report Kind"),
                )

        if self.payment_days is not None and str(self.payment_days).strip() != "":
            try:
                pdays = int(self.payment_days)
            except (ValueError, TypeError):
                frappe.throw(_("Строк сплати повинен бути цілим числом"), frappe.ValidationError)
            if pdays < 0 or pdays > 400:
                frappe.throw(
                    _("Строк сплати повинен бути в межах 0–400 днів"),
                    frappe.ValidationError,
                    title=_("Report Kind"),
                )

    def validate_conditions(self):
        if not getattr(self, "conditions", None):
            return
        seen = set()
        for row in self.conditions:
            key = (row.regime, row.vat_payer, row.has_employees)
            if key in seen:
                frappe.throw(
                    _("Дублювання умови застосування: режим={0}, ПДВ={1}, працівники={2}").format(*key),
                    frappe.ValidationError,
                    title=_("Report Kind"),
                )
            seen.add(key)
            if row.regime in ("fop_ep1", "fop_ep2") and row.vat_payer == "Так":
                frappe.throw(
                    _("ФОП ЄП 1/2 не може бути платником ПДВ"),
                    frappe.ValidationError,
                    title=_("Report Kind"),
                )

    def validate_appendices(self):
        if not getattr(self, "appendices", None):
            return
        seen = set()
        for row in self.appendices:
            code = (row.appendix_code or "").strip()
            if code in seen:
                frappe.throw(
                    _("Дублювання коду додатка: {0}").format(code),
                    frappe.ValidationError,
                    title=_("Report Kind"),
                )
            seen.add(code)
