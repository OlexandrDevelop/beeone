# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the periodic information register Tax Parameter (ZVT-004).

Single source of truth: docs/звітність/регістр-параметри-податків.md.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

from beeone_app.tax_reporting import enums

MIN_DATE = "2000-01-01"
# ep1_rate / ep2_rate: the rate of groups 1-2 is set by the local council (PKU art. 293.2), so it depends on the organization
ORG_OVERRIDE_PARAMETERS = ("deadline_days", "pn_register_days", "ssc_rate", "ep1_rate", "ep2_rate")
PERCENT_PARAMETERS = (
    "ssc_rate",
    "pit_rate",
    "military_levy_rate",
    "pit_dividend_rate",
    "pit_dividend_rate_other",
    "military_levy_ep12_share",
    "military_levy_ep3_rate",
    "psp_share",
    "profit_tax_rate",
    "ep1_rate",
    "ep2_rate",
    "ep3_rate_no_vat",
    "ep3_rate_vat",
    "penalty_rate_tier1",
    "penalty_rate_tier2",
    "penalty_rate_tier3",
    "penalty_rate_tier4",
    "penalty_rate_tier5",
)
SEED_DATE = "2026-01-01"
# PKU art. 167.5.2 and 167.5.4; docs/звітність/регістр-параметри-податків.md (Початкові значення на 2026 рік)
DIVIDEND_SEED_VALUES = {"pit_dividend_rate": 5, "pit_dividend_rate_other": 9}
DAY_PARAMETERS = (
    "pn_register_days",
    "credit_period_days",
    "deadline_days",
    "penalty_days_tier1",
    "penalty_days_tier2",
    "penalty_days_tier3",
    "penalty_days_tier4",
)
# PKU art. 120-1 scale of the estimated penalty for a late registration of a tax invoice / adjustment calculation
# (docs/пдв/формування-пн.md), T-3028: art. 120-1.1 - up to 15 days 2 %, 16-30 - 5 %, 31-60 - 10 %, 61-365 - 20 % of the
# VAT amount; art. 120-1.2 - 50 % when not registered within 365 days. The upper day limits and the rate of every tier are
# Tax Parameter records, so the scale changes without a code change.
PENALTY_SEED_VALUES = {
    "penalty_days_tier1": 15,
    "penalty_days_tier2": 30,
    "penalty_days_tier3": 60,
    "penalty_days_tier4": 365,
    "penalty_rate_tier1": 2,
    "penalty_rate_tier2": 5,
    "penalty_rate_tier3": 10,
    "penalty_rate_tier4": 20,
    "penalty_rate_tier5": 50,
}
# the superseded scale 10/20/30/40 (T-2355): a seeded record of it with this comment is corrected by the seed
PENALTY_OLD_VALUES = {
    "penalty_rate_tier1": 10,
    "penalty_rate_tier2": 20,
    "penalty_rate_tier3": 30,
    "penalty_rate_tier4": 40,
}
PENALTY_OLD_COMMENT = "ПКУ ст. 120-1 (шкала штрафу за прострочення реєстрації ПН)"
PENALTY_COMMENT = "ПКУ ст. 120-1.1 і 120-1.2 (шкала штрафу за прострочення реєстрації ПН / РК)"
PENALTY_LABELS = {
    "penalty_days_tier1": "Штраф за прострочення ПН: межа 1-го рівня (днів)",
    "penalty_days_tier2": "Штраф за прострочення ПН: межа 2-го рівня (днів)",
    "penalty_days_tier3": "Штраф за прострочення ПН: межа 3-го рівня (днів)",
    "penalty_rate_tier1": "Штраф за прострочення ПН: ставка 1-го рівня",
    "penalty_rate_tier2": "Штраф за прострочення ПН: ставка 2-го рівня",
    "penalty_rate_tier3": "Штраф за прострочення ПН: ставка 3-го рівня",
    "penalty_days_tier4": "Штраф за прострочення ПН: межа 4-го рівня (днів)",
    "penalty_rate_tier4": "Штраф за прострочення ПН: ставка 4-го рівня",
    "penalty_rate_tier5": "Штраф за прострочення ПН: ставка понад межу 4-го рівня (ст. 120-1.2)",
}


def ensure_register():
    """Ensure the platform Register document exists and is up to date for Tax Parameter."""
    if not hasattr(frappe, "db") or not frappe.db:
        return
    if not frappe.db.exists("DocType", "Register"):
        return

    fields = [
        {"doctype": "Register Field", "fieldname": "parameter", "role": "Dimension"},
        {"doctype": "Register Field", "fieldname": "organization", "role": "Dimension", "restrict_rows": 1},
        {"doctype": "Register Field", "fieldname": "value", "role": "Resource"},
        {"doctype": "Register Field", "fieldname": "comment", "role": "Attribute"},
    ]

    if not frappe.db.exists("Register", "Tax Parameter"):
        reg = frappe.get_doc({
            "doctype": "Register",
            "register_doctype": "Tax Parameter",
            "register_kind": "Information: Periodic",
            "date_field": "valid_from",
            "registrar_field": None,
            "totals": "None",
            "fields": fields,
        })
        reg.flags.ignore_validate = True
        reg.insert(ignore_permissions=True)
    else:
        reg = frappe.get_doc("Register", "Tax Parameter")
        reg.register_kind = "Information: Periodic"
        reg.date_field = "valid_from"
        reg.registrar_field = None
        reg.totals = "None"
        reg.set("fields", fields)
        reg.flags.ignore_validate = True
        reg.save(ignore_permissions=True)

    try:
        from frappe.beeone.registers.indexes import ensure_register_indexes
        ensure_register_indexes(reg)
    except Exception:
        pass
    _clear_register_cache()
    seed_dividend_parameters()
    seed_penalty_parameters()


def extend_parameter_options(meta):
    """Add the penalty scale identifiers to the Select options of `parameter` (idempotent)."""
    field = meta.get_field("parameter")
    if not field:
        return
    options = (field.options or "").split("\n")
    missing = [p for p in PENALTY_SEED_VALUES if p not in options]
    if missing:
        field.options = "\n".join(options + missing)


def seed_penalty_parameters():
    """Create the PKU art. 120-1 penalty scale of 2026; idempotent, never overwrites a record changed by the user.
    A record of the superseded scale 10/20/30/40 with the seed comment is corrected to the current one (T-3028)."""
    if not hasattr(frappe, "db") or not frappe.db or not frappe.db.exists("DocType", "Tax Parameter"):
        return
    extend_parameter_options(frappe.get_meta("Tax Parameter"))
    for parameter, value in PENALTY_SEED_VALUES.items():
        filters = {"parameter": parameter, "valid_from": SEED_DATE, "organization": ["is", "not set"]}
        existing = frappe.db.get_value("Tax Parameter", filters, ["name", "value", "comment"], as_dict=True)
        if existing:
            if parameter in PENALTY_OLD_VALUES and existing.comment == PENALTY_OLD_COMMENT and flt(existing.value) == PENALTY_OLD_VALUES[parameter]:
                frappe.db.set_value("Tax Parameter", existing.name, {"value": value, "comment": PENALTY_COMMENT})
                _clear_register_cache()
            continue
        frappe.get_doc(
            {
                "doctype": "Tax Parameter",
                "parameter": parameter,
                "valid_from": SEED_DATE,
                "value": value,
                "comment": PENALTY_COMMENT,
            }
        ).insert(ignore_permissions=True)


def seed_dividend_parameters():
    """Create the dividend PIT rates of 2026; idempotent, never overwrites a record of the date."""
    if not hasattr(frappe, "db") or not frappe.db or not frappe.db.exists("DocType", "Tax Parameter"):
        return
    for parameter, value in DIVIDEND_SEED_VALUES.items():
        if frappe.db.exists(
            "Tax Parameter",
            {"parameter": parameter, "valid_from": SEED_DATE, "organization": ["is", "not set"]},
        ):
            continue
        frappe.get_doc(
            {"doctype": "Tax Parameter", "parameter": parameter, "valid_from": SEED_DATE, "value": value}
        ).insert(ignore_permissions=True)


def _clear_register_cache():
    try:
        from frappe.beeone.registers.meta import clear_cache
        clear_cache()
    except Exception:
        pass


def after_doctype_insert():
    ensure_register()


def on_doctype_update():
    ensure_register()


class TaxParameter(Document):
    def load_from_db(self):
        if not self.flags.ignore_permissions and frappe.session.user != "Administrator":
            if not frappe.has_permission(self.doctype, "read", doc=self):
                frappe.throw(_("No permission to read {0}").format(self.name), frappe.PermissionError)
        return super().load_from_db()

    def on_doctype_update(self):
        ensure_register()

    def validate(self):
        extend_parameter_options(self.meta)
        self.validate_mandatory()
        self.validate_valid_from()
        self.validate_organization()
        self.validate_value_range()
        self.validate_unique()

    def _parameter_label(self):
        try:
            return enums.label("tax_parameter", self.parameter)
        except KeyError:
            return PENALTY_LABELS.get(self.parameter, self.parameter)

    def validate_mandatory(self):
        if not self.parameter:
            frappe.throw(_("Не заповнено поле „Параметр“"), frappe.ValidationError)
        if not self.valid_from:
            frappe.throw(_("Не заповнено поле „Діє з“"), frappe.ValidationError)
        if self.value is None or self.value == "":
            frappe.throw(_("Не заповнено поле „Значення“"), frappe.ValidationError)

    def validate_valid_from(self):
        if getdate(self.valid_from) < getdate(MIN_DATE):
            frappe.throw(_("Дата початку дії не може бути раніше 01.01.2000"), frappe.ValidationError)

    def validate_organization(self):
        if self.organization and self.parameter not in ORG_OVERRIDE_PARAMETERS:
            frappe.throw(
                _("Для параметра „{0}“ перевизначення для організації заборонене").format(self._parameter_label()),
                frappe.ValidationError,
            )

    def validate_value_range(self):
        if self.parameter not in enums.ids("tax_parameter") and self.parameter not in PENALTY_SEED_VALUES:
            return  # unknown identifiers are rejected by the Select check
        value = flt(self.value)
        if self.parameter in PERCENT_PARAMETERS:
            ok = 0 <= value <= 100
        elif self.parameter in DAY_PARAMETERS:
            ok = value == int(value) and 0 <= value <= 366
        else:
            ok = value >= 0
        if not ok:
            frappe.throw(
                _("Значення параметра „{0}“ поза допустимими межами").format(self._parameter_label()),
                frappe.ValidationError,
            )

    def validate_unique(self):
        filters = {"valid_from": getdate(self.valid_from), "parameter": self.parameter}
        filters["organization"] = self.organization if self.organization else ["is", "not set"]
        if not self.is_new():
            filters["name"] = ["!=", self.name]
        if frappe.db.exists("Tax Parameter", filters):
            frappe.throw(
                _("Для параметра „{0}“ на {1} значення вже задано").format(
                    self._parameter_label(), getdate(self.valid_from).strftime("%d.%m.%Y")
                ),
                frappe.ValidationError,
            )

    def on_update(self):
        _clear_register_cache()

    def on_trash(self):
        _clear_register_cache()
