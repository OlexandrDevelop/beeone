# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Controller for the Report Kind catalog (ZVT-002).

Single source of truth:
- docs/звітність/види-звітів.md
- docs/звітність/перерахування.md
"""

try:
    import frappe
    from frappe import _
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg

from hivefirm.core.catalog import HiveFirmCatalog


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
            if not self.form_code or not str(self.form_code).strip():
                missing.append("form_code")
            if not self.form_sub or not str(self.form_sub).strip():
                missing.append("form_sub")
            if not self.form_version or not str(self.form_version).strip():
                missing.append("form_version")
            if not self.xsd_name or not str(self.xsd_name).strip():
                missing.append("xsd_name")
            if self.deadline_days is None or str(self.deadline_days).strip() == "":
                missing.append("deadline_days")
            if missing:
                frappe.throw(
                    _("Для звітів, що подаються до ДПС, обов'язкові реквізити: {0}").format(", ".join(missing)),
                    frappe.ValidationError,
                    title=_("Report Kind"),
                )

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
                    _("Дублювання умови застосування: regime={0}, vat_payer={1}, has_employees={2}").format(*key),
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
