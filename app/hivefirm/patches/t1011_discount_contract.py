"""Pre-model-sync migration. Keep old columns and identifiers for recovery.

Absolute discounts cannot be converted to a percent without a document base:
stop before any mutation and report affected rows. No silent conversion.
"""
from decimal import Decimal, InvalidOperation
import frappe
from frappe.model.naming import getseries


def execute():
    if not frappe.db.table_exists("Discount Type"):
        return
    table = frappe.qb.DocType("Discount Type")
    columns = set(frappe.db.get_table_columns("Discount Type"))
    rows = frappe.qb.from_(table).select(table.star).run(as_dict=True)
    conflicts = []
    for row in rows:
        if row.get("discount_method") not in (None, "", "percent"):
            conflicts.append(row.name + ": fixed/unknown amount cannot be converted")
            continue
        value = row.get("percent") if row.get("percent") is not None else row.get("value")
        nature = row.get("nature") or ("markup" if row.get("is_markup") else "discount")
        try:
            number = Decimal(str(value))
            if (not number.is_finite() or number < Decimal("0.01")
                    or number > (Decimal("100") if nature == "discount" else Decimal("999.99"))
                    or number != number.quantize(Decimal("0.01"))):
                raise ValueError()
        except (InvalidOperation, TypeError, ValueError):
            conflicts.append(row.name + ": invalid percentage")
    if conflicts:
        raise frappe.ValidationError("Discount migration conflicts: " + "; ".join(conflicts))
    # PostgreSQL transactional DDL; explicit dialects, no schema helper that commits.
    for name, pg, maria in [("code", "varchar(9)", "varchar(9)"), ("nature", "varchar(140)", "varchar(140)"), ("percent", "numeric(21,9)", "decimal(21,9)"), ("disabled", "smallint", "int")]:
        if name not in columns:
            frappe.db.multisql({"postgres": f'ALTER TABLE "tabDiscount Type" ADD COLUMN "{name}" {pg}', "mariadb": f'ALTER TABLE `tabDiscount Type` ADD COLUMN `{name}` {maria}'})
    frappe.client_cache.delete_value("table_columns::tabDiscount Type")
    for row in rows:
        values = {}
        if not row.get("code"):
            values["code"] = getseries("HF-DISCOUNT-", 9)
        if not row.get("nature"):
            values["nature"] = "markup" if row.get("is_markup") else "discount"
        if row.get("percent") is None:
            values["percent"] = row.get("value")
        if row.get("disabled") is None:
            values["disabled"] = int(bool(row.get("deletion_mark")))
        if values:
            frappe.db.set_value("Discount Type", row.name, values, update_modified=False)
