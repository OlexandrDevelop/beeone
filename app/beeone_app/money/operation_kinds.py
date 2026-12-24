"""Extra operation kinds of the money receipts (Cash Receipt, Bank Receipt) registered by a client application.

A client application (an app installed on one site only) adds a kind through the hook `money_operation_kinds`: a list of
dotted paths of functions without arguments, each returns a list of dicts

    {"doctype": "Cash Receipt", "value": "profit_from_object", "label": "…", "base": "other",
     "defaults": {"cash_flow_item": <name>, "income_expense_item": <name>, "reflect_in_management": 1, …}}

`defaults` may be a callable returning the dict: it is called when the kind is chosen, so the catalog items are looked up
at that moment (and a missing item is skipped, not an error).

The extra kind behaves EXACTLY as its base kind: the visibility and the checks of the fields, the registers, the ledger
entries, the reports, the print form. The code that decides by the kind works with `base_kind()`; the extra kind only
differs by the stored value (the list shows it) and by the defaults put into the document when the kind is chosen.

The Select options and the `depends_on` of the fields are extended by Property Setters (`sync_meta`, after every migrate);
a site without a registration has no Property Setter and the standard options.
"""

import json
import re

import frappe

HOOK = "money_operation_kinds"
DOCTYPES = ("Cash Receipt", "Bank Receipt")
# the properties of a field that name the kind of the document (the form shows or requires the field by the kind)
DEPENDS_PROPERTIES = ("depends_on", "mandatory_depends_on", "read_only_depends_on")
# the fields a kind may fill; the ones the document does not have (the reflect flags of a doctype without them) are skipped
ALLOWED_DEFAULTS = ("cash_flow_item", "income_expense_item", "business_line", "reflect_in_management", "reflect_in_ledger")


def registered(doctype: str) -> list[dict]:
    """The extra kinds of the doctype from the hooks of all installed apps: [{value, label, base, defaults}]."""
    result = []
    seen = set()
    for path in frappe.get_hooks(HOOK) or []:
        for kind in frappe.get_attr(path)() or []:
            if kind.get("doctype") != doctype:
                continue
            value = kind.get("value")
            if not value or value in seen or not kind.get("base"):
                continue
            seen.add(value)
            result.append(kind)
    return result


def find(doctype: str, kind: str | None) -> dict | None:
    for item in registered(doctype):
        if item["value"] == kind:
            return item
    return None


def base_kind(doctype: str, kind: str | None) -> str | None:
    """The kind the code decides by: the base of an extra kind, the kind itself otherwise."""
    if not kind or doctype not in DOCTYPES:
        return kind
    if kind in standard_kinds(doctype):
        return kind
    item = find(doctype, kind)
    return item["base"] if item else kind


def standard_kinds(doctype: str) -> list[str]:
    return [o for o in _standard_options(doctype).split("\n") if o]


def defaults(doctype: str, kind: str | None) -> dict:
    """The values the extra kind puts into the document; empty for a standard kind."""
    item = find(doctype, kind)
    if not item:
        return {}
    values = item.get("defaults") or {}
    if callable(values):
        values = values()
    elif isinstance(values, str):
        values = frappe.get_attr(values)()
    return {k: v for k, v in (values or {}).items() if k in ALLOWED_DEFAULTS and v not in (None, "")}


def kind_by_cash_flow_item(doctype: str, base: str, cash_flow_item: str | None) -> str:
    """The kind of a document imported from 1C (T-3093): an extra kind of the same base whose default cash flow item is the
    item of the document, the base kind otherwise. The other values (the reflect flags, the income item) stay as imported."""
    if not cash_flow_item:
        return base
    for item in registered(doctype):
        if item["base"] == base and defaults(doctype, item["value"]).get("cash_flow_item") == cash_flow_item:
            return item["value"]
    return base


def apply_defaults(doc) -> None:
    """The form handler of the choice of the kind: the defaults of an extra kind into the document."""
    meta = frappe.get_meta(doc.doctype)
    for fieldname, value in defaults(doc.doctype, doc.get("operation_kind")).items():
        if meta.has_field(fieldname):
            doc.set(fieldname, value)


# ---------------------------------------------------------------- the metadata (Property Setters)


def _json(doctype: str) -> dict:
    name = frappe.scrub(doctype)
    path = frappe.get_app_path("beeone_app", "money", "doctype", name, f"{name}.json")
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _standard_options(doctype: str) -> str:
    for field in _json(doctype)["fields"]:
        if field["fieldname"] == "operation_kind":
            return field["options"]
    return ""


def _set(doctype, fieldname, prop, value, standard):
    """Property Setter with the value; none when the value is the standard one (a site without registrations)."""
    name = f"{doctype}-{fieldname}-{prop}"
    if value == standard:
        if frappe.db.exists("Property Setter", name):
            frappe.delete_doc("Property Setter", name, ignore_permissions=True, force=True)
        return
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter

    make_property_setter(doctype, fieldname, prop, value, "Small Text", validate_fields_for_doctype=False)


def sync_meta() -> None:
    """after_migrate: the options of «operation_kind» and the conditions of the fields by the registered kinds."""
    for doctype in DOCTYPES:
        kinds = registered(doctype)
        standard = _json(doctype)
        _set(doctype, "operation_kind", "options", _options(doctype, kinds), _standard_options(doctype))
        for field in standard["fields"]:
            for prop in DEPENDS_PROPERTIES:
                text = field.get(prop)
                if text:
                    _set(doctype, field["fieldname"], prop, _depends(text, kinds), text)
    frappe.clear_cache()


def _options(doctype, kinds):
    options = _standard_options(doctype).split("\n")
    return "\n".join(options + [k["value"] for k in kinds if k["value"] not in options])


def _depends(text, kinds):
    """`doc.operation_kind==='other'` becomes `(doc.operation_kind==='other' || doc.operation_kind==='<extra kind>')`."""
    for base in {k["base"] for k in kinds}:
        extra = [k["value"] for k in kinds if k["base"] == base]
        pattern = re.compile(r"doc\.operation_kind===" + re.escape(f"'{base}'"))
        alternatives = " || ".join(f"doc.operation_kind==='{value}'" for value in [base, *extra])
        text = pattern.sub(f"({alternatives})", text)
    return text
